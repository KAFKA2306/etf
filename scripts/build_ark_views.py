#!/usr/bin/env python3
"""Build deterministic ARK holdings changes, overlap, and readiness views."""
from __future__ import annotations

import json
from pathlib import Path
from collect_ark_holdings import FUNDS, parse_date

from build_ark_parquet import build as build_models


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


def load_history(root: Path) -> tuple[list[dict], Path]:
    by_date: dict[str, tuple[str, Path, dict]] = {}
    for path in sorted(root.glob("*/*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        dates = {parse_date(str(s["as_of"])) for s in payload["snapshots"]}
        if len(dates) != 1:
            raise ValueError(f"{path}: inconsistent as-of dates")
        key = next(iter(dates))
        retrieved = max(str(s["retrieved_at"]) for s in payload["snapshots"])
        if key not in by_date or retrieved > by_date[key][0]:
            by_date[key] = (retrieved, path, payload)
    if not by_date:
        raise ValueError("no ARK holdings snapshots found")
    ordered = [by_date[k] for k in sorted(by_date)]
    return [item[2] for item in ordered], ordered[-1][1]


def holdings_by_fund(payload: dict) -> dict[str, dict[str, dict[str, str]]]:
    result = {}
    for snapshot in payload["snapshots"]:
        result[snapshot["fund"]] = {
            security_key(row): row
            for row in snapshot["holdings"]
            if security_key(row)
        }
    return result


def previous_rows(payload: dict | None) -> list[tuple]:
    return [
        (fund, key, weight(row))
        for fund, securities in holdings_by_fund(payload).items()
        for key, row in securities.items()
    ] if payload else []


def changes_view(previous: dict | None, current: dict, rows: list[tuple]) -> dict:
    by_fund = {fund: {"additions": additions, "removals": removals, "weight_changes": changes}
               for fund, additions, removals, changes in rows}
    return {
        "as_of": current["snapshots"][0]["as_of"],
        "previous_as_of": previous["snapshots"][0]["as_of"] if previous else None,
        "funds": {fund: by_fund[fund] for fund in FUNDS},
    }


def overlap_view(current: dict, shared_rows: list[tuple], pair_rows: list[tuple]) -> dict:
    pair_counts = {(left, right): count for left, right, count in pair_rows}
    return {
        "as_of": current["snapshots"][0]["as_of"],
        "shared_holdings": [
            {"security": security, "funds": funds, "fund_count": count}
            for security, funds, count in shared_rows
        ],
        "matrix": {left: {right: pair_counts[left, right] for right in FUNDS} for left in FUNDS},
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


def build(root: Path, output_dir: Path, *, force: bool = False) -> None:
    history, source_path = load_history(root)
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
    shared, pairs, changes = build_models(source_path, current, previous_rows(previous), output_dir, force=force)
    outputs = {
        "latest.json": latest,
        "changes.json": changes_view(previous, current, changes),
        "overlap.json": overlap_view(current, shared, pairs),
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
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    build(args.input_dir, args.output_dir, force=args.force)


if __name__ == "__main__":
    main()
