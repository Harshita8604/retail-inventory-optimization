"""Raw UCI file -> cleaned SQLite tables. Counts of every rule go to cleaning_log."""
import sqlite3
import zipfile
from pathlib import Path

import pandas as pd

import config as c

RENAME = {
    "Invoice": "invoice", "InvoiceNo": "invoice", "StockCode": "stock_code",
    "Description": "description", "Quantity": "quantity", "InvoiceDate": "invoice_date",
    "Price": "price", "UnitPrice": "price", "Customer ID": "customer_id",
    "CustomerID": "customer_id", "Country": "country",
}
PRODUCT_CODE = r"^\d{5}[A-Z]{0,2}$"  # drops POST, DOT, M, BANK CHARGES, AMAZONFEE, ...


def read_raw(path):
    """Return one DataFrame per sheet, oldest first."""
    path = Path(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
            sheets = pd.read_excel(z.open(name), sheet_name=None, dtype={"Invoice": str, "InvoiceNo": str, "StockCode": str})
    else:
        sheets = pd.read_excel(path, sheet_name=None, dtype={"Invoice": str, "InvoiceNo": str, "StockCode": str})
    frames = []
    for df in sheets.values():
        df = df.rename(columns=RENAME)
        missing = set(RENAME.values()) - set(df.columns)
        if missing:
            raise ValueError(f"Missing columns: {sorted(missing)}")
        frames.append(df[list(dict.fromkeys(RENAME.values()))])
    return sorted(frames, key=lambda d: d["invoice_date"].min())


def find_voided(sales, cancels):
    """Sales reversed in full (same customer, product, quantity) within VOID_DAYS.

    Each cancellation voids at most one sale: the latest one before it.
    """
    keys = ["customer_id", "stock_code", "quantity"]
    s = sales.dropna(subset=["customer_id"]).reset_index(names="sale_id")
    k = cancels.dropna(subset=["customer_id"]).reset_index(names="cancel_id")
    k = k.assign(quantity=-k["quantity"])
    m = s[["sale_id", "invoice_date", *keys]].merge(
        k[["cancel_id", "invoice_date", *keys]], on=keys, suffixes=("", "_cancel"))
    gap = m["invoice_date_cancel"] - m["invoice_date"]
    m = m[(gap >= pd.Timedelta(0)) & (gap <= pd.Timedelta(days=c.VOID_DAYS))]
    m = m.sort_values("invoice_date").drop_duplicates("cancel_id", keep="last")
    m = m.drop_duplicates("sale_id")
    return m["sale_id"], m["cancel_id"]


def clean(frames):
    log = [("raw rows", sum(map(len, frames)))]

    # The two UCI sheets overlap in early December 2010: keep each invoice once.
    seen, parts, overlap = set(), [], 0
    for df in frames:
        dup = df["invoice"].isin(seen)
        overlap += int(dup.sum())
        parts.append(df[~dup])
        seen |= set(df["invoice"])
    df = pd.concat(parts, ignore_index=True)
    log.append(("removed: invoice already in earlier sheet", overlap))

    dup = df.duplicated()
    log.append(("removed: exact duplicate line", int(dup.sum())))
    df = df[~dup]

    df["stock_code"] = df["stock_code"].str.strip().str.upper()
    ok = df["stock_code"].str.match(PRODUCT_CODE, na=False)
    log.append(("removed: not a product code (postage, fees, manual)", int((~ok).sum())))
    df = df[ok]

    ok = df["price"] > 0
    log.append(("removed: price zero or negative (stock write-offs)", int((~ok).sum())))
    df = df[ok].reset_index(drop=True)

    is_cancel = df["invoice"].str.upper().str.startswith("C")
    sales = df[~is_cancel & (df["quantity"] > 0)]
    cancels = df[is_cancel & (df["quantity"] < 0)]
    log.append(("removed: sign does not match invoice type", len(df) - len(sales) - len(cancels)))

    sale_ids, cancel_ids = find_voided(sales, cancels)
    log.append((f"removed: sale fully cancelled within {c.VOID_DAYS} days", len(sale_ids)))
    log.append(("removed: the matching cancellation line", len(sale_ids)))
    sales, cancels = sales.drop(sale_ids), cancels.drop(cancel_ids)
    log += [("kept: sales lines", len(sales)), ("kept: return lines", len(cancels)),
            ("info: kept sales lines with no customer id", int(sales["customer_id"].isna().sum()))]
    return sales, cancels, pd.DataFrame(log, columns=["step", "rows"])


def run(raw_path, db_path):
    sales, returns, log = clean(read_raw(raw_path))
    # Whole Monday-Sunday weeks only, so the first and last weeks are not understated.
    lo, hi = sales["invoice_date"].min().normalize(), sales["invoice_date"].max().normalize()
    first = lo + pd.Timedelta(days=(7 - lo.weekday()) % 7)
    end = hi + pd.Timedelta(days=1)
    end -= pd.Timedelta(days=end.weekday())
    Path(db_path).unlink(missing_ok=True)
    with sqlite3.connect(db_path) as con:
        for name, df in (("sales", sales), ("returns", returns)):
            day = df["invoice_date"].dt.normalize()
            df = df.assign(
                revenue=(df["quantity"] * df["price"]).round(2),
                week=(day - pd.to_timedelta(day.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d"),
                invoice_date=df["invoice_date"].dt.strftime("%Y-%m-%d %H:%M:%S"))
            df.to_sql(name, con, index=False)
        weeks = pd.date_range(first, end - pd.Timedelta(days=7), freq="7D").strftime("%Y-%m-%d")
        pd.DataFrame({"week": weeks}).to_sql("weeks", con, index=False)
        log.to_sql("cleaning_log", con, index=False)
        con.execute("CREATE INDEX i_sales ON sales(stock_code, week)")
        con.execute("CREATE INDEX i_returns ON returns(stock_code)")
        con.executescript((Path(__file__).parent.parent / "sql/views.sql").read_text())
    con.close()
    return log
