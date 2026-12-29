"""Generate three synthetic practice CRM input files with a fixed random seed.

Usage:
    python samples/practice/make_practice.py [output_dir]
"""

import csv
import random
import sys
from pathlib import Path

from openpyxl import Workbook

SEED = 20261229
DOMAINS = ("example.com", "example.org", "example.net")
US_FIRST = ("Ada", "Grace", "Alan", "Linus", "Nadia", "Devon", "Maya", "Omar", "Clara", "Eli")
US_LAST = ("Lovelace", "Hopper", "Turing", "Brooks", "Patel", "Carter", "Nguyen", "Singh", "Reed", "Hill")
EU_FIRST = ("René", "Élodie", "Søren", "José", "François", "Lukas", "Hanna", "Björn", "Katrin", "André")
EU_LAST = ("Müller", "Böhnke", "Brünn", "Schröder", "Lefèvre", "García", "Lindqvist", "Kowalski", "Weiß", "Dufour")
EU_COUNTRIES = ("Deutschland", "Österreich", "Schweiz", "Frankreich", "Spanien")
COMPANIES = ("Acme Labs", "Northstar Freight", "Harbor Tools", "Cedar Analytics", "Summit Retail")
PHONE_TEMPLATES = ("({a}) 555-{n:04d}", "+1 {a}-555-{n:04d}", "{a}.555.{n:04d}", "1-{a}-555-{n:04d}")


def _write_tradeshow_csv(out_dir, rng):
    """Dataset A: US trade-show CSV with title lines, mixed phones, duplicates, unsubscribe."""
    path = out_dir / "a_us_tradeshow.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        fh.write("RowMend Practice - US Trade Show Leads\n")
        fh.write("Synthetic data only; reserved example.* domains\n")
        writer = csv.writer(fh)
        writer.writerow(["lead_id", "first_name", "last_name", "company", "email", "phone",
                         "state", "country", "unsubscribed", "created_date"])
        # Planted rows (header is row 3; data starts at row 4):
        writer.writerow(["US-0001", "Ada", "Lovelace", "Acme Labs Inc", "ada.lovelace@example.com",
                         "(415) 555-0101", "CA", "US", "yes", "2025-03-10"])
        writer.writerow(["US-0002", "Ada", "Lovelace", "Acme Labs Inc", "ada.lovelace@example.com",
                         "415.555.0101", "California", "USA", "no", "2025-03-11"])
        writer.writerow(["US-0003", "Grace", "Hopper", "Northstar Freight", "not-an-email",
                         "(212) 555-0102", "NY", "US", "no", "2025-03-12"])
        writer.writerow(["", "Alan", "Turing", "Harbor Tools", "alan.turing@example.org",
                         "(312) 555-0103", "IL", "US", "no", "2025-03-13"])
        writer.writerow(["US-0005", "Maya", "Patel", "Cedar Analytics", "maya.patel@example.net",
                         "123", "TX", "US", "no", "2025-03-14"])
        for idx in range(6, 301):
            fn, ln = rng.choice(US_FIRST), rng.choice(US_LAST)
            area = rng.choice((212, 312, 415, 512, 617))
            phone = rng.choice(PHONE_TEMPLATES).format(a=area, n=rng.randint(1000, 9999))
            dom = rng.choice(DOMAINS)
            writer.writerow([
                f"US-{idx:04d}", fn, ln, rng.choice(COMPANIES),
                f"{fn.lower()}.{ln.lower()}.{idx}@{dom}", phone,
                rng.choice(("CA", "NY", "TX", "WA", "IL")), "US",
                rng.choice(("yes", "no")), f"2025-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
            ])
    return path


def _write_eu_csv(out_dir, rng):
    """Dataset B: semicolon-separated Windows-1252 European export with dd/mm/yyyy dates."""
    path = out_dir / "b_eu_export.csv"
    with path.open("w", encoding="cp1252", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(["lead_id", "first_name", "last_name", "company", "email", "phone",
                         "country", "created_date"])
        # Planted rows (header is row 1; data starts at row 2):
        writer.writerow(["", "René", "Müller", "Acme Labs GmbH", "rene.muller@example.com",
                         "+49 30 123456", "Deutschland", "15/04/2025"])
        writer.writerow(["EU-0002", "Élodie", "Lefèvre", "Harbor Tools SARL", "elodie@mailinator.com",
                         "+33 1 42 68 53 00", "Frankreich", "20/05/2025"])
        writer.writerow(["EU-0003", "Søren", "Lindqvist", "Cedar Analytics AB", "soren@example.org",
                         "+49 40 987654", "Atlantis", "25/06/2025"])
        for idx in range(4, 301):
            fn, ln = rng.choice(EU_FIRST), rng.choice(EU_LAST)
            dom = rng.choice(DOMAINS)
            slug = f"user{idx}@{dom}"
            country = rng.choice(EU_COUNTRIES)
            day, month, year = rng.randint(1, 28), rng.randint(1, 12), rng.choice((2024, 2025))
            writer.writerow([
                f"EU-{idx:04d}", fn, ln, rng.choice(COMPANIES), slug,
                f"+49 30 {rng.randint(100000, 999999)}", country, f"{day:02d}/{month:02d}/{year}",
            ])
    return path


def _write_excel_crm(out_dir, rng):
    """Dataset C: Excel workbook with an empty sheet, merged headers, total row, lost zeros, formulas."""
    path = out_dir / "c_excel_crm.xlsx"
    wb = Workbook()
    wb.active.title = "EmptySheet"
    ws = wb.create_sheet("Leads")
    ws.append(["Lead", "Contact", None, None, "Company", None, None])
    ws.merge_cells("B1:D1")
    ws.merge_cells("E1:G1")
    ws.append(["lead_id", "first_name", "last_name", "email", "company", "postal_code", "notes"])
    # Planted rows (header rows 1-2; data starts at row 3):
    ws.append(["XL-0001", "Clara", "Reed", "clara.reed@example.com", "Acme Labs", 2134, "regular note"])
    ws.append(["XL-0002", "Eli", "Hill", "eli.hill@example.org", "Harbor Tools", 10001, "=SUM(1,2)"])
    ws.cell(ws.max_row, 7).data_type = "s"  # text that looks like a formula, not a formula
    ws.append(["", "Nadia", "Patel", "nadia.patel@example.net", "Cedar Analytics", 94105, "missing id"])
    ws.append(["XL-0004", "Devon", "Carter", "bad@@example.com", "Summit Retail", 60601, "bad email"])
    for idx in range(5, 301):
        fn, ln = rng.choice(US_FIRST), rng.choice(US_LAST)
        ws.append([
            f"XL-{idx:04d}", fn, ln, f"{fn.lower()}.{ln.lower()}.{idx}@{rng.choice(DOMAINS)}",
            rng.choice(COMPANIES), rng.choice((2134, 7030, 10001, 30301, 94105)), "ok",
        ])
    ws.append(["Total", "300", None, None, None, None, None])
    extra = wb.create_sheet("Archive")
    extra.append(["lead_id", "notes"])
    extra.append(["AR-0001", "archived note"])
    wb.save(path)
    return path


def generate_all(out_dir=None):
    """Generate all three practice files deterministically and return their paths."""
    target = Path(out_dir) if out_dir else Path(__file__).resolve().parent
    target.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    return {
        "a": _write_tradeshow_csv(target, rng),
        "b": _write_eu_csv(target, rng),
        "c": _write_excel_crm(target, rng),
    }


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else None
    paths = generate_all(out)
    for key, p in paths.items():
        print(f"Wrote dataset {key}: {p}")
