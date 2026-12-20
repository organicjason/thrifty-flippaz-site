"""Read-only coverage/recorded receipts from the existing sales CSV.

Never infer payment or costs from free text or allocate a bundle across SKUs.
The existing CSV does not capture actual fees, postage or consignment payouts.
Until those are recorded, exact net profit is unavailable (not zero).
"""
import csv
import datetime as dt
import io
import re
from decimal import Decimal
from pathlib import Path

FIELDS = {"date", "slug", "where", "price", "payment", "paid"}
LEDGER = Path("data/sales/ledger.csv")


def cents(value):
    value = (value or "").strip()
    if not re.fullmatch(r"\d{1,10}(?:\.\d{1,2})?", value):
        return None
    return int(Decimal(value) * 100)


def audit(raw):
    if len(raw) > 5_000_000:
        raise ValueError("FINANCE_LEDGER_TOO_LARGE")
    reader = csv.DictReader(io.StringIO(raw, newline=""), strict=True)
    if not FIELDS.issubset(reader.fieldnames or ()) or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("FINANCE_LEDGER_HEADER")
    report = {"state": "FAILED", "records": 0, "months": {}, "missing": dict.fromkeys(
        ("date", "sku", "platform", "price", "payment", "acquisitionCost"), 0),
        "duplicateRows": 0, "netProfitCents": None,
        "netUnavailableReason": "ACTUAL_FEES_SHIPPING_AND_CONSIGNMENT_NOT_STRUCTURED"}
    seen = set()
    for row in reader:
        if report["records"] >= 50_000:
            raise ValueError("FINANCE_LEDGER_TOO_MANY_ROWS")
        if None in row or any(row.get(k) is None for k in FIELDS):
            raise ValueError("FINANCE_LEDGER_ROW")
        report["records"] += 1
        try:
            day = dt.date.fromisoformat(row["date"])
        except ValueError:
            day = None
        sku = row["slug"].strip()
        price, paid = cents(row["price"]), cents(row["paid"])
        absent = {"date": day is None, "sku": not sku, "platform": not row["where"].strip(),
                  "price": price is None or price <= 0, "payment": not row["payment"].strip(),
                  "acquisitionCost": paid is None}
        for field, missing in absent.items():
            report["missing"][field] += int(missing)
        # A known SKU/channel/date is a sale identity. Do not silently double
        # count same-item repeated receipts; blank SKUs cannot be reconciled.
        key = (day, sku, row["where"].strip().casefold())
        duplicate = bool(sku and day and key in seen)
        if sku and day:
            seen.add(key)
        report["duplicateRows"] += int(duplicate)
        if day is None:
            continue
        month = report["months"].setdefault(day.strftime("%Y-%m"), {
            "records": 0, "unreconciledRecords": 0, "recordedPriceCents": 0,
            "pricedRecords": 0, "recordedCostCents": 0, "costedRecords": 0})
        month["records"] += 1
        month["unreconciledRecords"] += int(any(absent.values()) or duplicate)
        if duplicate:
            continue
        # These are *recorded* subtotals only, not reconciled revenue or COGS:
        # they can include shipping charged to buyers and unknown-SKU receipts.
        if price is not None and price > 0:
            month["recordedPriceCents"] += price
            month["pricedRecords"] += 1
        if paid is not None:
            month["recordedCostCents"] += paid
            month["costedRecords"] += 1
    return report


def read(path=LEDGER):
    if path.stat().st_size > 5_000_000:
        raise ValueError("FINANCE_LEDGER_TOO_LARGE")
    return audit(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    # No figures or private notes printed to public runner logs.
    try:
        result = read()
        print("FAILED finance: records=%s; %s" % (result["records"], result["netUnavailableReason"]))
    except (OSError, ValueError, csv.Error):
        print("FAILED finance: LEDGER_UNAVAILABLE_OR_INVALID")
    raise SystemExit(1)
