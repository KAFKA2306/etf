{{ config(materialized='table', enabled=var('portfolio_enabled', false)) }}
-- 対象は国内公募の非上場投資信託。公式の円建て分配金再投資基準価額を版付き月次表として入力する。
-- 各ファンド・各月につき1行とし、全ファンドで同じ月末評価日を使う。
-- CSVの列: fund_id,valuation_date,total_return_nav_jpy,source_url,source_sha256,retrieved_at
-- 対象ファンドIDは学習終了時点の情報から事前に固定し、portfolio_fund_idsで指定する。
-- このモデルはデータの取得・購入可否の推定を行わず、時点整合性を自動保証しない。
-- 基準価額には運用費用が反映済みのため、信託報酬や為替を二重調整しない。
-- 月次リバランス、非負・合計100%の配分。税金・売買費用は含めない。
-- 学習期間の平均リターンと変動率で候補を選び、重みを固定して期間外で評価する。
-- フロンティア候補は20%刻み（任意で10%）。連続最適化の厳密解ではない。
-- 比較基準は刻みとは独立した厳密な1/Nと各単一投信。学習後に選んだ配分と比較基準だけを期間外評価する。
-- ARK用のdbt依存を導入し、リポジトリのルートから実行する:
-- ARK_DB=/tmp/etf-portfolio.duckdb dbt run --project-dir src/dbt --profiles-dir src/dbt \
--   --select mart_mutual_fund_portfolios --vars '{"portfolio_enabled":true,"portfolio_fund_ids":["投信ID1","投信ID2"],"portfolio_nav_csv":"/absolute/panel.csv","portfolio_start":"2020-12-01","portfolio_train_end":"2024-12-01","portfolio_end":"2025-12-01"}'
-- 基準価額の定義: https://faq1.am.mufg.jp/answer/660f62c3b2e2fad884e65f5c/
-- 投信の母集団: https://www.imaj.or.jp/find/
-- 公式時系列データの取得候補（CSVの実物・利用条件は別途検証）:
-- https://www.daiwa-am.co.jp/funds/detail/3373/detail_top.html
-- https://www.daiwa-am.co.jp/funds/detail/3340/detail_top.html
-- https://www.daiwa-am.co.jp/funds/detail/3308/detail_top.html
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
    from (select unnest([
        {% for fund_id in var('portfolio_fund_ids', []) %}
        '{{ fund_id | replace("'", "''") }}'{% if not loop.last %},{% endif %}
        {% endfor %}
    ]::varchar[]) as fund_id)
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
            and n_funds = (select count(*) from funds)
            and n_funds = (select count(distinct fund_id) from funds)
            and not exists (select 1 from panel p where not exists (
                select 1 from funds f where f.fund_id = p.fund_id
            ))
            and grid_units in (5, 10)
            and date_diff('month', start_month, train_end) >= 24
            and date_diff('month', train_end, end_month) >= 12
            and n_months = date_diff('month', start_month, end_month) + 1
            and n_rows = n_keys and n_rows = n_funds * n_months
            and invalid_rows = 0
            and not exists (select 1 from raw where valuation_date is null)
            and not exists (
                select 1 from month_quality where dates <> 1 or n <> n_funds
            )
        then n_funds else error('事前指定の投信ID2～8本と一致する、欠損・日付欠落のない共通月次基準価額、出典、学習24か月以上、期間外12か月以上、配分刻み5または10が必要です')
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
    select 'grid_frontier' as portfolio_role,
        list_transform(weights, w -> w::double / grid_units) as weights
    from allocations cross join validated
    where i = n_funds and remaining = 0
    union all
    select 'equal_weight', list_transform(range(1, n_funds + 1), i -> 1.0 / n_funds)
    from validated
    union all
    select 'single_fund', list_transform(range(1, n_funds + 1), i -> (i = f.fund_index)::double)
    from validated cross join funds f
),
training as (
    select portfolio_role, weights,
        avg(monthly_return order by month) * 12 as train_annual_mean,
        stddev_samp(monthly_return order by month) * sqrt(12) as train_annual_volatility
    from (
        select c.portfolio_role, c.weights, r.month,
            sum(r.monthly_return * c.weights[r.fund_index] order by r.fund_index) as monthly_return
        from candidates c cross join validated v cross join fund_returns r
        where r.monthly_return is not null and r.month <= v.train_end
        group by c.portfolio_role, c.weights, r.month
    )
    group by portfolio_role, weights
),
ranked as (
    select *,
        max(train_annual_mean) over (
            order by train_annual_volatility, train_annual_mean desc, weights
            rows between unbounded preceding and 1 preceding
        ) as prior_best
    from training
    where portfolio_role = 'grid_frontier'
),
selected as (
    select portfolio_role, weights, train_annual_mean, train_annual_volatility
    from ranked
    where prior_best is null or train_annual_mean > prior_best
    union all
    select portfolio_role, weights, train_annual_mean, train_annual_volatility
    from training
    where portfolio_role <> 'grid_frontier'
),
holdout_monthly as (
    select s.portfolio_role, s.weights, r.month,
        sum(r.monthly_return * s.weights[r.fund_index] order by r.fund_index) as monthly_return
    from selected s cross join validated v cross join fund_returns r
    where r.month > v.train_end
    group by s.portfolio_role, s.weights, r.month
),
holdout_path as (
    select *,
        exp(sum(ln(1 + monthly_return)) over (
            partition by portfolio_role, weights order by month rows unbounded preceding
        )) as wealth
    from holdout_monthly
),
holdout_drawdown as (
    select *,
        wealth / greatest(1.0, max(wealth) over (
            partition by portfolio_role, weights order by month rows unbounded preceding
        )) - 1 as drawdown
    from holdout_path
),
holdout as (
    select portfolio_role, weights, count(*) as holdout_months,
        exp(sum(ln(1 + monthly_return) order by month) * 12 / count(*)) - 1 as holdout_cagr,
        stddev_samp(monthly_return order by month) * sqrt(12) as holdout_annual_volatility,
        min(drawdown) as holdout_max_drawdown
    from holdout_drawdown group by portfolio_role, weights
),
identities as (
    select list(fund_id order by fund_index) as fund_ids from funds
),
provenance as (
    select list(distinct source_sha256 order by source_sha256) as source_sha256s from panel
)
select
    f.portfolio_role, to_json(map(fund_ids, f.weights)) as allocation,
    v.start_month as baseline_month, v.train_end, v.end_month,
    v.grid_units, f.train_annual_mean, f.train_annual_volatility,
    h.holdout_months, h.holdout_cagr, h.holdout_annual_volatility, h.holdout_max_drawdown,
    p.source_sha256s
from selected f join holdout h using (portfolio_role, weights)
cross join validated v cross join identities cross join provenance p
order by f.portfolio_role, f.train_annual_volatility, f.train_annual_mean desc, f.weights
