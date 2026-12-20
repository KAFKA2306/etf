"""価格取得の再試行と原本を守る失敗条件を検証する。"""

import datetime as dt
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from fetch import FetchError, Ticker, YFinanceProvider, main


class Series:
    ndim = 1

    def __init__(self, values):
        self.loc = values

    def items(self):
        return self.loc.items()


class Frame:
    empty = False

    def __init__(self, closes):
        self.fields = {
            "Close": Series(closes),
            "Adj Close": Series({day: close for day, close in closes.items()}),
            "Volume": Series({day: 10 for day in closes}),
        }

    def __getitem__(self, name):
        return self.fields[name]


class FetchRetryTests(unittest.TestCase):
    start = dt.date(2026, 12, 17)
    end = dt.date(2026, 12, 18)
    symbol = "FEPI"

    def run_provider(self, frames):
        download = Mock(side_effect=frames)
        with patch.dict(sys.modules, {"yfinance": SimpleNamespace(download=download)}), \
                patch("fetch.time.sleep") as sleep, redirect_stderr(io.StringIO()) as diagnostics:
            records = YFinanceProvider().daily_prices(self.symbol, self.start, self.end)
        return records, download, sleep, diagnostics.getvalue()

    def test_valid_prices_are_returned_without_retry(self):
        records, download, sleep, _ = self.run_provider([Frame({"2026-12-18": 25.0})])
        self.assertEqual(records[0]["raw_close"], 25.0)
        download.assert_called_once()
        sleep.assert_not_called()

    def test_nonfinite_price_recovers_only_from_a_complete_new_response(self):
        records, download, sleep, diagnostics = self.run_provider([
            Frame({"2026-12-17": 1.0, "2026-12-18": float("nan")}),
            Frame({"2026-12-17": 2.0, "2026-12-18": 3.0}),
        ])
        self.assertEqual([row["raw_close"] for row in records], [2.0, 3.0])
        self.assertEqual(download.call_count, 2)
        sleep.assert_called_once_with(1)
        self.assertIn("FEPI", diagnostics)
        self.assertIn("2026-12-18", diagnostics)

    def test_second_retry_can_recover_nan_and_infinity(self):
        records, download, sleep, _ = self.run_provider([
            Frame({"2026-12-18": float("nan")}),
            Frame({"2026-12-18": float("inf")}),
            Frame({"2026-12-18": 25.0}),
        ])
        self.assertEqual(records[0]["raw_close"], 25.0)
        self.assertEqual(download.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_persistent_nonfinite_price_preserves_existing_snapshot(self):
        download = Mock(return_value=Frame({"2026-12-18": float("nan")}))
        ticker = Ticker("FEPI", "NASDAQ", "USD", "Fund", "active", "https://example.org", "2026-12-18")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "current.json"
            output.write_text("existing snapshot", encoding="utf-8")
            with patch.dict(sys.modules, {"yfinance": SimpleNamespace(download=download)}), \
                    patch("fetch.time.sleep") as sleep, patch("fetch.load_universe", return_value=[ticker]), \
                    redirect_stderr(io.StringIO()):
                with self.assertRaisesRegex(FetchError, "partial fetch rejected.*FEPI: FetchError: invalid raw close"):
                    main(["--start", "2026-12-17", "--end", "2026-12-18", "--output", str(output)])
            self.assertEqual(output.read_text(encoding="utf-8"), "existing snapshot")
            self.assertEqual(list(Path(directory).iterdir()), [output])
        self.assertEqual(download.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_nonpositive_or_missing_raw_close_fails_without_retry(self):
        for invalid in (0.0, -1.0, None):
            with self.subTest(invalid=invalid):
                download = Mock(return_value=Frame({"2026-12-18": invalid}))
                with patch.dict(sys.modules, {"yfinance": SimpleNamespace(download=download)}), \
                        patch("fetch.time.sleep") as sleep:
                    with self.assertRaisesRegex(FetchError, "invalid raw close for FEPI"):
                        YFinanceProvider().daily_prices(self.symbol, self.start, self.end)
                download.assert_called_once()
                sleep.assert_not_called()

    def test_unrelated_provider_error_is_not_retried(self):
        download = Mock(side_effect=RuntimeError("provider unavailable"))
        with patch.dict(sys.modules, {"yfinance": SimpleNamespace(download=download)}), \
                patch("fetch.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "provider unavailable"):
                YFinanceProvider().daily_prices(self.symbol, self.start, self.end)
        download.assert_called_once()
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
