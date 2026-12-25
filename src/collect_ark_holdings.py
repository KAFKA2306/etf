#!/usr/bin/env python3
"""Fetch official ARK ETF holdings CSVs and store append-only normalized snapshots."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

with Path(__file__).with_name("pyproject.toml").open("rb") as handle:
    ARK_CONFIG = tomllib.load(handle)["tool"]["etf"]["ark"]
ASSET_BASE = ARK_CONFIG["asset_base"]
OFFICIAL_FILES = ARK_CONFIG["files"]
FUNDS = tuple(OFFICIAL_FILES)


def fetch(url: str) -> bytes:
    request = Request(
        url,
        headers={"User-Agent": "ark-etf-holdings/1.0 github.com/KAFKA2306/etf"},
    )
    with urlopen(request, timeout=60) as response:
        return response.read()


def fund_value(row: dict[str, str]) -> str:
    return (
        row.get("fund")
        or row.get("Fund")
        or row.get("fund_name")
        or row.get("Fund Name")
        or ""
    ).strip().upper()


def parse_csv(raw: bytes) -> tuple[str | None, list[dict[str, str]]]:
    text = raw.decode("utf-8-sig", errors="strict")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    as_of = None
    for raw_row in reader:
        row = {
            str(k or "").strip(): str(v or "").strip()
            for k, v in raw_row.items()
            if k is not None
        }
        fund = fund_value(row)
        company = (
            row.get("company")
            or row.get("Company")
            or row.get("company_name")
            or row.get("Company Name")
        )
        if not fund and not company:
            continue
        date_value = row.get("date") or row.get("Date")
        if date_value:
            normalized_date = parse_date(date_value)
            if as_of is None:
                as_of = date_value
            elif parse_date(as_of) != normalized_date:
                raise ValueError(
                    f"mixed as-of dates in one holdings CSV: {as_of} != {date_value}"
                )
        rows.append(row)
    if not rows:
        raise ValueError("no holdings rows parsed")
    return as_of, rows


def identify_ticker(rows: list[dict[str, str]]) -> str | None:
    values = {fund_value(row) for row in rows}
    for ticker in FUNDS:
        if ticker in values:
            return ticker
    return None


def first_value(row: dict[str, str], *names: str) -> str:
    for name in names:
        value = str(row.get(name, "")).strip()
        if value:
            return value
    return ""


def holding_identity(row: dict[str, str]) -> str:
    return first_value(row, "cusip", "CUSIP", "ticker", "Ticker", "company", "Company", "company_name", "Company Name")


def holding_weight(row: dict[str, str]) -> float:
    value = first_value(row, "weight (%)", "Weight (%)", "weight(%)", "weight", "Weight")
    if not value:
        raise ValueError("holding has no weight")
    try:
        return float(value.replace("%", "").replace(",", ""))
    except ValueError as exc:
        raise ValueError(f"invalid holding weight: {value!r}") from exc


def audit_rows(rows: list[dict[str, str]], ticker: str) -> dict[str, float | int]:
    identities = [holding_identity(row) for row in rows]
    if any(not identity for identity in identities):
        raise ValueError(f"{ticker}: holding without security identity")
    if len(set(identities)) != len(identities):
        raise ValueError(f"{ticker}: duplicate security identity")
    weights = [holding_weight(row) for row in rows]
    weight_total = sum(weights)
    if not 99.0 <= weight_total <= 101.0:
        raise ValueError(f"{ticker}: holding weights sum to {weight_total:.4f}, expected about 100")
    return {"row_count": len(rows), "weight_total": round(weight_total, 4)}


def source_url(filename: str) -> str:
    return f"{ASSET_BASE}/{filename}"


def fetch_fund(ticker: str) -> tuple[str, bytes, list[dict[str, str]], str | None]:
    url = source_url(OFFICIAL_FILES[ticker])
    try:
        raw = fetch(url)
        as_of, rows = parse_csv(raw)
    except (HTTPError, URLError, UnicodeError, ValueError, csv.Error) as exc:
        raise RuntimeError(f"no verified official holdings CSV for {ticker}: {url}: {exc}") from exc
    identified = identify_ticker(rows)
    if identified != ticker:
        raise RuntimeError(
            f"no verified official holdings CSV for {ticker}: {url}: "
            f"CSV identified as {identified!r}, expected {ticker}"
        )
    return url, raw, rows, as_of


def collect(tickers: tuple[str, ...] = FUNDS) -> dict[str, object]:
    retrieved_at = datetime.now(timezone.utc).isoformat()
    snapshots = []
    for ticker in tickers:
        url, raw, rows, as_of = fetch_fund(ticker)
        if not as_of:
            raise RuntimeError(f"{ticker}: official CSV has no as-of date")
        audit = audit_rows(rows, ticker)
        for row in rows:
            row["fund_ticker"] = ticker
        snapshots.append(
            {
                "fund": ticker,
                "as_of": as_of,
                "retrieved_at": retrieved_at,
                "source_csv_url": url,
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "row_count": len(rows),
                "weight_total": audit["weight_total"],
                "holdings": rows,
            }
        )
    return {"schema_version": 1, "publisher": "ARK ETF Trust", "snapshots": snapshots}


def parse_date(value: str) -> str:
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unsupported as-of date: {value!r}")


def snapshot_identity(payload: dict[str, object]) -> tuple[str, str]:
    snapshots = payload["snapshots"]
    dates_by_fund = {
        str(item["fund"]): parse_date(str(item["as_of"])) for item in snapshots
    }
    dates = set(dates_by_fund.values())
    if len(dates) != 1:
        details = ", ".join(
            f"{fund}={date}" for fund, date in sorted(dates_by_fund.items())
        )
        raise RuntimeError(f"fund as-of dates disagree: {details}; no snapshot written")
    source_hashes = sorted(
        f'{item["fund"]}:{item["source_sha256"]}'
        for item in snapshots
    )
    fingerprint = hashlib.sha256("\n".join(source_hashes).encode()).hexdigest()[:16]
    return dates.pop(), fingerprint


def write_snapshot(payload: dict[str, object], output_dir: Path) -> Path:
    as_of, fingerprint = snapshot_identity(payload)
    month_path = output_dir / f"{as_of[:7]}.jsonl"
    rel_path = f"data/ark-holdings/{as_of}/{fingerprint}.json"
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    record = {
        "path": rel_path,
        "as_of": as_of,
        "fingerprint": fingerprint,
        "sha256": sha,
        "payload": payload,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    if month_path.exists():
        for line in month_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            existing = json.loads(line)
            if existing.get("as_of") == as_of and existing.get("fingerprint") == fingerprint:
                return month_path
    with month_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    return month_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("data/ark-holdings"))
    args = parser.parse_args()
    print(write_snapshot(collect(), args.output_dir))


if __name__ == "__main__":
    main()
