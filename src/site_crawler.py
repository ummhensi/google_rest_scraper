from __future__ import annotations
import asyncio, json, re
from typing import Dict, Iterable, List, Optional, Set, Tuple
import aiohttp
from bs4 import BeautifulSoup
from yarl import URL
import tldextract
EXTRACT = tldextract.TLDExtract(suffix_list_urls=None)
from src import config

EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SOCIAL_DOMAINS = ("facebook.com","instagram.com","twitter.com","x.com","tiktok.com","youtube.com","linkedin.com","pinterest.com")
OBFUSCATED_PATTERNS = [
	(r"\s*\[?\(?\s*at\s*\)?\]?\s*", "@"),
	(r"\s*\[?\(?\s*@\s*\)?\]?\s*", "@"),
	(r"\s*\[?\(?\s*dot\s*\)?\]?\s*", "."),
	(r"\s*\[?\(?\s*\.\s*\)?\]?\s*", "."),
]
BAD_EMAIL_DOMAINS = {"example.com","example.org","example.net","email.com"}
PREFERRED_LOCALPARTS = {"info","contact","hello","support","office","admin","admissions"}
LABEL_WORDS = {"email","e-mail","mail","contact","admissions","office","support"}

def build_http_session_headers() -> Dict[str,str]:
	return {
		"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
		"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
		"Accept-Language": "en-US,en;q=0.9",
		"Connection": "keep-alive",
	}

def _absolutize(base: URL, href: str) -> Optional[str]:
	try:
		if href.startswith("//"):
			return f"{(base.scheme or 'https')}:{href}"
		url = URL(href)
		if not url.is_absolute():
			url = base.join(url)
		if not url.scheme and url.host:
			return f"{(base.scheme or 'https')}://{url.host}{url.raw_path or ''}{('?'+url.query_string) if url.query_string else ''}"
		return str(url)
	except Exception:
		return None

def _registered_domain(host: Optional[str]) -> str:
	if not host: return ""
	ext = EXTRACT(host)
	return ext.registered_domain or ""

def _public_suffix(host: Optional[str]) -> str:
	if not host: return ""
	ext = EXTRACT(host)
	return ext.suffix or ""

def _deobfuscate_text(text: str) -> str:
	t = text
	for pattern, repl in OBFUSCATED_PATTERNS:
		t = re.sub(pattern, repl, t, flags=re.IGNORECASE)
	t = re.sub(r"\s*[\[\]\(\)]\s*", " ", t)
	t = re.sub(r"\s{2,}", " ", t)
	return t

def _decode_cfemail(hex_str: str) -> Optional[str]:
	try:
		key = int(hex_str[:2], 16)
		out = []
		for i in range(2, len(hex_str), 2):
			out.append(chr(int(hex_str[i:i+2], 16) ^ key))
		email = "".join(out)
		return email if EMAIL_REGEX.search(email) else None
	except Exception:
		return None

def _extract_emails_from_jsonld(soup: BeautifulSoup) -> List[str]:
	emails: Set[str] = set()
	for tag in soup.find_all("script", type=lambda t: t and "ld+json" in t.lower()):
		try:
			data = json.loads(tag.string or "")
		except Exception:
			continue
		objects = data if isinstance(data, list) else [data]
		for obj in objects:
			if not isinstance(obj, dict): continue
			val = obj.get("email")
			if isinstance(val, str): emails.add(val.strip())
			elif isinstance(val, list):
				for v in val:
					if isinstance(v, str): emails.add(v.strip())
			cp = obj.get("contactPoint") or obj.get("contactPoints")
			if isinstance(cp, dict):
				val = cp.get("email")
				if isinstance(val, str): emails.add(val.strip())
				elif isinstance(val, list):
					for v in val:
						if isinstance(v, str): emails.add(v.strip())
			elif isinstance(cp, list):
				for c in cp:
					if isinstance(c, dict):
						val = c.get("email")
						if isinstance(val, str): emails.add(val.strip())
	return [e for e in emails if EMAIL_REGEX.search(e)]

def _extract_socials_map(soup: BeautifulSoup, base_url: URL) -> Dict[str,str]:
	out: Dict[str,str] = {}
	for a in soup.find_all("a", href=True):
		href = a["href"].strip()
		l = href.lower()
		if any(d in l for d in SOCIAL_DOMAINS):
			u = _absolutize(base_url, href)
			if not u: continue
			if "instagram.com" in l: out.setdefault("Instagram", u)
			elif "facebook.com" in l: out.setdefault("Facebook", u)
			elif "tiktok.com" in l: out.setdefault("TikTok", u)
			elif "linkedin.com" in l: out.setdefault("LinkedIn", u)
			elif "youtube.com" in l: out.setdefault("YouTube", u)
			elif "twitter.com" in l or "x.com" in l: out.setdefault("X", u)
			elif "pinterest.com" in l: out.setdefault("Pinterest", u)
	return out

def _extract_logo_url(soup: BeautifulSoup, base_url: URL) -> Optional[str]:
	for rel in ("icon","shortcut icon","apple-touch-icon"):
		link = soup.find("link", rel=lambda x: x and rel in x)
		if link and link.get("href"):
			absolute = _absolutize(base_url, link["href"])
			if absolute: return absolute
	for img in soup.find_all("img", src=True):
		alt = (img.get("alt") or "").lower(); src = img["src"]
		if "logo" in alt or "logo" in src.lower():
			absolute = _absolutize(base_url, src)
			if absolute: return absolute
	return None

async def _fetch(session: aiohttp.ClientSession, url: str, timeout_s: int, max_bytes: int) -> Tuple[str, Optional[str]]:
	try:
		# granular timeouts to avoid long hangs on connect/read
		to = aiohttp.ClientTimeout(total=timeout_s, sock_connect=min(4, timeout_s), sock_read=min(5, timeout_s))
		async with session.get(url, timeout=to) as resp:
			if resp.status >= 400:
				return "", None
			if "text/html" not in (resp.headers.get("Content-Type","")):
				return "", resp.headers.get("Content-Type","")
			# bounded read
			remain = max_bytes
			chunks: List[bytes] = []
			async for chunk in resp.content.iter_chunked(65536):
				chunks.append(chunk)
				remain -= len(chunk)
				if remain <= 0:
					break
			text = b"".join(chunks).decode(errors="ignore")
			return text, "text/html"
	except (asyncio.CancelledError, Exception):
		return "", None

def _dedupe_lower(seq: Iterable[str]) -> List[str]:
	seen: Set[str] = set(); out: List[str] = []
	for s in seq:
		sl = s.lower().strip()
		if sl and sl not in seen:
			seen.add(sl); out.append(s)
	return out

def _page_weight(url: str) -> int:
	lu = url.lower()
	if "contact" in lu: return 3
	if "directory" in lu or "staff" in lu or "team" in lu or "faculty" in lu: return 2
	return 1

def _is_reasonable_email(email: str) -> bool:
	email = email.strip().lower()
	if not EMAIL_REGEX.fullmatch(email): return False
	local, _, host = email.partition("@")
	if len(local) < 2 or "." not in host: return False
	if host in BAD_EMAIL_DOMAINS: return False
	if not _public_suffix(host): return False
	if "noreply" in local or "no-reply" in local: return False
	return True

def _score_email(email: str, website_domain: str, page_weight: int, source_weight: int) -> Tuple[int,int,int,int,int]:
	local, _, host = email.lower().partition("@")
	reg = _registered_domain(host)
	domain_match = 1 if website_domain and reg == website_domain else 0
	preferred_local = 1 if local in PREFERRED_LOCALPARTS else 0
	free_ok = 0
	if getattr(config, "ALLOW_FREE_PROVIDER_EMAILS_ON_CONTACT", True):
		free_set = getattr(config, "FREE_EMAIL_PROVIDERS", set())
		free_ok = 1 if reg in free_set and page_weight >= 2 else 0
	return (page_weight, source_weight, domain_match, preferred_local, free_ok)

def _emails_from_page(soup: BeautifulSoup) -> Tuple[List[str], List[str]]:
	emails: List[str] = []; contexts: List[str] = []
	# mailto
	for a in soup.find_all("a", href=True):
		href = a["href"].strip()
		if href.lower().startswith("mailto:"):
			addr = href.split(":",1)[1].split("?",1)[0].strip()
			if addr: emails.append(addr); contexts.append("mailto")
	# cf
	for cf in soup.find_all(attrs={"data-cfemail": True}):
		hexv = cf.get("data-cfemail") or ""
		dec = _decode_cfemail(hexv)
		if dec: emails.append(dec); contexts.append("cfemail")
	# jsonld
	for e in _extract_emails_from_jsonld(soup):
		emails.append(e); contexts.append("jsonld")
	# labeled text
	text = soup.get_text(" ", strip=True)
	if any(w in text.lower() for w in LABEL_WORDS):
		td = _deobfuscate_text(text)
		for cand in set(EMAIL_REGEX.findall(text) + EMAIL_REGEX.findall(td)):
			emails.append(cand); contexts.append("labeled-text")
	# scripts
	for s in soup.find_all("script"):
		t = (s.string or "") + " " + (s.get_text(" ", strip=True) or "")
		if not t: continue
		td = _deobfuscate_text(t)
		for cand in set(EMAIL_REGEX.findall(t) + EMAIL_REGEX.findall(td)):
			emails.append(cand); contexts.append("script")
	return emails, contexts

async def _fetch_parse_one(session: aiohttp.ClientSession, url: str, timeout_s: int, max_bytes: int) -> Dict:
	html, _ = await _fetch(session, url, timeout_s=timeout_s, max_bytes=max_bytes)
	if not html: return {}
	soup = BeautifulSoup(html, "lxml")
	emails, contexts = _emails_from_page(soup)
	socials = _extract_socials_map(soup, URL(url))
	logo = _extract_logo_url(soup, URL(url))
	return {"emails": emails, "contexts": contexts, "socials": socials, "logo": logo, "page_url": url}

async def enrich_website(session: aiohttp.ClientSession, website: str) -> Dict:
	out: Dict = {
		"Contact email": "",
		"Contact page": "",
		"Instagram": "",
		"Facebook": "",
		"X": "",
		"TikTok": "",
		"YouTube": "",
		"LinkedIn": "",
		"Pinterest": "",
		"Logo URL": "",
	}
	if not website: return out
	try:
		base = URL(website)
		if not base.scheme: base = URL("https://" + website.lstrip("/"))
	except Exception:
		return out

	website_domain = _registered_domain(base.host)
	timeout_s = int(getattr(config, "FETCH_TIMEOUT_S", 8))
	max_bytes = int(getattr(config, "SITE_MAX_BYTES", 1500000))
	max_pages = int(getattr(config, "PER_SITE_MAX_PAGES", 4))

	# Phase 1: race home/contact/about in parallel; stop on first good email
	seeds = [str(base)]
	for path in ("/contact","/contact-us","/contactus","/about","/about-us"):
		try:
			seeds.append(str(base.with_path(path)))
		except Exception:
			pass
	seeds = list(dict.fromkeys(seeds))[:max_pages]

	tasks = [asyncio.create_task(_fetch_parse_one(session, u, timeout_s, max_bytes)) for u in seeds]
	first_email = ""; first_contact_page = ""; best_logo = None
	merged_socials: Dict[str,str] = {}

	try:
		for fut in asyncio.as_completed(tasks, timeout=getattr(config, "SITE_ENRICH_TIMEOUT_S", 15)):
			res = await fut
			if not res: continue
			# socials/logo
			for k,v in res.get("socials",{}).items():
				merged_socials.setdefault(k, v)
			if not best_logo and res.get("logo"):
				best_logo = res["logo"]
			# emails
			emails = res.get("emails",[]); contexts = res.get("contexts",[])
			pw = _page_weight(res.get("page_url",""))
			best = ""
			best_score = -1
			for e, ctx in zip(emails, contexts):
				e = e.strip().lower()
				if not _is_reasonable_email(e): continue
				srcw = 3 if ctx=="mailto" else 2 if ctx in ("jsonld","cfemail","labeled-text") else 1
				score = sum(_score_email(e, website_domain, pw, srcw))
				if score > best_score:
					best_score = score; best = e
			if best:
				first_email = best
				if "contact" in (res.get("page_url","").lower()):
					first_contact_page = res.get("page_url","")
				break
	except asyncio.TimeoutError:
		pass
	finally:
		for t in tasks:
			if not t.done(): t.cancel()

	# Phase 2: if no email yet, do a short linear fallback on discovered contact-like links
	if not first_email and max_pages > len(seeds):
		# discover simple internal links from homepage only
		res_home = await _fetch_parse_one(session, str(base), timeout_s, max_bytes)
		if res_home:
			merged_socials.update(res_home.get("socials",{}))
			if not best_logo and res_home.get("logo"): best_logo = res_home["logo"]
			candidates = []
			soup = BeautifulSoup((await _fetch(session, str(base), timeout_s, max_bytes))[0] or "", "lxml")
			for a in soup.find_all("a", href=True):
				h = a["href"].strip().lower()
				if any(k in h for k in ("contact","directory","staff","team","faculty")):
					u = _absolutize(base, a["href"])
					if u and URL(u).host == base.host:
						candidates.append(u)
			seen: Set[str] = set()
			candidates = [u for u in candidates if not (u in seen or seen.add(u))]
			for u in candidates[: max_pages - len(seeds)]:
				res = await _fetch_parse_one(session, u, timeout_s, max_bytes)
				if res:
					for k,v in res.get("socials",{}).items():
						merged_socials.setdefault(k, v)
					if not best_logo and res.get("logo"):
						best_logo = res["logo"]
					emails, contexts = res.get("emails",[]), res.get("contexts",[])
					pw = _page_weight(res.get("page_url",""))
					best = ""; best_score = -1
					for e, ctx in zip(emails, contexts):
						e = e.strip().lower()
						if not _is_reasonable_email(e): continue
						srcw = 3 if ctx=="mailto" else 2 if ctx in ("jsonld","cfemail","labeled-text") else 1
						score = sum(_score_email(e, website_domain, pw, srcw))
						if score > best_score:
							best_score = score; best = e
					if best:
						first_email = best
						if "contact" in u.lower():
							first_contact_page = u
						break

	# finalize
	out["Contact email"] = first_email
	out["Contact page"] = first_contact_page
	for k,v in merged_socials.items():
		out[k] = v
	if best_logo: out["Logo URL"] = best_logo
	return out
