{{ config(enabled=var('fund_scenarios_enabled', false), materialized='table') }}

-- 現金の5年名目倍率を1とする比較。期中の資金枯渇・NISA残枠は別の入力を要する。
with funds as (
    select decision_date, fund_id, count(*) as scenario_count,
        count(net_terminal_multiple) as complete_count,
        min(net_terminal_multiple) as worst_multiple,
        max(net_terminal_multiple) as best_multiple,
        max(expected_terminal_multiple) as expected_multiple
    from {{ ref('fund_scenario_valuations') }}
    group by decision_date, fund_id
), budgets as (
    select i / 100.0 as terminal_loss_budget from range(0, 101, 5) t(i)
), bounds as (
    select f.*, b.terminal_loss_budget,
        case when complete_count = scenario_count and scenario_count > 0
            and isfinite(worst_multiple) and worst_multiple >= 0
            and isfinite(best_multiple)
            then case when worst_multiple >= 1 then 1.0
                else least(1.0, terminal_loss_budget / (1 - worst_multiple)) end
        end as maximum_fund_weight,
        case when complete_count = 2 and scenario_count = 2
            and worst_multiple < 1 and best_multiple > 1
            and isfinite(worst_multiple) and isfinite(best_multiple)
            then (1 - worst_multiple) / (best_multiple - worst_multiple)
        end as binary_upside_probability_to_beat_cash
    from funds f cross join budgets b
), allocation as (
    select *,
        case when maximum_fund_weight is not null and isfinite(expected_multiple)
            then case when expected_multiple > 1 then maximum_fund_weight else 0.0 end
        end as optimal_fund_weight
    from bounds
)
select decision_date, fund_id, terminal_loss_budget, maximum_fund_weight,
    1 - maximum_fund_weight as minimum_cash_weight,
    optimal_fund_weight, 1 - optimal_fund_weight as optimal_cash_weight,
    1 + optimal_fund_weight * (expected_multiple - 1) as expected_portfolio_multiple,
    1 + maximum_fund_weight * (worst_multiple - 1) as worst_multiple_at_maximum_weight,
    1 + maximum_fund_weight * (best_multiple - 1) as best_multiple_at_maximum_weight,
    binary_upside_probability_to_beat_cash
from allocation
