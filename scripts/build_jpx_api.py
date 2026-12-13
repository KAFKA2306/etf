from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
from tempfile import TemporaryDirectory

import duckdb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/official/jpx-etf-new-listings-2026.json"
OUT = ROOT / "api/v1"


def canonical_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict[str, object]:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    records = source["records"]
    if source["selection"]["record_count"] != len(records):
        raise ValueError("source record_count mismatch")
    codes = [row["code"] for row in records]
    if len(codes) != len(set(codes)):
        raise ValueError("duplicate ETF code")
    if records != sorted(records, key=lambda row: (row["listing_date"], row["code"])):
        raise ValueError("records must be sorted by listing_date and code")

    OUT.mkdir(parents=True, exist_ok=True)
    listings = {
        "schema_version": "1.0.0",
        "publisher": source["publisher"],
        "source_url": source["source_url"],
        "retrieved_at": source["retrieved_at"],
        "count": len(records),
        "records": records,
    }
    (OUT / "listings.json").write_bytes(canonical_bytes(listings))

    fields = [
        "listing_date", "code", "fund_name", "index_name", "management_company",
        "trading_unit", "trust_fee_percent", "indicative_nav", "active_etf",
    ]
    with (OUT / "listings.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)

    with TemporaryDirectory(prefix="etf-jpx-") as tmp:
        scratch = Path(tmp)
        db_path = scratch / "etf.duckdb"
        with duckdb.connect(str(db_path)) as db:
            db.execute("create schema raw")
            db.execute("""create table raw.listings (
                management_company varchar, listing_date varchar,
                active_etf boolean, indicative_nav boolean
            )""")
            db.executemany("insert into raw.listings values (?, ?, ?, ?)", [
                (row["management_company"], row["listing_date"], row["active_etf"], row["indicative_nav"])
                for row in records
            ])
        project = ROOT / "analytics"
        subprocess.run([
            "dbt", "--no-use-colors", "--log-path", str(scratch / "logs"),
            "run", "--project-dir", str(project), "--profiles-dir", str(project),
            "--target-path", str(scratch / "target"), "--select", "jpx_listing_facets",
        ], check=True, env={**os.environ, "ETF_DBT_DB": str(db_path), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"})
        with duckdb.connect(str(db_path), read_only=True) as db:
            facet_rows = db.execute("select facet, value, count from main.jpx_listing_facets order by facet, value").fetchall()
    facets = {"management_company": {}, "listing_month": {},
              "active_etf": {"false": 0, "true": 0}, "indicative_nav": {"false": 0, "true": 0}}
    for facet, value, count in facet_rows:
        facets[facet][value] = count
    (OUT / "facets.json").write_bytes(canonical_bytes(facets))

    distributions = {}
    for name in ("listings.json", "listings.csv", "facets.json"):
        path = OUT / name
        distributions[name] = {"bytes": path.stat().st_size, "sha256": sha256(path)}
    manifest = {
        "schema_version": "1.0.0",
        "dataset": source["dataset"],
        "publisher": source["publisher"],
        "source_url": source["source_url"],
        "retrieved_at": source["retrieved_at"],
        "record_count": len(records),
        "first_listing_date": records[0]["listing_date"],
        "last_listing_date": records[-1]["listing_date"],
        "source_sha256": sha256(SOURCE),
        "cache_control_seconds": 3600,
        "rights": source["rights"],
        "distributions": distributions,
    }
    (OUT / "manifest.json").write_bytes(canonical_bytes(manifest))
    return manifest


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
