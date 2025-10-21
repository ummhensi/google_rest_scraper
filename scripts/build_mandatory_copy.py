import argparse
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from openpyxl import load_workbook, Workbook
from openpyxl.worksheet.worksheet import Worksheet
import tldextract, re

# Mandatory fields to CHECK (must be present/valid)
MANDATORY_FIELDS = [
	"Business Name","Type Of Business","Longitude","Latitude","Elevation (m)","Contact email","Website",
]

# Email acceptance: free providers OR same domain as website
FREE_PROVIDERS = {
	"gmail.com","yahoo.com","yahoo.co.uk","outlook.com","hotmail.com","live.com",
	"aol.com","icloud.com","me.com","proton.me","protonmail.com","yandex.com","zoho.com","gmx.com"
}
EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
EXTRACT = tldextract.TLDExtract(suffix_list_urls=None)  # no network

def is_empty(v: Any) -> bool:
	return (v is None) or (isinstance(v, str) and v.strip() == "")

def is_num(v: Any) -> bool:
	try: float(v); return True
	except Exception: return False

def reg_domain(host_or_url: Any) -> str:
	if not isinstance(host_or_url, str) or not host_or_url: return ""
	h = host_or_url.strip().lower()
	if h.startswith("http://"): h = h[7:]
	elif h.startswith("https://"): h = h[8:]
	h = h.split("/", 1)[0]
	ext = EXTRACT(h)
	return ext.registered_domain or ""

def norm_site(url: Any) -> str:
	if not isinstance(url, str): return ""
	u = url.strip().lower()
	if u.startswith("http://"): u = u[7:]
	elif u.startswith("https://"): u = u[8:]
	return u[:-1] if u.endswith("/") else u

def email_allowed(email: Any, website: Any) -> bool:
	if not isinstance(email, str) or not EMAIL_REGEX.match(email.strip()): return False
	e = email.strip().lower()
	edom = e.split("@")[-1]
	ereg = reg_domain(edom)
	if ereg in FREE_PROVIDERS: return True
	sreg = reg_domain(website)
	return (ereg and sreg and ereg == sreg)

def read_header(ws: Worksheet) -> List[str]:
	return [ (ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column+1) ]

def read_rows_as_dicts(ws: Worksheet) -> List[Dict[str, Any]]:
	headers = read_header(ws)
	out: List[Dict[str, Any]] = []
	for r in range(2, ws.max_row+1):
		row: Dict[str, Any] = {}
		for c, h in enumerate(headers, start=1):
			row[h] = ws.cell(row=r, column=c).value
		out.append(row)
	return out

def ensure_dest_sheet(dst_path: Path, sheet_name: str, source_headers: List[str]) -> Worksheet:
	"""Create or open dst, ensure sheet exists and header == source_headers (migrate if needed)."""
	if dst_path.exists():
		wb = load_workbook(filename=str(dst_path))
	else:
		wb = Workbook()
		# if new, clear default sheet name to our target
		if wb.active.title != sheet_name:
			wb.active.title = sheet_name
	# Get or create sheet
	if sheet_name in wb.sheetnames:
		ws = wb[sheet_name]
		# If header mismatches, migrate existing rows to new header mapping
		dest_headers = read_header(ws)
		if dest_headers != source_headers:
			existing = read_rows_as_dicts(ws)
			# Rebuild sheet with source_headers
			del wb[sheet_name]
			ws = wb.create_sheet(sheet_name)
			for j,h in enumerate(source_headers, start=1):
				ws.cell(row=1, column=j, value=h)
			row_idx = 2
			for row in existing:
				for j,h in enumerate(source_headers, start=1):
					ws.cell(row=row_idx, column=j, value=row.get(h, ""))
				row_idx += 1
	else:
		ws = wb.create_sheet(sheet_name) if wb.sheetnames else wb.active
		# Write header
		for j,h in enumerate(source_headers, start=1):
			ws.cell(row=1, column=j, value=h)
	wb.save(str(dst_path))
	return load_workbook(filename=str(dst_path)) [sheet_name]

def load_existing_keys(ws: Worksheet) -> Set[Tuple[str,str]]:
	# Key = (business_name_lower, normalized_website)
	headers = read_header(ws)
	try:
		name_col = headers.index("Business Name") + 1
		site_col = headers.index("Website") + 1
	except ValueError:
		return set()
	keys: Set[Tuple[str,str]] = set()
	for r in range(2, ws.max_row+1):
		name = ws.cell(row=r, column=name_col).value or ""
		site = ws.cell(row=r, column=site_col).value or ""
		keys.add((str(name).strip().lower(), norm_site(site)))
	return keys

def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--src", default="data/output.xlsx", help="Source workbook (kept intact)")
	ap.add_argument("--dst", default="data/output_mandatory.xlsx", help="Destination workbook to append")
	ap.add_argument("--sheet", default="MandatoryAll", help="Destination sheet name")
	args = ap.parse_args()

	src_path = Path(args.src)
	dst_path = Path(args.dst)
	if not src_path.exists(): raise SystemExit(f"Source file not found: {src_path}")

	# Load source sheet and full header
	src_wb = load_workbook(filename=str(src_path), data_only=True)
	src_ws = src_wb["Data"] if "Data" in src_wb.sheetnames else src_wb.active
	source_headers = read_header(src_ws)

	# Ensure mandatory columns exist in source
	missing = [h for h in MANDATORY_FIELDS if h not in source_headers]
	if missing: raise SystemExit(f"Missing mandatory columns in source: {missing}")

	# Prepare destination sheet with EXACT same header as source
	dest_ws = ensure_dest_sheet(dst_path, args.sheet, source_headers)
	existing_keys = load_existing_keys(dest_ws)
	dest_row = dest_ws.max_row + 1 if dest_ws.max_row >= 1 else 2

	appended = dup = invalid = 0

	# Build a map from header to column index for fast access
	idx = {h: (source_headers.index(h)+1) for h in source_headers}

	for r in range(2, src_ws.max_row + 1):
		row = {h: src_ws.cell(row=r, column=idx[h]).value for h in source_headers}
		# Mandatory checks
		name = row.get("Business Name")
		typ  = row.get("Type Of Business")
		lon  = row.get("Longitude")
		lat  = row.get("Latitude")
		elev = row.get("Elevation (m)")
		email= row.get("Contact email")
		site = row.get("Website")

		if is_empty(name) or is_empty(typ) or is_empty(email) or is_empty(site):
			invalid += 1; continue
		if not (is_num(lon) and is_num(lat) and is_num(elev)):
			invalid += 1; continue
		if not email_allowed(email, site):
			invalid += 1; continue

		key = (str(name).strip().lower(), norm_site(site))
		if key in existing_keys:
			dup += 1; continue

		# Append the ENTIRE row (all columns), preserving blanks for non-mandatory fields
		for j,h in enumerate(source_headers, start=1):
			dest_ws.cell(row=dest_row, column=j, value=row.get(h, ""))
		existing_keys.add(key)
		dest_row += 1
		appended += 1

	dest_wb = dest_ws.parent
	dest_wb.save(str(dst_path))
	print(f"Appended +{appended} rows to {dst_path} (skipped dup={dup}, invalid/filtered={invalid})")

if __name__ == "__main__":
	main()
