"""CFTCのNASDAQ-100ミニ先物（TFF Futures Only）を原本のまま取得する。"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CODE = "209742"
API = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
CATEGORIES = {
    "dealer": ("dealer_positions_long_all", "dealer_positions_short_all", "dealer_positions_spread_all"),
    "asset_manager": ("asset_mgr_positions_long", "asset_mgr_positions_short", "asset_mgr_positions_spread"),
    "leveraged_money": ("lev_money_positions_long", "lev_money_positions_short", "lev_money_positions_spread"),
    "other_reportable": ("other_rept_positions_long", "other_rept_positions_short", "other_rept_positions_spread"),
    "nonreportable": ("nonrept_positions_long_all", "nonrept_positions_short_all"),
}


def main() -> None:
    query = urlencode({
        "cftc_contract_market_code": CODE,
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": 1,
    })
    url = f"{API}?{query}"
    with urlopen(Request(url, headers={"User-Agent": "KAFKA2306/etf"}), timeout=30) as response:
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("CFTC response unexpectedly large")
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("expected one latest NASDAQ-100 mini futures report")
    row = rows[0]
    if row["cftc_contract_market_code"] != CODE:
        raise ValueError("CFTC contract identity mismatch")
    oi = int(row["open_interest_all"])
    if oi <= 0:
        raise ValueError("non-positive open interest")
    fields = [tuple(int(row[key]) for key in keys) for keys in CATEGORIES.values()]
    if any(value < 0 for group in fields for value in group):
        raise ValueError("negative position count")
    if any(sum(group[side] + (group[2] if len(group) == 3 else 0) for group in fields) != oi for side in (0, 1)):
        raise ValueError("CFTC long/short accounting does not reconcile")
    retrieved = datetime.now(UTC)
    if datetime.fromisoformat(row["report_date_as_yyyy_mm_dd"]).date() > retrieved.date():
        raise ValueError("future CFTC report date")
    payload = {
        "schema_version": "etf.cftc-tff-futures-only.v1",
        "source_url": url,
        "retrieved_at": retrieved.isoformat(),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "raw_response": raw.decode("utf-8"),
    }
    Path(sys.argv[1]).write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    main()
