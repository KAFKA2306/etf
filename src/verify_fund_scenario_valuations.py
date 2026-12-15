"""既知解と入力欠損を、単一のdbt buildで検証する。合成データは公開しない。"""
from datetime import date, timedelta
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess

import duckdb

PROJECT = Path(__file__).resolve().parent / "dbt"

with TemporaryDirectory() as temp:
    database = str(Path(temp) / "verify.duckdb")
    with duckdb.connect(database) as db:
        db.execute("create schema raw")
        db.execute("""create table raw.security_scenario_cashflows (
            decision_date date, scenario_id varchar, security_id varchar, year_no integer,
            available_at date, opening_price_jpy double, fcfe_per_share_jpy double,
            distribution_future_value_jpy double, post_horizon_annual_fcfe_jpy double,
            remaining_advantage_years integer, residual_equity_value_jpy double,
            discount_rate double, source_url varchar, source_sha256 varchar, forecast_version varchar
        )""")
        db.execute("""create table raw.fund_scenario_holdings (
            decision_date date, fund_id varchar, security_id varchar, weight double,
            annual_expense_rate double, available_at date, source_url varchar, source_sha256 varchar
        )""")
        db.execute("""create table raw.scenario_probabilities (
            decision_date date, scenario_id varchar, probability double, available_at date,
            source_url varchar, source_sha256 varchar
        )""")
        start = date(2026, 1, 1)
        url, digest = "https://example.invalid/fixture", "0" * 64
        for index in range(6):
            day = start + timedelta(days=index)
            for scenario, prob, years, residual in (("growth", .75, 10, 50), ("erosion", .25, 0, 10)):
                probability = None if index == 3 else .5 if index == 4 and scenario == "erosion" else prob
                db.execute("insert into raw.scenario_probabilities values (?, ?, ?, ?, ?, ?)",
                           [day, scenario, probability, day, url, digest])
                for security, annual in (("A", 20), ("B", 10)):
                    for year in range(1, 6):
                        available = day + timedelta(days=1) if index == 1 and (scenario, security, year) == ("growth", "A", 1) else day
                        end = year == 5
                        record = [day, scenario, security, year, available, 100, annual, 5,
                                  annual if end else None, years if end else None,
                                  residual if end else None, .1, url, digest, "fixture"]
                        db.execute("insert into raw.security_scenario_cashflows values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", record)
                        if index == 5 and (scenario, security, year) == ("growth", "A", 1):
                            db.execute("insert into raw.security_scenario_cashflows values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", record)
            db.executemany("insert into raw.fund_scenario_holdings values (?, ?, ?, ?, ?, ?, ?, ?)",
                           [[day, "F", "A", .6, .01, day, url, digest],
                            [day, "F", "B", .3 if index == 2 else .4, .01, day, url, digest]])
    subprocess.run(["dbt", "--no-use-colors", "--log-path", str(Path(temp) / "logs"), "build",
                    "--project-dir", str(PROJECT), "--profiles-dir", str(PROJECT),
                    "--target-path", str(Path(temp) / "target"), "--select", "fund_scenario_valuations",
                    "--vars", '{fund_scenarios_enabled: true}'], check=True,
                   env={**os.environ, "ARK_DB": database, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"})
    with duckdb.connect(database, read_only=True) as db:
        rows = {(d, s): (coverage, value, recovery, expected, worst) for d, s, coverage, value, recovery, expected, worst in db.execute("""
            select decision_date, scenario_id, covered_weight, net_terminal_multiple,
                discounted_cash_recovery, expected_terminal_multiple, worst_terminal_multiple
            from main.fund_scenario_valuations
        """).fetchall()}
    growth = (25 + 16 * (1 - 1.1 ** -10) / .1 + 50 / 1.1 ** 10) / 100 * .99 ** 5
    erosion = .35 * .99 ** 5
    expected = .75 * growth + .25 * erosion
    recovery = sum(16 / 1.1 ** i for i in range(1, 6)) / 100
    assert len(rows) == 12
    assert all(isclose(a, b) for a, b in zip(rows[start, "growth"], (1, growth, recovery, expected, erosion)))
    assert isclose(rows[start, "erosion"][1], erosion)
    for index in (1, 2, 5):
        row = rows[start + timedelta(days=index), "growth"]
        assert row[1] is None and row[3] is None and row[4] is None
    assert isclose(rows[start + timedelta(days=1), "growth"][0], .4)
    for index in (3, 4):
        row = rows[start + timedelta(days=index), "growth"]
        assert isclose(row[1], growth) and row[3] is None and isclose(row[4], erosion)
    print("VERIFIED: finite advantage, cash recovery, fee, probability, as-of, coverage and duplicate rejection")
