#!/usr/bin/env python3
"""公式設定来CSVを原本のまま保存し、取得記録を生成する。"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

BASE = "https://www.am.mufg.jp/fund_file/setteirai"
MAX_BYTES = 8_000_000


def fetch(code: str) -> tuple[bytes, dict]:
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError(f"不正なファンドコード: {code}")
    url = f"{BASE}/{code}.csv"
    with urlopen(Request(url, headers={"User-Agent": "ETF-research/1.0"}), timeout=30) as response:
        final = urlparse(response.geturl())
        if final.scheme != "https" or final.hostname not in {"www.am.mufg.jp", "am.mufg.jp", "emaxis.am.mufg.jp"}:
            raise ValueError("公式サイト以外への転送")
        body = response.read(MAX_BYTES + 1)
    if not body or len(body) > MAX_BYTES:
        raise ValueError("CSVの容量が不正")
    try:
        content = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = body.decode("cp932")
    if content.lstrip().startswith("<"):
        raise ValueError("CSVではなくHTMLを取得")
    rows = list(csv.reader(io.StringIO(content)))
    # 実ファイルの見出しを記録し、再投資基準価額と日付を識別できない原本は拒否する。
    header = next((row for row in rows[:10]
                   if any("基準価額" in field and "再投資" in field for field in row)
                   and any("年月日" in field or "日付" in field or "基準日" in field for field in row)), None)
    if header is None:
        raise ValueError(f"{code}: 再投資基準価額または日付列がない: {rows[:2]!r}")
    record = {"fund_code": code, "source_url": url, "retrieved_at": datetime.now(timezone.utc).isoformat(),
              "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body),
              "csv_header": header, "csv_rows": len(rows)}
    return body, record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("fund_codes", nargs="+")
    args = parser.parse_args()
    if len(set(args.fund_codes)) != len(args.fund_codes):
        parser.error("ファンドコードが重複")
    fetched = [fetch(code) for code in args.fund_codes]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for body, record in fetched:
        filename = f"{record['fund_code']}-{record['sha256']}.csv"
        target = args.output_dir / filename
        if not target.exists():
            target.write_bytes(body)
        if hashlib.sha256(target.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("原本のSHA-256不一致")
        record["path"] = filename
        records.append(record)
    # 公表日・当時の購入可能性は取得日時で補完しない。ここでは原本の取得だけを証明する。
    manifest = {"schema_version": "mutual-fund-nav-raw.v1", "sources": records}
    data = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    (args.output_dir / "manifest.json").write_text(data, encoding="utf-8")
    print(data)


if __name__ == "__main__":
    main()
