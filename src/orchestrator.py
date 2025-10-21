from __future__ import annotations

import asyncio, math, socket
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import aiohttp
import tldextract

from src.places_client import PlacesClient, map_place_record
from src.site_crawler import enrich_website, build_http_session_headers
from src import config
from src.exporter import export_rows
from src.state import load_seen_place_ids, save_seen_place_ids


def _is_excluded_chain(name: str, website: str) -> bool:
	n = (name or "").lower()
	w = (website or "").lower()
	host = ""
	try:
		host = tldextract.extract(website).registered_domain or ""
	except Exception:
		pass
	for kw in getattr(config, "EXCLUDED_BRAND_KEYWORDS", set()):
		if kw in n:
			return True
	for dom in getattr(config, "EXCLUDED_BRAND_DOMAINS", set()):
		if dom in w or (host and dom == host):
			return True
	return False


def _compute_city_targets(cities: List[str], total: int) -> Dict[str, int]:
	n = max(1, len(cities))
	base = total // n
	rem = total % n
	return {c: base + (1 if i < rem else 0) for i, c in enumerate(cities)}


def _is_school(base_types: List[str], query_hint: Optional[str], name: str) -> bool:
	ts = [t.lower() for t in (base_types or [])]
	if "school" in ts:
		return True
	q = (query_hint or "").lower()
	if "school" in q or "high school" in q or "secondary" in q:
		return True
	n = (name or "").lower()
	return (" high school" in n) or (" secondary school" in n) or n.endswith(" hs") or "academy" in n


async def _enrich_sites_chunked(websites: List[str], concurrency: int) -> List[Dict]:
	headers = build_http_session_headers()
	per_site = float(getattr(config, "SITE_ENRICH_TIMEOUT_S", 15))
	per_batch = per_site + 2.0
	total = len(websites)
	results: List[Optional[Dict]] = [None] * total

	timeout = aiohttp.ClientTimeout(total=per_site)
	conn = aiohttp.TCPConnector(limit=concurrency, enable_cleanup_closed=True, family=socket.AF_INET, ttl_dns_cache=60)

	async with aiohttp.ClientSession(headers=headers, timeout=timeout, connector=conn) as session:
		idx = 0
		while idx < total:
			batch_idx = list(range(idx, min(idx + concurrency, total)))
			batch_sites = [websites[i] for i in batch_idx]

			async def one(i: int, site: str) -> None:
				try:
					res = await asyncio.wait_for(enrich_website(session, site), timeout=per_site)
				except (asyncio.TimeoutError, asyncio.CancelledError):
					res = {}
				except Exception:
					res = {}
				results[i] = res

			tasks = [asyncio.create_task(one(i, s)) for i, s in zip(batch_idx, batch_sites)]
			try:
				await asyncio.wait_for(asyncio.gather(*tasks), timeout=per_batch)
			except asyncio.TimeoutError:
				for t in tasks:
					if not t.done():
						t.cancel()
				await asyncio.gather(*tasks, return_exceptions=True)

			done_count = sum(1 for i in batch_idx if results[i] is not None)
			print(f"    Enriched {min(idx + concurrency, total)}/{total} (batch done {done_count}/{len(batch_idx)})")
			idx += concurrency

	return [r or {} for r in results]


async def run_scrape(
	api_key: str,
	cities: List[str],
	category_queries: List[str],
	search_radius_m: int,
	per_query_page_limit: int,
	website_max_concurrency: int,
	target_max_rows: Optional[int] = None,
) -> None:
	client = PlacesClient(api_key=api_key, requests_per_second=config.PLACES_REQUESTS_PER_SECOND)

	seen_ids = load_seen_place_ids()
	print(f"[=] Loaded {len(seen_ids)} previously seen place_ids")

	final_rows: List[Dict] = []
	new_seen_ids = set(seen_ids)

	total_target = int(target_max_rows or 0) if target_max_rows else None
	city_targets = _compute_city_targets(cities, total_target) if total_target else {c: None for c in cities}
	city_counts: Dict[str, int] = defaultdict(int)
	city_school_counts: Dict[str, int] = defaultdict(int)
	school_min_percent = float(getattr(config, "SCHOOL_MIN_PERCENT", 0.10))

	food_queries = list(getattr(config, "FOOD_QUERY_LIST", []))
	school_queries = list(getattr(config, "SCHOOL_QUERY_LIST", []))

	for city in cities:
		if total_target and len(final_rows) >= total_target:
			break

		city_target = city_targets.get(city)
		if city_target is not None and city_counts[city] >= city_target:
			continue

		city_school_target = math.ceil(city_target * school_min_percent) if city_target else 0

		print(f"[+] City: {city}")
		lat, lng = client.geocode_city(city)

		def remaining_city() -> int:
			return (city_target - city_counts[city]) if city_target else 10**9

		def remaining_schools() -> int:
			return max(0, city_school_target - city_school_counts[city]) if city_target else 0

		# 1) SCHOOLS FIRST: run through school queries until min quota met
		if remaining_schools() > 0 and school_queries:
			for q in school_queries:
				if remaining_schools() <= 0 or remaining_city() <= 0:
					break
				print(f"    Schools query: {q}")
				base_results = client.text_search_page(q, (lat, lng), search_radius_m)
				results = base_results.get("results", [])
				page_token = base_results.get("next_page_token")
				page = 1

				while True:
					candidates = []
					for r in results:
						pid = r.get("place_id")
						if not pid or pid in new_seen_ids:
							continue
						candidates.append(r)

					if not candidates:
						pass
					else:
						# details
						detail_fields = ["name","geometry","rating","user_ratings_total","address_component","website","place_id"]
						detailed: List[Dict] = []
						base_types: List[List[str]] = []
						for r in candidates:
							if remaining_schools() <= 0 or remaining_city() <= 0:
								break
							pid = r.get("place_id")
							det = client.get_place_details(pid, fields=detail_fields)
							mapped = map_place_record(r, det, city)
							if _is_excluded_chain(mapped.get("Business Name",""), mapped.get("Website","")):
								continue
							detailed.append(mapped)
							base_types.append(r.get("types") or [])

						if detailed:
							# elevation
							pairs = []
							for d in detailed:
								la, lo = d.get("Latitude"), d.get("Longitude")
								if isinstance(la,(int,float)) and isinstance(lo,(int,float)):
                                    # avoid tuple unpack shadowing issues
									pairs.append((float(la), float(lo)))
							if pairs:
								elevs = client.get_elevations(pairs) or []
								ei = 0
								for d in detailed:
									la, lo = d.get("Latitude"), d.get("Longitude")
									if isinstance(la,(int,float)) and isinstance(lo,(int,float)):
										d["Elevation (m)"] = elevs[ei] if ei < len(elevs) else ""
										ei += 1

							# enrich only up to remaining_schools()
							take = min(len(detailed), remaining_schools(), remaining_city())
							websites = [d.get("Website","") for d in detailed[:take]]
							print(f"    Enriching {len(websites)} school websites...")
							en = await _enrich_sites_chunked(websites, website_max_concurrency)

							for i,(drow, enr) in enumerate(zip(detailed[:take], en)):
								row = {
									"Business Name": drow.get("Business Name",""),
									"Type Of Business": "School",
									"Longitude": drow.get("Longitude",""),
									"Latitude": drow.get("Latitude",""),
									"Elevation (m)": drow.get("Elevation (m)",""),
									"Contact email": enr.get("Contact email",""),
									"Contact page": enr.get("Contact page",""),
									"City": drow.get("City",""),
									"Country": drow.get("Country",""),
									"Instagram": enr.get("Instagram",""),
									"Facebook": enr.get("Facebook",""),
									"X": enr.get("X",""),
									"TikTok": enr.get("TikTok",""),
									"YouTube": enr.get("YouTube",""),
									"LinkedIn": enr.get("LinkedIn",""),
									"Pinterest": enr.get("Pinterest",""),
									"Rating (Google)": drow.get("Rating (Google)",""),
									"Reviews (Number)": drow.get("Reviews (Number)",""),
									"Website": drow.get("Website",""),
									"Logo URL": enr.get("Logo URL",""),
								}
								final_rows.append(row)
								pid = drow.get("place_id")
								if pid: new_seen_ids.add(pid)
								city_counts[city] += 1
								city_school_counts[city] += 1
								if total_target and len(final_rows) >= total_target:
									break
							print(f"    School progress: {city_school_counts[city]}/{city_school_target}, city total {city_counts[city]}/{city_target}")
							if total_target and len(final_rows) >= total_target:
								break

					if not page_token or page >= per_query_page_limit or remaining_schools() <= 0 or remaining_city() <= 0:
						break
					await asyncio.sleep(2.0)
					resp = client.next_page(page_token)
					results = resp.get("results", [])
					page_token = resp.get("next_page_token")
					page += 1

				if total_target and len(final_rows) >= total_target:
					break

		if total_target and len(final_rows) >= total_target:
			break

		# 2) FOOD/DRINK: run through food queries until city target met
		if remaining_city() > 0 and food_queries:
			for q in food_queries:
				if remaining_city() <= 0:
					break
				print(f"    Food query: {q}")
				base_results = client.text_search_page(q, (lat, lng), search_radius_m)
				results = base_results.get("results", [])
				page_token = base_results.get("next_page_token")
				page = 1

				while True:
					candidates = []
					for r in results:
						pid = r.get("place_id")
						if not pid or pid in new_seen_ids:
							continue
						candidates.append(r)

					if candidates:
						detail_fields = ["name","geometry","rating","user_ratings_total","address_component","website","place_id"]
						detailed: List[Dict] = []
						base_types: List[List[str]] = []
						for r in candidates:
							if remaining_city() <= 0:
								break
							pid = r.get("place_id")
							det = client.get_place_details(pid, fields=detail_fields)
							mapped = map_place_record(r, det, city)
							if _is_excluded_chain(mapped.get("Business Name",""), mapped.get("Website","")):
								continue
							detailed.append(mapped)
							base_types.append(r.get("types") or [])

						if detailed:
							pairs = []
							for d in detailed:
								la, lo = d.get("Latitude"), d.get("Longitude")
								if isinstance(la,(int,float)) and isinstance(lo,(int,float)):
									pairs.append((float(la), float(lo)))
							if pairs:
								elevs = client.get_elevations(pairs) or []
								ei = 0
								for d in detailed:
									la, lo = d.get("Latitude"), d.get("Longitude")
									if isinstance(la,(int,float)) and isinstance(lo,(int,float)):
										d["Elevation (m)"] = elevs[ei] if ei < len(elevs) else ""
										ei += 1

							take = min(len(detailed), remaining_city())
							websites = [d.get("Website","") for d in detailed[:take]]
							print(f"    Enriching {len(websites)} websites...")
							en = await _enrich_sites_chunked(websites, website_max_concurrency)

							for i,(drow, enr) in enumerate(zip(detailed[:take], en)):
								# derive a friendly type from Google types/name/query
								types = base_types[i] if i < len(base_types) else []
								bt = "Restaurant"
								lt = [t.lower() for t in (types or [])]
								if "cafe" in lt: bt = "Cafe"
								elif "coffee_shop" in lt: bt = "Coffee shop"
								elif "bakery" in lt: bt = "Bakery"
								elif "bar" in lt: bt = "Bar"
								row = {
									"Business Name": drow.get("Business Name",""),
									"Type Of Business": bt,
									"Longitude": drow.get("Longitude",""),
									"Latitude": drow.get("Latitude",""),
									"Elevation (m)": drow.get("Elevation (m)",""),
									"Contact email": enr.get("Contact email",""),
									"Contact page": enr.get("Contact page",""),
									"City": drow.get("City",""),
									"Country": drow.get("Country",""),
									"Instagram": enr.get("Instagram",""),
									"Facebook": enr.get("Facebook",""),
									"X": enr.get("X",""),
									"TikTok": enr.get("TikTok",""),
									"YouTube": enr.get("YouTube",""),
									"LinkedIn": enr.get("LinkedIn",""),
									"Pinterest": enr.get("Pinterest",""),
									"Rating (Google)": drow.get("Rating (Google)",""),
									"Reviews (Number)": drow.get("Reviews (Number)",""),
									"Website": drow.get("Website",""),
									"Logo URL": enr.get("Logo URL",""),
								}
								final_rows.append(row)
								pid = drow.get("place_id")
								if pid: new_seen_ids.add(pid)
								city_counts[city] += 1
								if total_target and len(final_rows) >= total_target:
									break
							print(f"    City progress: {city_counts[city]}/{city_target}")
							if total_target and len(final_rows) >= total_target:
								break

					if not page_token or page >= per_query_page_limit or remaining_city() <= 0:
						break
					await asyncio.sleep(2.0)
					resp = client.next_page(page_token)
					results = resp.get("results", [])
					page_token = resp.get("next_page_token")
					page += 1

				if total_target and len(final_rows) >= total_target:
					break

		print(f"    City done: {city}; enriched rows: {city_counts[city]} (schools {city_school_counts[city]}) / target {city_target}")

	export_rows(final_rows, append=True)
	save_seen_place_ids(new_seen_ids)
	print(f"[✓] Wrote {len(final_rows)} new rows. Total seen IDs now: {len(new_seen_ids)}")
