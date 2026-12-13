#!/usr/bin/env python3
"""Build deterministic ARK holdings changes, overlap, and readiness views."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from collect_ark_holdings import parse_date

FUNDS = ("ARKK", "ARKQ", "ARKW", "ARKG", "ARKF", "ARKX")
OVERLAP_PROJECT = Path(__file__).resolve().parents[1] / "analytics"


def field(row: dict[str, str], *names: str) -> str:
    for name in names:
        value = row.get(name)
        if value:
            return str(value).strip()
    return ""


def security_key(row: dict[str, str]) -> str:
    return (
        field(row, "cusip", "CUSIP")
        or field(row, "ticker", "Ticker")
        or field(row, "company", "Company", "company_name", "Company Name")
    )


def weight(row: dict[str, str]) -> float | None:
    value = field(row, "weight(%)", "weight (%)", "Weight (%)", "weight", "Weight")
    if not value:
        return None
    try:
        return float(value.replace("%", "").replace(",", ""))
    except ValueError:
        return None


def audit_snapshot(snapshot: dict) -> dict[str, float | int]:
    rows = snapshot["holdings"]
    keys = [security_key(row) for row in rows]
    weights = [weight(row) for row in rows]
    present_keys = [key for key in keys if key]
    present_weights = [value for value in weights if value is not None]
    return {
        "weight_total": round(sum(present_weights), 4),
        "duplicate_identity_count": len(present_keys) - len(set(present_keys)),
        "missing_identity_count": len(keys) - len(present_keys),
        "missing_weight_count": len(weights) - len(present_weights),
    }


def load_history(root: Path) -> list[dict]:
    by_date: dict[str, dict] = {}
    for path in sorted(root.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        dates = {parse_date(str(s["as_of"])) for s in payload["snapshots"]}
        if len(dates) != 1:
            raise ValueError(f"{path}: inconsistent as-of dates")
        key = next(iter(dates))
        current = by_date.get(key)
        retrieved = max(str(s["retrieved_at"]) for s in payload["snapshots"])
        if current is None or retrieved > current["_retrieved"]:
            payload["_retrieved"] = retrieved
            by_date[key] = payload
    return [by_date[k] for k in sorted(by_date)]


def holdings_by_fund(payload: dict) -> dict[str, dict[str, dict[str, str]]]:
    result = {}
    for snapshot in payload["snapshots"]:
        result[snapshot["fund"]] = {
            security_key(row): row
            for row in snapshot["holdings"]
            if security_key(row)
        }
    return result


def build_changes(previous: dict | None, current: dict) -> dict:
    current_date = current["snapshots"][0]["as_of"]
    result = {"as_of": current_date, "previous_as_of": None, "funds": {}}
    current_funds = holdings_by_fund(current)
    previous_funds = holdings_by_fund(previous) if previous else {}
    if previous:
        result["previous_as_of"] = previous["snapshots"][0]["as_of"]
    for fund in FUNDS:
        old = previous_funds.get(fund, {})
        new = current_funds.get(fund, {})
        additions = sorted(set(new) - set(old))
        removals = sorted(set(old) - set(new))
        changed = []
        for key in sorted(set(old) & set(new)):
            old_weight, new_weight = weight(old[key]), weight(new[key])
            if old_weight != new_weight:
                changed.append(
                    {"security": key, "previous_weight": old_weight, "weight": new_weight}
                )
        result["funds"][fund] = {
            "additions": additions,
            "removals": removals,
            "weight_changes": changed,
        }
    return result


def build_overlap(current: dict) -> dict:
    per_fund = holdings_by_fund(current)
    holdings = [(fund, key) for fund, securities in per_fund.items() for key in securities]
    with TemporaryDirectory(prefix="ark-overlap-") as tmp:
        run_dir = Path(tmp)
        database = run_dir / "overlap.duckdb"
        with duckdb.connect(str(database)) as db:
            db.execute("create schema raw")
            db.execute("create table raw.funds (fund varchar not null)")
            db.executemany("insert into raw.funds values (?)", [(fund,) for fund in FUNDS])
            db.execute("create table raw.holdings (fund varchar not null, security varchar not null)")
            if holdings:
                db.executemany("insert into raw.holdings values (?, ?)", holdings)

        subprocess.run(
            [
                "dbt", "--log-path", str(run_dir / "logs"), "--no-use-colors", "run",
                "--project-dir", str(OVERLAP_PROJECT), "--profiles-dir", str(OVERLAP_PROJECT),
                "--target-path", str(run_dir / "target"),
                "--select", "ark_shared_holdings", "ark_overlap_matrix",
            ],
            check=True,
            env={**os.environ, "ARK_DB": str(database), "ARK_PARQUET_OUT": str(run_dir / "unused.parquet"), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"},
        )

        with duckdb.connect(str(database), read_only=True) as db:
            shared_rows = db.execute(
                "select security, funds, fund_count from main.ark_shared_holdings "
                "order by fund_count desc, security"
            ).fetchall()
            pair_rows = db.execute(
                "select left_fund, right_fund, shared_count from main.ark_overlap_matrix"
            ).fetchall()

    shared = [
        {"security": security, "funds": funds, "fund_count": count}
        for security, funds, count in shared_rows
    ]
    pair_counts = {(left, right): count for left, right, count in pair_rows}
    matrix = {left: {right: pair_counts[left, right] for right in FUNDS} for left in FUNDS}
    return {
        "as_of": current["snapshots"][0]["as_of"],
        "shared_holdings": shared,
        "matrix": matrix,
    }


def snapshot_provenance_complete(snapshot: dict) -> bool:
    return all(
        (
            snapshot.get("fund") in FUNDS,
            bool(snapshot.get("as_of")),
            bool(snapshot.get("retrieved_at")),
            str(snapshot.get("source_csv_url", "")).startswith("https://"),
            len(str(snapshot.get("source_sha256", ""))) == 64,
        )
    )


def snapshot_audit_clean(snapshot: dict) -> bool:
    audit = audit_snapshot(snapshot)
    return (
        audit["duplicate_identity_count"] == 0
        and audit["missing_identity_count"] == 0
        and audit["missing_weight_count"] == 0
        and 95.0 <= float(audit["weight_total"]) <= 105.0
    )


def build_readiness(history: list[dict]) -> dict:
    daily_sets_complete = 0
    provenance_complete = True
    audit_clean = True
    for payload in history:
        snapshots = payload["snapshots"]
        funds = {snapshot.get("fund") for snapshot in snapshots}
        if funds == set(FUNDS) and len(snapshots) == len(FUNDS):
            daily_sets_complete += 1
        provenance_complete = provenance_complete and all(
            snapshot_provenance_complete(snapshot) for snapshot in snapshots
        )
        audit_clean = audit_clean and all(
            snapshot_audit_clean(snapshot) for snapshot in snapshots
        )

    observed = len(history)
    current = history[-1]
    current_funds = sorted(snapshot["fund"] for snapshot in current["snapshots"])
    checks = {
        "all_daily_sets_have_six_funds": daily_sets_complete == observed,
        "all_snapshots_have_provenance": provenance_complete,
        "all_snapshot_audits_clean": audit_clean,
    }
    return {
        "schema_version": 2,
        "as_of": current["snapshots"][0]["as_of"],
        "observed_trading_days": observed,
        "complete_daily_sets": daily_sets_complete,
        "current_funds": current_funds,
        "checks": checks,
        "complete": all(checks.values()),
        "completion_rule": "Complete when every stored official ARK holdings daily set contains all six thematic ETFs with complete provenance and clean identity/weight audits. Observed trading-day count is informational only.",
    }


def build(root: Path, output_dir: Path) -> None:
    history = load_history(root)
    if not history:
        raise ValueError("no ARK holdings snapshots found")
    output_dir.mkdir(parents=True, exist_ok=True)
    current = history[-1]
    previous = history[-2] if len(history) > 1 else None
    latest = {
        "as_of": current["snapshots"][0]["as_of"],
        "snapshot_count": len(history),
        "funds": {
            item["fund"]: {
                "row_count": item["row_count"],
                "source_csv_url": item["source_csv_url"],
                "source_sha256": item["source_sha256"],
                "audit": audit_snapshot(item),
            }
            for item in current["snapshots"]
        },
    }
    outputs = {
        "latest.json": latest,
        "changes.json": build_changes(previous, current),
        "overlap.json": build_overlap(current),
        "readiness.json": build_readiness(history),
    }
    for name, payload in outputs.items():
        (output_dir / name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, default=Path("data/ark-holdings"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/ark-views"))
    args = parser.parse_args()
    build(args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()
