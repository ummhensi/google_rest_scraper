from __future__ import annotations

import math
import time
from typing import Dict, List, Optional, Tuple

import googlemaps
from googlemaps import elevation as gmaps_elevation
from tenacity import retry, stop_after_attempt, wait_exponential_jitter


class PlacesClient:
	def __init__(self, api_key: str, requests_per_second: float = 5.0) -> None:
		self.gmaps = googlemaps.Client(key=api_key)
		self.min_interval = 1.0 / max(1.0, requests_per_second)
		self._last_call_ts = 0.0

	def _throttle(self) -> None:
		now = time.time()
		elapsed = now - self._last_call_ts
		if elapsed < self.min_interval:
			time.sleep(self.min_interval - elapsed)
		self._last_call_ts = time.time()

	# ---------- Geocoding ----------
	@retry(wait=wait_exponential_jitter(initial=1, max=10), stop=stop_after_attempt(5))
	def geocode_city(self, city: str) -> Tuple[float, float]:
		self._throttle()
		results = self.gmaps.geocode(city)
		if not results:
			raise RuntimeError(f"No geocoding result for city: {city}")
		loc = results[0]["geometry"]["location"]
		return float(loc["lat"]), float(loc["lng"])

	# ---------- Text Search (for schools) ----------
	@retry(wait=wait_exponential_jitter(initial=1, max=10), stop=stop_after_attempt(5))
	def text_search_page(self, query: str, location: Tuple[float, float], radius: int) -> Dict:
		self._throttle()
		return self.gmaps.places(query=query, location=location, radius=radius)

	@retry(wait=wait_exponential_jitter(initial=1, max=10), stop=stop_after_attempt(5))
	def next_page(self, page_token: str) -> Dict:
		self._throttle()
		return self.gmaps.places(page_token=page_token)

	def search_city_queries(
		self,
		city: str,
		queries: List[str],
		radius_m: int,
		per_query_page_limit: int,
	) -> List[Dict]:
		lat, lng = self.geocode_city(city)
		all_results: List[Dict] = []
		seen_place_ids = set()

		for query in queries:
			page_count = 0
			resp = self.text_search_page(query=query, location=(lat, lng), radius=radius_m)
			results = resp.get("results", [])
			for r in results:
				pid = r.get("place_id")
				if pid and pid not in seen_place_ids:
					seen_place_ids.add(pid)
					all_results.append(r)

			next_token = resp.get("next_page_token")
			while next_token and page_count + 1 < per_query_page_limit:
				time.sleep(2.0)
				resp = self.next_page(next_token)
				results = resp.get("results", [])
				for r in results:
					pid = r.get("place_id")
					if pid and pid not in seen_place_ids:
						seen_place_ids.add(pid)
						all_results.append(r)
				next_token = resp.get("next_page_token")
				page_count += 1

		return all_results

	# ---------- Nearby Search (grid mode) ----------
	@retry(wait=wait_exponential_jitter(initial=1, max=10), stop=stop_after_attempt(5))
	def nearby_page(self, location: Tuple[float, float], radius_m: int, place_type: str, page_token: Optional[str] = None, keyword: Optional[str] = None) -> Dict:
		self._throttle()
		return self.gmaps.places_nearby(
			location=location,
			radius=radius_m,
			type=place_type,
			page_token=page_token,
			keyword=keyword,
		)

	def nearby_search_all(self, location: Tuple[float, float], radius_m: int, place_type: str, per_page_limit: int) -> List[Dict]:
		all_results: List[Dict] = []
		seen_ids = set()
		page_count = 0

		resp = self.nearby_page(location, radius_m, place_type, page_token=None)
		results = resp.get("results", [])
		for r in results:
			pid = r.get("place_id")
			if pid and pid not in seen_ids:
				seen_ids.add(pid)
				all_results.append(r)
		next_token = resp.get("next_page_token")

		while next_token and page_count + 1 < per_page_limit:
			time.sleep(2.0)
			resp = self.nearby_page(location, radius_m, place_type, page_token=next_token)
			results = resp.get("results", [])
			for r in results:
				pid = r.get("place_id")
				if pid and pid not in seen_ids:
					seen_ids.add(pid)
					all_results.append(r)
			next_token = resp.get("next_page_token")
			page_count += 1

		return all_results

	# ---------- Place Details ----------
	@retry(wait=wait_exponential_jitter(initial=1, max=10), stop=stop_after_attempt(5))
	def get_place_details(self, place_id: str, fields: Optional[List[str]] = None) -> Dict:
		self._throttle()
		return self.gmaps.place(place_id=place_id, fields=fields)

	# ---------- Elevation ----------
	@retry(wait=wait_exponential_jitter(initial=1, max=10), stop=stop_after_attempt(5))
	def get_elevations(self, locations: List[Tuple[float, float]]) -> List[Optional[float]]:
		out: List[Optional[float]] = []
		chunk_size = 200
		for i in range(0, len(locations), chunk_size):
			chunk = locations[i:i+chunk_size]
			self._throttle()
			try:
				resp = gmaps_elevation.elevation(self.gmaps, chunk) or []
				for item in resp:
					out.append(float(item.get("elevation")) if item and "elevation" in item else None)
			except Exception:
				out.extend([None] * len(chunk))
		return out


def extract_country_from_components(components: List[Dict]) -> Optional[str]:
	for c in components:
		if "country" in c.get("types", []):
			return c.get("long_name") or c.get("short_name")
	return None


def map_place_record(
	base_result: Dict,
	details_result: Dict,
	requested_city: str,
) -> Dict:
	details = details_result.get("result", {})
	name = details.get("name") or base_result.get("name")
	geometry = details.get("geometry") or base_result.get("geometry") or {}
	loc = geometry.get("location") or {}
	lat = loc.get("lat")
	lng = loc.get("lng")
	rating = details.get("rating") or base_result.get("rating")
	reviews = details.get("user_ratings_total") or base_result.get("user_ratings_total")
	address_components = details.get("address_component") or details.get("address_components") or []
	country = extract_country_from_components(address_components) or "United States"
	website = details.get("website")

	return {
		"Business Name": name or "",
		"Latitude": lat,
		"Longitude": lng,
		"Elevation (m)": None,
		"Rating (Google)": rating,
		"Reviews (Number)": reviews,
		"City": requested_city,
		"Country": country,
		"Website": website or "",
		"place_id": details.get("place_id") or base_result.get("place_id"),
	}
