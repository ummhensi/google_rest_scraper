import sys, csv
from pathlib import Path
import xlsxwriter

def auto_width(values, mi=8, ma=60):
	w = max((len(v) for v in values), default=mi)
	return max(mi, min(w + 2, ma))

def main():
	if len(sys.argv) < 3:
		print("Usage: python scripts/csv_to_xlsx.py <input.csv> <output.xlsx>")
		sys.exit(1)
	csv_path = Path(sys.argv[1])
	xlsx_path = Path(sys.argv[2])
	if not csv_path.exists():
		print(f"CSV not found: {csv_path}"); sys.exit(2)

	with open(csv_path, "r", encoding="utf-8") as f:
		reader = csv.DictReader(f)
		cols = reader.fieldnames or []
		rows = list(reader)

	wb = xlsxwriter.Workbook(str(xlsx_path))
	ws = wb.add_worksheet("Data")
	header_fmt = wb.add_format({"bold": True, "bg_color": "#EFEFEF"})

	# Header
	for j, c in enumerate(cols):
		ws.write(0, j, c, header_fmt)

	# Rows
	for i, r in enumerate(rows, start=1):
		for j, c in enumerate(cols):
			val = r.get(c, "")
			# try numeric cast for nicer Excel sorting
			try:
				if val is None or val == "":
					ws.write(i, j, "")
				else:
					num = float(val)
					# keep leading zeros like zip if present
					if val.strip().lstrip("+-").replace(".","",1).isdigit():
						ws.write_number(i, j, num)
					else:
						ws.write(i, j, val)
			except Exception:
				ws.write(i, j, val)

	# Basic column widths
	for j, c in enumerate(cols):
		sample = [c] + [str(r.get(c, "")) for r in rows[:500]]
		ws.set_column(j, j, auto_width(sample))

	wb.close()
	print(f"Wrote {xlsx_path} from {csv_path}")

if __name__ == "__main__":
	main()
