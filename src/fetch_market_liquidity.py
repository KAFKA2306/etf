"""econalertの版付き流動性観測を検証して一時領域へ取得する。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "KAFKA2306/econalert"
RAW = f"https://raw.githubusercontent.com/{REPO}"
REQUIRED = {"WALCL", "WTREGEN", "RRPONTSYD", "BAMLH0A0HYM2", "BAMLC0A0CM"}


def fetch(url: str, token: str | None = None) -> bytes:
    headers = {"User-Agent": "KAFKA2306/etf"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return response.read()


def main() -> None:
    commit = json.loads(fetch(
        f"https://api.github.com/repos/{REPO}/commits/main", os.getenv("GH_TOKEN")
    ))["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("invalid upstream commit")
    base = f"{RAW}/{commit}"
    manifest = json.loads(fetch(f"{base}/api/v1/liquidity/latest.json"))
    path = manifest["snapshot_path"]
    if not re.fullmatch(r"data/official/fred-liquidity/[0-9a-f]{16}\.json", path):
        raise ValueError("invalid upstream snapshot path")
    raw = fetch(f"{base}/{path}")
    if hashlib.sha256(raw).hexdigest() != manifest["snapshot_sha256"]:
        raise ValueError("econalert snapshot SHA-256 mismatch")
    snapshot = json.loads(raw)
    if snapshot != {k: v for k, v in manifest.items() if k not in {"snapshot_path", "snapshot_sha256"}}:
        raise ValueError("econalert manifest and snapshot disagree")
    if snapshot["schema_version"] != 1 or not REQUIRED <= snapshot["series"].keys():
        raise ValueError("unsupported or incomplete econalert liquidity snapshot")
    Path(sys.argv[1]).write_text(json.dumps({**manifest, "source_commit": commit}), encoding="utf-8")


if __name__ == "__main__":
    main()
