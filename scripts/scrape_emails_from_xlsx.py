import argparse
import asyncio
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import aiohttp
from bs4 import BeautifulSoup
from openpyxl import load_workbook, Workbook
from openpyxl.worksheet.worksheet import Worksheet
import tldextract

EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
EXTRACT = tldextract.TLDExtract(suffix_list_urls=None)

FREE_PROVIDERS = {
	"gmail.com","googlemail.com",
	"outlook.com","hotmail.com","live.com","msn.com",
	"yahoo.com","yahoo.co.uk","ymail.com","rocketmail.com",
	"icloud.com","me.com","mac.com",
	"proton.me","protonmail.com","tutanota.com","tuta.io","pm.me",
	"zoho.com","gmx.com","gmx.de","fastmail.com",
	"yandex.com","yandex.ru","mail.ru","inbox.ru","bk.ru","list.ru",
	"qq.com","163.com","126.com","sina.com","sohu.com",
	"aol.com",
}

HEADERS = {
	"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
	"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
	"Accept-Language": "en-US,en;q=0.9",
	"Connection": "keep-alive",
}

LINK_KEYWORDS = (
	"contact","directory","staff","team","faculty","admin","admissions",
	"about","privacy","terms","legal","impressum","mail","email",
)

PREFERRED_LOCALS = {"info","contact","hello","support","office","admin","admissions"}


def registered_domain(host_or_url: str) -> str:
	if not host_or_url:
		return ""
	h = host_or_url.strip().lower()
	if h.startswith("http://"): h = h[7:]
	elif h.startswith("https://"): h = h[8:]
	h = h.split("/", 1)[0]
	ext = EXTRACT(h)
	return ext.registered_domain or ""


def normalize_site(url: Any) -> str:
	if not isinstance(url, str): return ""
	u = url.strip().lower()
	if u.startswith("http://"): u = u[7:]
	elif u.startswith("https://"): u = u[8:]
	return u[:-1] if u.endswith("/") else u


def email_allowed(email: str, website: str) -> bool:
	email = (email or "").strip().lower()
	if not EMAIL_REGEX.fullmatch(email):
		return False
	email_dom = registered_domain(email.split("@")[-1])
	if email_dom in FREE_PROVIDERS:
		return True
	site_dom = registered_domain(website)
	return bool(email_dom and site_dom and email_dom == site_dom)


def make_base_url(website: str) -> Optional[str]:
	if not website: return None
	w = website.strip()
	if not w: return None
	if not w.startswith("http://") and not w.startswith("https://"):
		w = "https://" + w.lstrip("/")
	return w


async def fetch_text(session: aiohttp.ClientSession, url: str, timeout_s: int, max_bytes: int) -> str:
	try:
		to = aiohttp.ClientTimeout(total=timeout_s, sock_connect=min(4, timeout_s), sock_read=min(5, timeout_s))
		async with session.get(url, timeout=to) as resp:
			if resp.status >= 400: return ""
			ctype = resp.headers.get("Content-Type","")
			if "text/html" not in ctype and "xml" not in ctype: return ""
			remain = max_bytes
			chunks: List[bytes] = []
			async for chunk in resp.content.iter_chunked(65536):
				chunks.append(chunk)
				remain -= len(chunk)
				if remain <= 0: break
			return b"".join(chunks).decode(errors="ignore")
	except (asyncio.CancelledError, Exception):
		return ""


def absolutize(base: str, href: str) -> Optional[str]:
	from urllib.parse import urljoin
	try:
		if href.startswith("//"):
			if base.startswith("https://"):
				return "https:" + href
			return "http:" + href
		return urljoin(base, href)
	except (asyncio.CancelledError, Exception):
		return None


def extract_emails_from_soup(soup: BeautifulSoup) -> List[str]:
	found: Set[str] = set()
	# mailto
	for a in soup.find_all("a", href=True):
		h = a["href"].strip()
		if h.lower().startswith("mailto:"):
			addr = h.split(":",1)[1].split("?",1)[0].strip()
			if addr and EMAIL_REGEX.fullmatch(addr):
				found.add(addr.lower())
	# plain text
	text = soup.get_text(" ", strip=True)
	for e in set(EMAIL_REGEX.findall(text)):
		found.add(e.lower())
	# cloudflare obfuscated
	for cf in soup.find_all(attrs={"data-cfemail": True}):
		hexv = cf.get("data-cfemail") or ""
		try:
			key = int(hexv[:2], 16)
			out = []
			for i in range(2, len(hexv), 2):
				out.append(chr(int(hexv[i:i+2], 16) ^ key))
			dec = "".join(out)
			if EMAIL_REGEX.fullmatch(dec):
				found.add(dec.lower())
		except (asyncio.CancelledError, Exception):
			pass
	return list(found)


def extract_internal_links(soup: BeautifulSoup, base_url: str) -> List[Tuple[str,int]]:
	links: List[Tuple[str,int]] = []
	host = registered_domain(base_url)
	for a in soup.find_all("a", href=True):
		href = a["href"].strip()
		url = absolutize(base_url, href)
		if not url: continue
		if registered_domain(url) != host:  # same domain only
			continue
		h = href.lower()
		text = (a.get_text(" ", strip=True) or "").lower()
		score = 0
		for kw in LINK_KEYWORDS:
			if kw in h or kw in text:
				score += 1
		# slight preference for shorter paths
		score += max(0, 3 - url.count("/"))
		links.append((url, score))
	# sort high score first, unique preserving order
	links.sort(key=lambda t: t[1], reverse=True)
	seen: Set[str] = set()
	out: List[Tuple[str,int]] = []
	for u,s in links:
		if u in seen: continue
		seen.add(u); out.append((u,s))
	return out


async def discover_from_sitemap(session: aiohttp.ClientSession, base_url: str, timeout_s: int, max_bytes: int, cap: int = 20) -> List[str]:
	out: List[str] = []
	# robots.txt sitemaps
	robots = (base_url.rstrip("/") + "/robots.txt")
	rtxt = await fetch_text(session, robots, timeout_s, max_bytes)
	if rtxt:
		for line in rtxt.splitlines():
			if line.lower().startswith("sitemap:"):
				sm = line.split(":",1)[1].strip()
				if not sm.startswith("http"):
					sm = absolutize(base_url, sm) or sm
				txt = await fetch_text(session, sm, timeout_s, max_bytes)
				if not txt: continue
				soup = BeautifulSoup(txt, "xml")
				for loc in soup.find_all("loc"):
					u = (loc.get_text() or "").strip()
					if u:
						out.append(u)
					if len(out) >= cap: break
	# default sitemap.xml
	if len(out) < cap:
		txt = await fetch_text(session, base_url.rstrip("/") + "/sitemap.xml", timeout_s, max_bytes)
		if txt:
			soup = BeautifulSoup(txt, "xml")
			for loc in soup.find_all("loc"):
				u = (loc.get_text() or "").strip()
				if u:
					out.append(u)
				if len(out) >= cap: break
	# keep only internal and likely pages
	host = registered_domain(base_url)
	filtered: List[str] = []
	for u in out:
		if registered_domain(u) != host: continue
		lu = u.lower()
		if any(k in lu for k in ("contact","directory","staff","team","faculty","about","privacy","terms","legal","impressum")):
			filtered.append(u)
	# uniq
	seen=set(); final=[]
	for u in filtered:
		if u in seen: continue
		seen.add(u); final.append(u)
	return final[:cap]


def score_email_for_page(email: str, page_url: str, site_domain: str) -> int:
	pw = 3 if "contact" in page_url.lower() else 2 if any(k in page_url.lower() for k in ("directory","staff","team","faculty")) else 1
	edom = registered_domain(email.split("@")[-1])
	domain_match = 1 if edom == site_domain and edom else 0
	free_ok = 1 if edom in FREE_PROVIDERS else 0
	preferred = 1 if email.split("@")[0] in PREFERRED_LOCALS else 0
	return pw*4 + domain_match*3 + free_ok*2 + preferred


async def crawl_site_for_email(session: aiohttp.ClientSession, website: str, timeout_s: int, max_bytes: int, max_pages: int = 10, per_site_concurrency: int = 3) -> str:
	base = make_base_url(website)
	if not base: return ""
	site_domain = registered_domain(website)

	visited: Set[str] = set()
	queue: List[str] = [base]
	# add sitemap hints at the front (best-first)
	try:
		smap = await discover_from_sitemap(session, base, timeout_s, max_bytes, cap=15)
		queue = list(dict.fromkeys(smap + queue))
	except (asyncio.CancelledError, Exception):
		pass

	found_email = ""
	pages_done = 0

	while queue and pages_done < max_pages and not found_email:
		batch: List[str] = []
		while queue and len(batch) < per_site_concurrency:
			u = queue.pop(0)
			if u in visited: continue
			visited.add(u); batch.append(u)

		if not batch: break

		tasks = [asyncio.create_task(fetch_text(session, u, timeout_s, max_bytes)) for u in batch]
		try:
			for fut in asyncio.as_completed(tasks, timeout=timeout_s+3):
				html = await fut
				pages_done += 1
				if not html: continue
				soup = BeautifulSoup(html, "lxml")
				# emails
				emails = extract_emails_from_soup(soup)
				best = ""; best_score = -1
				for e in emails:
					if not email_allowed(e, website): continue
					sc = score_email_for_page(e, batch[0], site_domain)
					if sc > best_score:
						best_score = sc; best = e
				if best:
					found_email = best
					break
				# links
				for url,_score in extract_internal_links(soup, batch[0]):
					if url not in visited:
						queue.append(url)
		except (asyncio.TimeoutError, asyncio.CancelledError):
			pass
		finally:
			for t in tasks:
				if not t.done(): t.cancel()

	return found_email


def read_sheet(path: Path, sheet_hint: Optional[str]) -> Tuple[Worksheet, List[str], Dict[str,int]]:
	wb = load_workbook(filename=str(path), data_only=True)
	if sheet_hint and sheet_hint in wb.sheetnames:
		ws = wb[sheet_hint]
	elif "Data" in wb.sheetnames:
		ws = wb["Data"]
	else:
		ws = wb.active
	headers = [(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column+1)]
	header_to_col = {h: i+1 for i,h in enumerate(headers)}
	return ws, headers, header_to_col


def ensure_dest_sheet(dst_path: Path, sheet_name: str, headers: List[str]) -> Worksheet:
	if dst_path.exists():
		wb = load_workbook(filename=str(dst_path))
	else:
		wb = Workbook()
		if wb.active.title != sheet_name:
			wb.active.title = sheet_name
	if sheet_name in wb.sheetnames:
		ws = wb[sheet_name]
		curr = [(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column+1)]
		if curr != headers:
			# migrate
			old_rows: List[Dict[str, Any]] = []
			old_headers = curr
			if old_headers:
				for r in range(2, ws.max_row+1):
					row = {old_headers[c-1]: ws.cell(row=r, column=c).value for c in range(1, ws.max_column+1)}
					old_rows.append(row)
			del wb[sheet_name]
			ws = wb.create_sheet(sheet_name)
			for j,h in enumerate(headers, start=1):
				ws.cell(row=1, column=j, value=h)
			rr = 2
			for row in old_rows:
				for j,h in enumerate(headers, start=1):
					ws.cell(row=rr, column=j, value=row.get(h, ""))
				rr += 1
	else:
		ws = wb.create_sheet(sheet_name) if wb.sheetnames else wb.active
		for j,h in enumerate(headers, start=1):
			ws.cell(row=1, column=j, value=h)
	wb.save(str(dst_path))
	return load_workbook(filename=str(dst_path))[sheet_name]


def load_existing_keys(ws: Worksheet) -> Set[Tuple[str,str]]:
	headers = [(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column+1)]
	try:
		name_col = headers.index("Business Name") + 1
		site_col = headers.index("Website") + 1
	except ValueError:
		return set()
	keys: Set[Tuple[str,str]] = set()
	for r in range(2, ws.max_row+1):
		name = ws.cell(row=r, column=name_col).value or ""
		site = ws.cell(row=r, column=site_col).value or ""
		keys.add((str(name).strip().lower(), normalize_site(site)))
	return keys


def read_processed(state_path: Path) -> Set[Tuple[str,str]]:
	try:
		lines = state_path.read_text(encoding="utf-8").splitlines()
	except FileNotFoundError:
		return set()
	keys: Set[Tuple[str,str]] = set()
	for line in lines:
		if not line.strip(): continue
		name, site = line.split("|", 1)
		keys.add((name, site))
	return keys


def write_processed(state_path: Path, keys: Iterable[Tuple[str,str]]) -> None:
	state_path.parent.mkdir(parents=True, exist_ok=True)
	with open(state_path, "w", encoding="utf-8") as f:
		for name, site in sorted(set(keys)):
			f.write(f"{name}|{site}\n")


async def enrich_rows(rows: List[Dict[str, Any]], headers: List[str], concurrency: int, timeout_s: int, max_bytes: int, max_pages: int, per_site_conc: int) -> List[Optional[Dict[str, Any]]]:
	sem = asyncio.Semaphore(concurrency)
	timeout = aiohttp.ClientTimeout(total=timeout_s)
	conn = aiohttp.TCPConnector(limit=concurrency, enable_cleanup_closed=True, ttl_dns_cache=60)

	total = len(rows)
	print(f"[+] Enriching {total} websites (concurrency={concurrency}, per_site_concurrency={per_site_conc}, timeout={timeout_s}s, max_pages={max_pages})")

	async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout, connector=conn) as session:
		async def worker(idx: int, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
			site = str(row.get("Website") or "").strip()
			print(f"    [{idx+1}/{total}] Crawling {site or '(no site)'}")
			if not site:
				return None
			try:
				async with sem:
					email = await asyncio.wait_for(
						crawl_site_for_email(session, site, timeout_s=timeout_s, max_bytes=max_bytes, max_pages=max_pages, per_site_concurrency=per_site_conc),
						timeout=timeout_s + max(8, timeout_s//2)
					)
			except (asyncio.TimeoutError, asyncio.CancelledError):
				print(f"    [{idx+1}/{total}] Timeout {site}")
				return None
			if email:
				print(f"    [{idx+1}/{total}] Found {email}")
				out = dict(row)
				out["Contact email"] = email
				return out
			else:
				print(f"    [{idx+1}/{total}] No valid email")
				return None

		tasks = [asyncio.create_task(worker(i, r)) for i, r in enumerate(rows)]
		results: List[Optional[Dict[str, Any]]] = []
		for fut in asyncio.as_completed(tasks):
			try:
				results.append(await fut)
			except (asyncio.CancelledError, Exception):
				results.append(None)
		return results


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--src", default="data/output_rest.xlsx", help="Source XLSX (unchanged)")
	ap.add_argument("--src-sheet", default="RestAll", help="Source sheet name")
	ap.add_argument("--dst", default="data/scrapped.xlsx", help="Destination XLSX (append)")
	ap.add_argument("--dst-sheet", default="Scraped", help="Destination sheet name")
	ap.add_argument("--state", default="data/scrape_processed.txt", help="State file to remember processed keys")
	ap.add_argument("--limit", type=int, default=20, help="Max rows to attempt this run")
	ap.add_argument("--concurrency", type=int, default=6, help="Concurrent websites")
	ap.add_argument("--timeout", type=int, default=12, help="Per-request/site base timeout seconds")
	ap.add_argument("--max-bytes", type=int, default=1500000, help="Max bytes per page")
	ap.add_argument("--max-pages", type=int, default=10, help="Max pages to crawl per site")
	ap.add_argument("--per-site-concurrency", type=int, default=3, help="Pages fetched in parallel per site")
	args = ap.parse_args()

	print(f"[start] src={args.src} sheet={args.src_sheet} dst={args.dst}:{args.dst_sheet} limit={args.limit}")

	src_path = Path(args.src)
	if not src_path.exists():
		print(f"[error] Source not found: {src_path}")
		return

	ws, src_headers, h2c = read_sheet(src_path, args.src_sheet)
	print(f"[meta] headers: {src_headers}")

	dst_headers = list(src_headers)
	if "Contact email" not in dst_headers:
		dst_headers.append("Contact email")

	# Read source rows
	src_rows: List[Dict[str, Any]] = []
	for r in range(2, ws.max_row+1):
		row: Dict[str, Any] = {}
		for h in src_headers:
			col = h2c.get(h)
			row[h] = ws.cell(row=r, column=col).value if col else ""
		src_rows.append(row)

	state_path = Path(args.state)
	processed = read_processed(state_path)
	dst_ws = ensure_dest_sheet(Path(args.dst), args.dst_sheet, dst_headers)
	dst_existing = load_existing_keys(dst_ws)

	# Select first N not processed and not in dest
	candidates: List[Dict[str, Any]] = []
	for row in src_rows:
		name = str(row.get("Business Name","")).strip().lower()
		site = normalize_site(row.get("Website",""))
		key = (name, site)
		if not name or not site: continue
		if key in processed or key in dst_existing: continue
		candidates.append(row)
		if len(candidates) >= args.limit: break

	print(f"[=] Source rows: {len(src_rows)} | processed: {len(processed)} | already in dest: {len(dst_existing)}")
	print(f"[=] Selected {len(candidates)} rows this run (limit {args.limit})")

	if not candidates:
		print("[done] Nothing to do.")
		return

	enriched = asyncio.run(enrich_rows(candidates, dst_headers, args.concurrency, args.timeout, args.max_bytes, args.max_pages, args.per_site_concurrency))
	enriched = [e for e in enriched if e]

	# Append enriched rows
	dst_ws = ensure_dest_sheet(Path(args.dst), args.dst_sheet, dst_headers)
	dst_existing = load_existing_keys(dst_ws)
	dst_row = dst_ws.max_row + 1 if dst_ws.max_row >= 1 else 2

	appended = 0
	attempted: Set[Tuple[str,str]] = set()
	for cand in candidates:
		key = (str(cand.get("Business Name","")).strip().lower(), normalize_site(cand.get("Website","")))
		attempted.add(key)

	for row in enriched:
		key = (str(row.get("Business Name","")).strip().lower(), normalize_site(row.get("Website","")))
		if key in dst_existing:
			continue
		for j,h in enumerate(dst_headers, start=1):
			dst_ws.cell(row=dst_row, column=j, value=row.get(h, ""))
		dst_existing.add(key)
		dst_row += 1
		appended += 1

	dst_ws.parent.save(str(Path(args.dst)))
	write_processed(state_path, processed.union(attempted))
	print(f"[✓] Appended {appended} rows to {args.dst}:{args.dst_sheet}")
	print(f"[✓] Marked {len(attempted)} attempted rows as processed in {args.state}")
	print("[done]")

if __name__ == "__main__":
	main()
