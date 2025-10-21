import argparse, csv, re
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from openpyxl import load_workbook, Workbook
from openpyxl.worksheet.worksheet import Worksheet
import tldextract

# Mandatory fields to CHECK for inclusion into the A file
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

def ensure_dest_sheet(dst_path: Path, sheet_name: str, headers: List[str]) -> Worksheet:
    """Create or open dst, ensure sheet exists and header matches headers (migrate if needed)."""
    if dst_path.exists():
        wb = load_workbook(filename=str(dst_path))
    else:
        wb = Workbook()
        if wb.active.title != sheet_name:
            wb.active.title = sheet_name
    if sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        current = [(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column+1)]
        if current != headers:
            # migrate rows to new header
            existing_rows: List[Dict[str, Any]] = []
            old_headers = current
            if old_headers:
                for r in range(2, ws.max_row+1):
                    row = {old_headers[c-1]: ws.cell(row=r, column=c).value for c in range(1, ws.max_column+1)}
                    existing_rows.append(row)
            del wb[sheet_name]
            ws = wb.create_sheet(sheet_name)
            for j,h in enumerate(headers, start=1):
                ws.cell(row=1, column=j, value=h)
            rr = 2
            for row in existing_rows:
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
        keys.add((str(name).strip().lower(), norm_site(site)))
    return keys

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="data/output.csv", help="Source CSV (unchanged)")
    ap.add_argument("--a-dst", default="data/output_mandatory.xlsx", help="Destination A XLSX (append)")
    ap.add_argument("--a-sheet", default="MandatoryAll", help="Destination A sheet name")
    ap.add_argument("--rest-dst", default="data/output_rest.xlsx", help="Destination Rest XLSX (append)")
    ap.add_argument("--rest-sheet", default="RestAll", help="Destination Rest sheet name")
    args = ap.parse_args()

    csv_path = Path(args.src)
    if not csv_path.exists():
        raise SystemExit(f"CSV not found: {csv_path}")

    # Read CSV
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        source_headers = reader.fieldnames or []
        if not source_headers:
            raise SystemExit("CSV has no header row.")
        missing = [h for h in MANDATORY_FIELDS if h not in source_headers]
        if missing:
            raise SystemExit(f"Missing mandatory columns in CSV: {missing}")
        rows = list(reader)

    # Prepare A destination (full headers)
    a_ws = ensure_dest_sheet(Path(args.a_dst), args.a_sheet, source_headers)
    a_existing = load_existing_keys(a_ws)
    a_row = a_ws.max_row + 1 if a_ws.max_row >= 1 else 2

    # Prepare Rest destination (headers without Contact email)
    rest_headers = list(source_headers)
    rest_ws = ensure_dest_sheet(Path(args.rest_dst), args.rest_sheet, rest_headers)
    rest_existing = load_existing_keys(rest_ws)
    rest_row = rest_ws.max_row + 1 if rest_ws.max_row >= 1 else 2

    accepted_keys: Set[Tuple[str,str]] = set(a_existing)  # anything already in A is "accepted"

    a_appended = a_dupe = a_invalid = 0
    # First pass: fill A
    for row in rows:
        name = row.get("Business Name"); typ = row.get("Type Of Business")
        lon = row.get("Longitude"); lat = row.get("Latitude"); elev = row.get("Elevation (m)")
        email = row.get("Contact email"); site = row.get("Website")

        if is_empty(name) or is_empty(typ) or is_empty(email) or is_empty(site):
            a_invalid += 1; continue
        if not (is_num(lon) and is_num(lat) and is_num(elev)):
            a_invalid += 1; continue
        if not email_allowed(email, site):
            a_invalid += 1; continue

        key = (str(name).strip().lower(), norm_site(site))
        if key in a_existing:
            a_dupe += 1; continue

        # append full row to A
        for j,h in enumerate(source_headers, start=1):
            a_ws.cell(row=a_row, column=j, value=row.get(h, ""))
        a_row += 1
        a_existing.add(key)
        accepted_keys.add(key)
        a_appended += 1

    # Second pass: fill Rest with complement of A
    rest_appended = rest_dupe = 0
    for row in rows:
        key = (str(row.get("Business Name","")).strip().lower(), norm_site(row.get("Website","")))
        if key in accepted_keys:
            continue  # already in A
        if key in rest_existing:
            rest_dupe += 1
            continue
        # append row without Contact email column
        for j,h in enumerate(rest_headers, start=1):
            rest_ws.cell(row=rest_row, column=j, value=row.get(h, ""))
        rest_row += 1
        rest_existing.add(key)
        rest_appended += 1

    # Save both
    a_ws.parent.save(str(Path(args.a_dst)))
    rest_ws.parent.save(str(Path(args.rest_dst)))

    print(f"A: +{a_appended} (dupe {a_dupe}, invalid/filtered {a_invalid}) -> {args.a_dst}:{args.a_sheet}")
    print(f"Rest: +{rest_appended} (dupe {rest_dupe}) -> {args.rest_dst}:{args.rest_sheet}")

if __name__ == "__main__":
    main()
