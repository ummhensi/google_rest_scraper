from __future__ import annotations

import os
import csv
from typing import Dict, List

import xlsxwriter

from src import config


def ensure_dir(path: str) -> None:
	os.makedirs(path, exist_ok=True)


def _column_autowidth(values: List[str], minimum: int = 8, maximum: int = 60) -> int:
	width = max((len(v) for v in values), default=minimum)
	return max(minimum, min(width + 2, maximum))


COLUMNS = [
	"Business Name",
	"Type Of Business",
	"Longitude",
	"Latitude",
	"Elevation (m)",
	"Contact email",
	"Contact page",
	"City",
	"Country",
	"Instagram",
	"Facebook",
	"X",
	"TikTok",
	"YouTube",
	"LinkedIn",
	"Pinterest",
	"Rating (Google)",
	"Reviews (Number)",
	"Website",
	"Logo URL",
]


def _read_existing(csv_path: str) -> List[Dict]:
	if not os.path.exists(csv_path):
		return []
	with open(csv_path, "r", encoding="utf-8") as f:
		reader = csv.DictReader(f)
		return [dict(row) for row in reader]


def export_rows(rows: List[Dict], append: bool = True) -> None:
	ensure_dir(config.EXPORT_DIR)
	csv_path = os.path.join(config.EXPORT_DIR, "output.csv")
	xlsx_path = os.path.join(config.EXPORT_DIR, "output.xlsx")

	new_rows = [{c: r.get(c, "") for c in COLUMNS} for r in rows]

	all_rows = _read_existing(csv_path) if append else []
	if all_rows:
		all_rows = [{c: r.get(c, "") for c in COLUMNS} for r in all_rows]
	all_rows.extend(new_rows)

	with open(csv_path, "w", newline="", encoding="utf-8") as f:
		w = csv.DictWriter(f, fieldnames=COLUMNS)
		w.writeheader()
		for r in all_rows:
			w.writerow(r)

	wb = xlsxwriter.Workbook(xlsx_path)
	ws = wb.add_worksheet("Data")
	header_fmt = wb.add_format({"bold": True, "bg_color": "#EFEFEF"})

	for j, name in enumerate(COLUMNS):
		ws.write(0, j, name, header_fmt)

	for i, row in enumerate(all_rows, start=1):
		for j, name in enumerate(COLUMNS):
			ws.write(i, j, row.get(name, ""))

	for j, name in enumerate(COLUMNS):
		vals = [name] + [str(r.get(name, "")) for r in all_rows[:500]]
		ws.set_column(j, j, _column_autowidth(vals))

	wb.close()
