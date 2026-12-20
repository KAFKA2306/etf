{{ config(enabled=var('fund_scenarios_enabled', false), materialized='table') }}

-- 5年間の静的保有バスケット。予測は上流の正本から渡し、実績と混ぜない。
with cashflows as (
    select * from {{ source('fund_scenarios', 'security_scenario_cashflows') }}
), security_periods as (
    select decision_date, scenario_id, security_id, horizon,
        max(opening_price_jpy) as opening_price,
        case when count(*) = sum(case when isfinite(fcfe_per_share_jpy) then 1 else 0 end)
            then sum(fcfe_per_share_jpy / power(1 + discount_rate, year_no)) / max(opening_price_jpy) end as cash_recovery,
        case when count(*) = sum(case when isfinite(distribution_future_value_jpy)
            and distribution_future_value_jpy >= 0 then 1 else 0 end)
            then sum(distribution_future_value_jpy) / max(opening_price_jpy) end as distribution_multiple,
        max(case when year_no = 5 and isfinite(post_horizon_annual_fcfe_jpy)
            and remaining_advantage_years >= 0 and isfinite(residual_equity_value_jpy)
            and residual_equity_value_jpy >= 0 then
            (post_horizon_annual_fcfe_jpy * (1 - power(1 + discount_rate, -remaining_advantage_years)) / discount_rate
                + residual_equity_value_jpy / power(1 + discount_rate, remaining_advantage_years)) / opening_price_jpy
        end) as terminal_multiple
    from cashflows cross join (select 2 as horizon union all select 5) horizons
    where horizon = 5 or year_no <= horizon
    group by decision_date, scenario_id, security_id, horizon
    having count(*) = horizon and count(distinct year_no) = horizon
        and min(year_no) = 1 and max(year_no) = horizon
        and min(opening_price_jpy) = max(opening_price_jpy) and min(opening_price_jpy) > 0
        and min(discount_rate) = max(discount_rate) and min(discount_rate) > 0
        and count(*) = sum(case when available_at <= decision_date
            and isfinite(opening_price_jpy) and isfinite(discount_rate)
            and source_url like 'https://%' and length(source_sha256) = 64
            and forecast_version is not null then 1 else 0 end)
        and count(distinct forecast_version) = 1
), prices as (
    select decision_date, security_id from security_periods
    group by decision_date, security_id
    having min(opening_price) = max(opening_price)
), returns as (
    select decision_date, scenario_id, security_id,
        max(case when horizon = 5 and isfinite(cash_recovery) then cash_recovery end) as cash_recovery,
        max(case when horizon = 2 and isfinite(cash_recovery) then cash_recovery end) as cash_recovery_year_2,
        max(case when horizon = 5 and isfinite(distribution_multiple) then distribution_multiple end) as distribution_multiple,
        max(case when horizon = 5 and isfinite(terminal_multiple) and isfinite(distribution_multiple)
            then distribution_multiple + greatest(terminal_multiple, 0) end) as gross_multiple
    from security_periods join prices using (decision_date, security_id)
    group by decision_date, scenario_id, security_id
), holdings as (
    select * from {{ source('fund_scenarios', 'fund_scenario_holdings') }}
), funds as (
    select decision_date, fund_id, max(annual_expense_rate) as fee,
        max(weight) as largest_holding_weight,
        1.0 / nullif(sum(weight * weight), 0) as effective_holding_count,
        count(*) = count(distinct security_id)
        and abs(sum(weight) - 1) < 0.000001
        and min(annual_expense_rate) = max(annual_expense_rate)
        and count(*) = sum(case when available_at <= decision_date
            and isfinite(weight) and weight > 0 and weight <= 1
            and isfinite(annual_expense_rate) and annual_expense_rate >= 0 and annual_expense_rate < 1
            and source_url like 'https://%' and length(source_sha256) = 64
            then 1 else 0 end) as holdings_valid
    from holdings group by decision_date, fund_id
), definitions as (
    select decision_date, scenario_id,
        max(case when available_at <= decision_date then probability end) as probability,
        count(*) = 1 and count(*) = sum(case when available_at <= decision_date
            and source_url like 'https://%' and length(source_sha256) = 64 then 1 else 0 end) as scenario_valid
    from {{ source('fund_scenarios', 'scenario_probabilities') }}
    group by decision_date, scenario_id
), scenarios as (
    select *, count(*) over (partition by decision_date) as scenario_count,
        sum(case when scenario_valid and isfinite(probability) and probability between 0 and 1
            then 1 else 0 end) over (partition by decision_date) as valid_probability_count,
        sum(probability) over (partition by decision_date) as probability_total
    from definitions
), baskets as (
    select f.decision_date, f.fund_id, s.scenario_id,
        case when s.scenario_valid and isfinite(s.probability) and s.probability between 0 and 1
            then s.probability else cast(null as double) end as probability,
        s.scenario_count, s.valid_probability_count, s.probability_total,
        case when f.holdings_valid and s.scenario_valid
            then sum(case when isfinite(r.gross_multiple) then h.weight else 0 end) end as covered_weight,
        case when f.holdings_valid and s.scenario_valid
            then sum(case when isfinite(r.cash_recovery_year_2) then h.weight else 0 end) end as fcfe_2y_covered_weight,
        case when f.holdings_valid and s.scenario_valid
            then sum(case when isfinite(r.cash_recovery) then h.weight else 0 end) end as fcfe_5y_covered_weight,
        case when f.holdings_valid and s.scenario_valid
            then sum(case when isfinite(r.distribution_multiple) then h.weight else 0 end) end as distribution_covered_weight,
        case when f.holdings_valid then f.largest_holding_weight end as largest_holding_weight,
        case when f.holdings_valid then f.effective_holding_count end as effective_holding_count,
        case when f.holdings_valid and s.scenario_valid and count(*) = sum(case when isfinite(r.gross_multiple) then 1 else 0 end)
            then sum(h.weight * r.gross_multiple) * power(1 - f.fee, 5) end as net_terminal_multiple,
        case when f.holdings_valid and s.scenario_valid and count(*) = count(r.cash_recovery)
            then sum(h.weight * r.cash_recovery) end as discounted_cash_recovery,
        case when f.holdings_valid and s.scenario_valid and count(*) = count(r.cash_recovery_year_2)
            then sum(h.weight * r.cash_recovery_year_2) end as discounted_cash_recovery_year_2,
        case when f.holdings_valid and s.scenario_valid and count(*) = count(r.distribution_multiple)
            then sum(h.weight * r.distribution_multiple) * power(1 - f.fee, 5) end as net_distribution_only_multiple
    from funds f join holdings h using (decision_date, fund_id)
    join scenarios s on s.decision_date = f.decision_date
    left join returns r on r.decision_date = h.decision_date and r.security_id = h.security_id
        and r.scenario_id = s.scenario_id
    group by f.decision_date, f.fund_id, s.scenario_id, s.probability, s.scenario_count,
        s.valid_probability_count, s.probability_total, f.holdings_valid, s.scenario_valid, f.fee,
        f.largest_holding_weight, f.effective_holding_count
), comparison as (
    select *, count(net_terminal_multiple) over (partition by decision_date, fund_id) as complete_scenarios,
        sum(probability * net_terminal_multiple) over (partition by decision_date, fund_id) as weighted_multiple,
        sum(case when net_terminal_multiple < 1 then probability else 0 end) over (partition by decision_date, fund_id) as loss_probability,
        min(net_terminal_multiple) over (partition by decision_date, fund_id) as worst_multiple
    from baskets
)
select decision_date, fund_id, scenario_id, probability, covered_weight,
    net_terminal_multiple, discounted_cash_recovery,
    case when complete_scenarios = scenario_count and valid_probability_count = scenario_count
        and abs(probability_total - 1) < 0.000001 then weighted_multiple end as expected_terminal_multiple,
    case when complete_scenarios = scenario_count then worst_multiple end as worst_terminal_multiple,
    case when complete_scenarios = scenario_count and valid_probability_count = scenario_count
        and abs(probability_total - 1) < 0.000001 then loss_probability end as terminal_loss_probability,
    case when complete_scenarios = scenario_count then
        case when worst_multiple < 1 then 1 - worst_multiple else 0 end end as worst_terminal_loss,
    case when complete_scenarios = scenario_count and worst_multiple > 0 then
        case when worst_multiple < 1 then 1.0 / worst_multiple - 1 else 0 end end as worst_terminal_recovery_gain,
    case when complete_scenarios = scenario_count then worst_multiple = 0 end as terminal_total_loss_possible,
    largest_holding_weight, effective_holding_count,
    discounted_cash_recovery_year_2, net_distribution_only_multiple,
    fcfe_2y_covered_weight, fcfe_5y_covered_weight, distribution_covered_weight,
    scenario_count, valid_probability_count
from comparison
