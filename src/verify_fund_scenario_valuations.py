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
        for index in range(16):
            day = start + timedelta(days=index)
            for scenario, prob, years, residual in (("growth", .75, 10, 50), ("erosion", .25, 0, 10)):
                probability = None if index == 3 else .5 if index == 4 and scenario == "erosion" else 1.0 if index == 6 and scenario == "growth" else -0.2 if index == 15 and scenario == "growth" else prob
                scenario_available = day + timedelta(days=1) if index == 6 and scenario == "erosion" else day
                db.execute("insert into raw.scenario_probabilities values (?, ?, ?, ?, ?, ?)",
                           [day, scenario, probability, scenario_available, url, digest])
                for security, annual in (("A", 20), ("B", 10)):
                    for year in range(1, 6):
                        available = day + timedelta(days=1) if index == 1 and (scenario, security, year) == ("growth", "A", 1) else day
                        end = year == 5
                        record = [day, scenario, security, year, available, 100,
                                  -annual if index == 9 and year <= 2 else annual,
                                  0 if index == 8 and scenario == "erosion" else 5,
                                  annual if end else None, years if end else None,
                                  (0 if index == 8 and scenario == "erosion" else residual) if end else None,
                                  .1, url, digest, "fixture"]
                        if index == 10 and scenario == "growth" and security == "A" and year > 2:
                            continue
                        if index == 11 and scenario == "growth" and security == "A" and year == 5:
                            record[10] = None
                        if index == 12 and scenario == "growth" and security == "A" and year == 4:
                            record[7] = None
                        if index == 13 and scenario == "growth" and security == "A" and year == 4:
                            record[6] = None
                        if index == 14 and scenario == "erosion" and security == "A":
                            record[5] = 101
                        db.execute("insert into raw.security_scenario_cashflows values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", record)
                        if index == 5 and (scenario, security, year) == ("growth", "A", 1):
                            db.execute("insert into raw.security_scenario_cashflows values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", record)
            db.executemany("insert into raw.fund_scenario_holdings values (?, ?, ?, ?, ?, ?, ?, ?)",
                           [[day, "F", "A", .6, .01, day, url, digest],
                            [day, "F", "B", .3 if index == 2 else .4, .01, day, url, digest]])
            if index == 7:
                db.execute("insert into raw.fund_scenario_holdings values (?, ?, ?, ?, ?, ?, ?, ?)",
                           [day, "F", "C", .1, .01, day + timedelta(days=1), url, digest])
    subprocess.run(["dbt", "--no-use-colors", "--log-path", str(Path(temp) / "logs"), "build",
                    "--project-dir", str(PROJECT), "--profiles-dir", str(PROJECT),
                    "--target-path", str(Path(temp) / "target"), "--select", "+fund_cash_frontier",
                    "--vars", '{fund_scenarios_enabled: true}'], check=True,
                   env={**os.environ, "ARK_DB": database, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"})
    with duckdb.connect(database, read_only=True) as db:
        rows = {(d, s): (coverage, value, recovery, expected, worst, loss_probability, loss, recovery_gain, total_loss, largest, effective, early_recovery, distribution_only, early_coverage, fcfe_coverage, distribution_coverage, scenario_count, probability_count, probability)
                for d, s, coverage, value, recovery, expected, worst, loss_probability, loss, recovery_gain, total_loss, largest, effective, early_recovery, distribution_only, early_coverage, fcfe_coverage, distribution_coverage, scenario_count, probability_count, probability in db.execute("""
            select decision_date, scenario_id, covered_weight, net_terminal_multiple,
                discounted_cash_recovery, expected_terminal_multiple, worst_terminal_multiple,
                terminal_loss_probability, worst_terminal_loss, worst_terminal_recovery_gain,
                terminal_total_loss_possible, largest_holding_weight, effective_holding_count,
                discounted_cash_recovery_year_2, net_distribution_only_multiple,
                fcfe_2y_covered_weight, fcfe_5y_covered_weight, distribution_covered_weight,
                scenario_count, valid_probability_count, probability
            from main.fund_scenario_valuations
        """).fetchall()}
        frontier = {(d, round(b, 2)): (maximum, optimal, expected, worst, threshold)
                    for d, b, maximum, optimal, expected, worst, threshold in db.execute("""
            select decision_date, terminal_loss_budget, maximum_fund_weight, optimal_fund_weight,
                expected_portfolio_multiple, worst_multiple_at_maximum_weight,
                binary_upside_probability_to_beat_cash
            from main.fund_cash_frontier
        """).fetchall()}
    growth = (25 + 16 * (1 - 1.1 ** -10) / .1 + 50 / 1.1 ** 10) / 100 * .99 ** 5
    erosion = .35 * .99 ** 5
    expected = .75 * growth + .25 * erosion
    recovery = sum(16 / 1.1 ** i for i in range(1, 6)) / 100
    assert len(rows) == 32
    assert all(isclose(a, b) for a, b in zip(rows[start, "growth"][:8],
        (1, growth, recovery, expected, erosion, .25, 1 - erosion, 1 / erosion - 1)))
    assert rows[start, "growth"][8] is False
    assert isclose(rows[start, "growth"][9], .6)
    assert isclose(rows[start, "growth"][10], 1 / (.6 ** 2 + .4 ** 2))
    assert isclose(rows[start, "erosion"][1], erosion)
    for index in (1, 2, 5, 6, 7):
        row = rows[start + timedelta(days=index), "growth"]
        assert row[3] is None and row[4] is None and row[5] is None
        if index != 6:
            assert row[1] is None
    assert isclose(rows[start + timedelta(days=1), "growth"][0], .4)
    for index in (3, 4):
        row = rows[start + timedelta(days=index), "growth"]
        assert isclose(row[1], growth) and row[3] is None and isclose(row[4], erosion)
        assert row[5] is None and isclose(row[6], 1 - erosion)
    assert rows[start + timedelta(days=6), "erosion"][1] is None
    assert rows[start + timedelta(days=7), "growth"][0] is None
    assert rows[start + timedelta(days=8), "growth"][8] is True
    assert rows[start + timedelta(days=8), "growth"][7] is None
    early_recovery = sum(16 / 1.1 ** i for i in (1, 2)) / 100
    assert isclose(rows[start, "growth"][11], early_recovery)
    assert isclose(rows[start, "growth"][12], .25 * .99 ** 5)
    assert isclose(rows[start, "erosion"][12], .25 * .99 ** 5)
    assert isclose(rows[start + timedelta(days=9), "growth"][11], -early_recovery)
    assert rows[start + timedelta(days=8), "erosion"][12] == 0
    for index in (1, 2, 5, 7):
        assert rows[start + timedelta(days=index), "growth"][11:13] == (None, None)
    for index in (3, 4):
        assert isclose(rows[start + timedelta(days=index), "growth"][11], early_recovery)
    assert rows[start + timedelta(days=6), "erosion"][12] is None
    for index in (10, 11, 12, 13):
        assert isclose(rows[start + timedelta(days=index), "growth"][11], early_recovery)
    for index in (10, 11, 12):
        assert rows[start + timedelta(days=index), "growth"][1] is None
    row = rows[start + timedelta(days=10), "growth"]
    assert row[2] is None and row[12] is None
    row = rows[start + timedelta(days=11), "growth"]
    assert isclose(row[2], recovery) and isclose(row[12], .25 * .99 ** 5)
    row = rows[start + timedelta(days=12), "growth"]
    assert isclose(row[2], recovery) and row[12] is None
    row = rows[start + timedelta(days=13), "growth"]
    assert row[2] is None and isclose(row[1], growth) and isclose(row[12], .25 * .99 ** 5)
    for index, expected_coverages in (
        (0, (1, 1, 1)), (10, (1, .4, .4)), (11, (1, 1, 1)),
        (12, (1, 1, .4)), (13, (1, .4, 1)),
    ):
        assert all(isclose(a, b) for a, b in zip(
            rows[start + timedelta(days=index), "growth"][13:16], expected_coverages))
    for index in (2, 7):
        assert rows[start + timedelta(days=index), "growth"][13:16] == (None, None, None)
    assert rows[start, "growth"][16:18] == (2, 2)
    assert rows[start + timedelta(days=3), "growth"][16:18] == (2, 0)
    assert rows[start + timedelta(days=3), "growth"][18] is None
    assert rows[start + timedelta(days=4), "growth"][16:18] == (2, 2)
    assert rows[start + timedelta(days=6), "growth"][16:18] == (2, 1)
    invalid_probability = rows[start + timedelta(days=15), "growth"]
    assert invalid_probability[16:19] == (2, 1, None)
    assert invalid_probability[3] is None and isclose(invalid_probability[1], growth)
    for scenario in ("growth", "erosion"):
        row = rows[start + timedelta(days=14), scenario]
        assert row[1] is None and row[11] is None
    assert len(frontier) == 336
    maximum = .2 / (1 - erosion)
    row = frontier[start, .2]
    assert all(isclose(a, b) for a, b in zip(row,
        (maximum, maximum, 1 + maximum * (expected - 1), .8, (1 - erosion) / (growth - erosion))))
    assert frontier[start, 0][0] == 0
    assert frontier[start, 1][0] == 1
    assert frontier[start + timedelta(days=3), .2][1] is None
    assert frontier[start + timedelta(days=3), .2][4] is not None
    assert frontier[start + timedelta(days=1), .2] == (None, None, None, None, None)
    assert isclose(frontier[start + timedelta(days=8), .2][0], .2)
    print("VERIFIED: finite advantage, cash recovery, as-of rejection, independent horizons and missing metrics, and constrained fund/cash allocation")
