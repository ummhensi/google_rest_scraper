import argparse
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from openpyxl import load_workbook, Workbook
from openpyxl.worksheet.worksheet import Worksheet


def read_headers(ws: Worksheet) -> List[str]:
	return [(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column + 1)]


def load_sheet(path: Path, sheet_hint: str | None) -> Tuple[Worksheet, List[str]]:
	wb = load_workbook(filename=str(path), data_only=True)
	if sheet_hint and sheet_hint in wb.sheetnames:
		ws = wb[sheet_hint]
	elif "Data" in wb.sheetnames:
		ws = wb["Data"]
	else:
		ws = wb.active
	return ws, read_headers(ws)


def ensure_dest_sheet(dst_path: Path, sheet_name: str, headers: List[str]) -> Worksheet:
	if dst_path.exists():
		wb = load_workbook(filename=str(dst_path))
	else:
		wb = Workbook()
		if wb.active.title != sheet_name:
			wb.active.title = sheet_name

	if sheet_name in wb.sheetnames:
		ws = wb[sheet_name]
		curr = read_headers(ws)
		if curr != headers:
			# migrate existing rows to new header order
			existing_rows: List[Dict[str, Any]] = []
			old_headers = curr
			if old_headers:
				for r in range(2, ws.max_row + 1):
					row = {old_headers[c - 1]: ws.cell(row=r, column=c).value for c in range(1, ws.max_column + 1)}
					existing_rows.append(row)
			del wb[sheet_name]
			ws = wb.create_sheet(sheet_name)
			for j, h in enumerate(headers, start=1):
				ws.cell(row=1, column=j, value=h)
			rr = 2
			for row in existing_rows:
				for j, h in enumerate(headers, start=1):
					ws.cell(row=rr, column=j, value=row.get(h, ""))
				rr += 1
	else:
		ws = wb.create_sheet(sheet_name) if wb.sheetnames else wb.active
		for j, h in enumerate(headers, start=1):
			ws.cell(row=1, column=j, value=h)

	wb.save(str(dst_path))
	return load_workbook(filename=str(dst_path)) [sheet_name]


def build_key(name: Any, site: Any) -> Tuple[str, str]:
	n = ("" if name is None else str(name)).strip().lower()
	s = ("" if site is None else str(site)).strip().lower()
	if s.startswith("http://"): s = s[7:]
	elif s.startswith("https://"): s = s[8:]
	if s.endswith("/"): s = s[:-1]
	return (n, s)


def load_existing_keys(ws: Worksheet, headers: List[str], key_cols: Tuple[str, str]) -> Set[Tuple[str, str]]:
	keys: Set[Tuple[str, str]] = set()
	try:
		name_idx = headers.index(key_cols[0]) + 1
		site_idx = headers.index(key_cols[1]) + 1
	except ValueError:
		return keys
	for r in range(2, ws.max_row + 1):
		name = ws.cell(row=r, column=name_idx).value
		site = ws.cell(row=r, column=site_idx).value
		keys.add(build_key(name, site))
	return keys


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--src", default="data/scrapped.xlsx", help="Source workbook (scraped)")
	ap.add_argument("--src-sheet", default="Scraped", help="Source sheet name")
	ap.add_argument("--dst", default="data/output_mandatory2.xlsx", help="Destination workbook to merge into")
	ap.add_argument("--dst-sheet", default="MandatoryAll", help="Destination sheet name")
	ap.add_argument("--max-total", type=int, default=10000, help="Max total rows (excluding header) in destination")
	ap.add_argument("--key-cols", default="Business Name,Website", help="Key columns (comma-separated)")
	args = ap.parse_args()

	src_path = Path(args.src)
	dst_path = Path(args.dst)
	if not src_path.exists():
		raise SystemExit(f"Source not found: {src_path}")

	# Load source
	src_ws, src_headers = load_sheet(src_path, args.src_sheet)

	# Prepare destination (use destination header if file exists; otherwise adopt src header)
	if dst_path.exists():
		tmp_ws, dst_headers = load_sheet(dst_path, args.dst_sheet)
	else:
		dst_headers = list(src_headers)

	# Ensure both key columns exist
	k1, k2 = [s.strip() for s in args.key_cols.split(",", 1)]
	if k1 not in src_headers or k2 not in src_headers:
		raise SystemExit(f"Key columns {k1},{k2} not present in source headers")
	if k1 not in dst_headers or k2 not in dst_headers:
		# if dest header missing keys, extend
		for col in (k1, k2):
			if col not in dst_headers:
				dst_headers.append(col)

	# Make sure destination sheet exists with final header
	dst_ws = ensure_dest_sheet(dst_path, args.dst_sheet, dst_headers)

	# Build existing key set and current count
	existing_keys = load_existing_keys(dst_ws, dst_headers, (k1, k2))
	current_total = max(0, dst_ws.max_row - 1)

	# Map header positions
	src_idx = {h: i + 1 for i, h in enumerate(src_headers)}
	dst_pos = {h: j + 1 for j, h in enumerate(dst_headers)}

	# Append until reaching max_total
	appended = 0
	for r in range(2, src_ws.max_row + 1):
		if current_total >= args.max_total:
			break

		row = {h: src_ws.cell(row=r, column=src_idx[h]).value for h in src_headers}
		key = build_key(row.get(k1, ""), row.get(k2, ""))

		if not key[0] or not key[1]:
			continue
		if key in existing_keys:
			continue

		# Append full row mapped to destination headers (fill blanks for missing columns)
		dst_row_idx = dst_ws.max_row + 1 if dst_ws.max_row >= 1 else 2
		for h, pos in dst_pos.items():
			dst_ws.cell(row=dst_row_idx, column=pos, value=row.get(h, ""))
		existing_keys.add(key)
		current_total += 1
		appended += 1

	# Save
	dst_ws.parent.save(str(dst_path))
	print(f"Merged +{appended} rows into {args.dst}:{args.dst_sheet} (total now {current_total}, cap {args.max_total})")


if __name__ == "__main__":
	main()
