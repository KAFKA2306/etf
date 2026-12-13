{{ config(materialized='table', enabled=var('portfolio_enabled', false)) }}
-- Non-listed Japanese mutual funds only. The input is an explicitly selected,
-- versioned monthly panel of official JPY distribution-reinvested NAVs.
-- One row per fund and month, at the same last valuation date for all funds.
-- CSV header: fund_id,valuation_date,total_return_nav_jpy,source_url,source_sha256,retrieved_at
-- Fund IDs must be chosen using information available at the training cutoff;
-- this model does not infer eligibility, acquire data, or claim point-in-time coverage.
-- NAV is already net of ongoing fund expenses; no second fee or FX adjustment.
-- Monthly rebalancing, long-only, fully invested; trading costs/taxes excluded.
-- Run from repo root after the ARK dbt dependencies are installed:
-- ARK_DB=/tmp/etf-portfolio.duckdb dbt run --project-dir analytics --profiles-dir analytics \
--   --select mart_mutual_fund_portfolios --vars '{"portfolio_enabled":true,"portfolio_nav_csv":"/absolute/panel.csv","portfolio_start":"2020-12-01","portfolio_train_end":"2024-12-01","portfolio_end":"2025-12-01"}'
-- Official NAV definition: https://faq1.am.mufg.jp/answer/660f62c3b2e2fad884e65f5c/
-- Fund universe reference: https://www.imaj.or.jp/find/
with recursive
parameters as (
    select
        date_trunc('month', cast('{{ var("portfolio_start", "1900-01-01") }}' as date))::date as start_month,
        date_trunc('month', cast('{{ var("portfolio_train_end", "1900-01-01") }}' as date))::date as train_end,
        date_trunc('month', cast('{{ var("portfolio_end", "1900-01-01") }}' as date))::date as end_month,
        {{ var('portfolio_grid_units', 5) | int }}::integer as grid_units
),
raw as (
    select
        fund_id,
        valuation_date::date as valuation_date,
        date_trunc('month', valuation_date::date)::date as month,
        total_return_nav_jpy::double as nav,
        source_url,
        source_sha256,
        retrieved_at::timestamptz as retrieved_at
    from read_csv(
        '{{ var("portfolio_nav_csv", "") | replace("'", "''") }}',
        header=true, columns={
            'fund_id':'VARCHAR', 'valuation_date':'VARCHAR',
            'total_return_nav_jpy':'VARCHAR', 'source_url':'VARCHAR',
            'source_sha256':'VARCHAR', 'retrieved_at':'VARCHAR'
        }
    )
),
panel as (
    select raw.*
    from raw cross join parameters
    where month between start_month and end_month
),
funds as (
    select fund_id, row_number() over (order by fund_id) as fund_index
    from (select distinct fund_id from panel)
),
quality as (
    select
        count(*) as n_rows,
        count(distinct fund_id) as n_funds,
        count(distinct (fund_id, month)) as n_keys,
        count(distinct month) as n_months,
        count(*) filter (where fund_id is null or trim(fund_id) = ''
            or nav is null or not isfinite(nav) or nav <= 0
            or source_url is null or not starts_with(source_url, 'https://')
            or source_sha256 is null or not regexp_full_match(source_sha256, '[0-9a-fA-F]{64}')
            or retrieved_at is null or retrieved_at::date < valuation_date) as invalid_rows
    from panel
),
month_quality as (
    select month, count(*) as n, count(distinct valuation_date) as dates
    from panel group by month
),
validated as (
    select parameters.*,
        case when n_funds between 2 and 8
            and grid_units in (5, 10)
            and date_diff('month', start_month, train_end) >= 24
            and date_diff('month', train_end, end_month) >= 12
            and n_months = date_diff('month', start_month, end_month) + 1
            and n_rows = n_keys and n_rows = n_funds * n_months
            and invalid_rows = 0
            and not exists (
                select 1 from month_quality where dates <> 1 or n <> n_funds
            )
        then n_funds else error('Portfolio requires 2-8 funds, a complete aligned monthly NAV panel, provenance, >=24 training returns, >=12 holdout returns and grid units 5 or 10')
        end as n_funds
    from parameters cross join quality
),
fund_returns as (
    select p.month, f.fund_index,
        p.nav / lag(p.nav) over (partition by p.fund_id order by p.month) - 1 as monthly_return
    from panel p join funds f using (fund_id)
),
allocations(i, remaining, weights) as (
    select 0::bigint, grid_units::bigint, []::integer[]
    from validated
    union all
    select a.i + 1, a.remaining - w, list_append(a.weights, w::integer)
    from allocations a cross join validated v
    cross join lateral range(0, a.remaining + 1) as r(w)
    where a.i < v.n_funds and (a.i + 1 < v.n_funds or w = a.remaining)
),
candidates as (
    select weights
    from allocations cross join validated
    where i = n_funds and remaining = 0
),
monthly as (
    select c.weights, r.month,
        sum(r.monthly_return * c.weights[r.fund_index] / v.grid_units order by r.fund_index) as monthly_return
    from candidates c cross join validated v cross join fund_returns r
    where r.monthly_return is not null
    group by c.weights, r.month
),
training as (
    select weights,
        avg(monthly_return order by month) * 12 as train_annual_mean,
        stddev_samp(monthly_return order by month) * sqrt(12) as train_annual_volatility
    from monthly cross join validated
    where month <= train_end
    group by weights
),
ranked as (
    select *,
        max(train_annual_mean) over (
            order by train_annual_volatility, train_annual_mean desc, weights
            rows between unbounded preceding and 1 preceding
        ) as prior_best
    from training
),
frontier as (
    select weights, train_annual_mean, train_annual_volatility
    from ranked
    where prior_best is null or train_annual_mean > prior_best
),
holdout_path as (
    select m.weights, m.month, m.monthly_return,
        exp(sum(ln(1 + m.monthly_return)) over (
            partition by m.weights order by m.month rows unbounded preceding
        )) as wealth
    from monthly m join frontier f using (weights) cross join validated v
    where m.month > v.train_end
),
holdout_drawdown as (
    select *,
        wealth / greatest(1.0, max(wealth) over (
            partition by weights order by month rows unbounded preceding
        )) - 1 as drawdown
    from holdout_path
),
holdout as (
    select weights, count(*) as holdout_months,
        exp(sum(ln(1 + monthly_return) order by month) * 12 / count(*)) - 1 as holdout_cagr,
        stddev_samp(monthly_return order by month) * sqrt(12) as holdout_annual_volatility,
        min(drawdown) as holdout_max_drawdown
    from holdout_drawdown group by weights
),
identities as (
    select list(fund_id order by fund_index) as fund_ids from funds
),
provenance as (
    select list(distinct source_sha256 order by source_sha256) as source_sha256s from panel
)
select
    to_json(map(fund_ids, list_transform(f.weights, w -> w::double / v.grid_units))) as allocation,
    v.start_month as baseline_month, v.train_end, v.end_month,
    v.grid_units, f.train_annual_mean, f.train_annual_volatility,
    h.holdout_months, h.holdout_cagr, h.holdout_annual_volatility, h.holdout_max_drawdown,
    p.source_sha256s
from frontier f join holdout h using (weights)
cross join validated v cross join identities cross join provenance p
order by f.train_annual_volatility, f.train_annual_mean desc, f.weights
