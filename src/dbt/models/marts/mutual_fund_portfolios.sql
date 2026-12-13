{{ config(materialized='table', enabled=var('portfolio_enabled', false)) }}
-- 公式日次の円建て分配金再投資NAVから月末を選ぶ。available_at は公表日、eligible_from は購入可能日。
-- 取得日時・原本SHA・公表日・購入可能日の根拠は上流で照合する。
-- 翌月適用の月次評価。税・約定時差は対象外。候補集合による近似であり連続解ではない。
-- vars: portfolio_fund_ids, portfolio_nav_csv, portfolio_start, portfolio_train_end, portfolio_end,
-- portfolio_risk_free_annual, portfolio_risk_cap, portfolio_fixed_weights (ID昇順), portfolio_turnover_cost.
-- optional: portfolio_grid_units=5 (5/10), portfolio_shrinkage=0.1, portfolio_mean_shrinkage=0.5, portfolio_max_weight=1.0.
with recursive
parameters as (
    select
        date_trunc('month', cast('{{ var("portfolio_start", "1900-01-01") }}' as date))::date as start_month,
        date_trunc('month', cast('{{ var("portfolio_train_end", "1900-01-01") }}' as date))::date as train_end,
        date_trunc('month', cast('{{ var("portfolio_end", "1900-01-01") }}' as date))::date as end_month,
        {{ var('portfolio_grid_units', 5) | int }}::integer as grid_units,
        {{ var('portfolio_risk_free_annual', -2) | float }}::double as risk_free_annual,
        {{ var('portfolio_risk_cap', -1) | float }}::double as risk_cap,
        {{ var('portfolio_turnover_cost', -1) | float }}::double as turnover_cost,
        {{ var('portfolio_shrinkage', 0.1) | float }}::double as shrinkage,
        {{ var('portfolio_mean_shrinkage', 0.5) | float }}::double as mean_shrinkage,
        {{ var('portfolio_max_weight', 1.0) | float }}::double as max_weight,
        [{% for w in var('portfolio_fixed_weights', []) %}{{ w | float }}{% if not loop.last %},{% endif %}{% endfor %}]::double[] as fixed_weights
),
raw as (
    select fund_id, valuation_date::date as valuation_date,
        date_trunc('month', valuation_date::date)::date as month,
        total_return_nav_jpy::double as nav, source_url, source_sha256,
        retrieved_at::timestamptz as retrieved_at, available_at::date as available_at,
        eligible_from::date as eligible_from
    from read_csv('{{ var("portfolio_nav_csv", "") | replace("'", "''") }}',
        header=true, columns={
            'fund_id':'VARCHAR', 'valuation_date':'VARCHAR', 'total_return_nav_jpy':'VARCHAR',
            'source_url':'VARCHAR', 'source_sha256':'VARCHAR', 'retrieved_at':'VARCHAR',
            'available_at':'VARCHAR', 'eligible_from':'VARCHAR'
        })
),
funds as (
    select fund_id, row_number() over (order by fund_id) as fund_index
    from (select unnest([
        {% for fund_id in var('portfolio_fund_ids', []) %}
        '{{ fund_id | replace("'", "''") }}'{% if not loop.last %},{% endif %}
        {% endfor %}
    ]::varchar[]) as fund_id)
),
daily as (
    select raw.* from raw cross join parameters where month between start_month and end_month
),
panel as (
    select * from daily qualify valuation_date=max(valuation_date) over (partition by fund_id,month)
),
quality as (
    select count(*) as n_rows,count(distinct fund_id) as n_funds,
        count(distinct (fund_id,month)) as n_keys,count(distinct month) as n_months from panel
),
validated as (
    select parameters.*,
        case when n_funds between 2 and 8
            and n_funds=(select count(*) from funds)
            and n_funds=(select count(distinct fund_id) from funds)
            and not exists (select 1 from daily d where not exists (select 1 from funds f where f.fund_id=d.fund_id))
            and not exists (select 1 from daily where fund_id is null or trim(fund_id)=''
                or nav is null or not isfinite(nav) or nav<=0
                or source_url is null or not starts_with(source_url,'https://')
                or source_sha256 is null or not regexp_full_match(source_sha256,'[0-9a-fA-F]{64}')
                or available_at is null or available_at<valuation_date
                or retrieved_at is null or retrieved_at::date<available_at
                or eligible_from is null or eligible_from>valuation_date)
            and not exists (select 1 from raw where valuation_date is null)
            and not exists (select 1 from daily group by fund_id,valuation_date having count(*)<>1)
            and not exists (select 1 from panel group by month having count(distinct valuation_date)<>1)
            and not exists (select 1 from panel where available_at>=month+interval '1 month' and month<end_month)
            and n_months=date_diff('month',start_month,end_month)+1
            and n_rows=n_keys and n_rows=n_funds*n_months
            and date_diff('month',start_month,train_end)>=36
            and date_diff('month',train_end,end_month)>=12
            and grid_units in (5,10)
            and isfinite(risk_free_annual) and risk_free_annual>-1
            and isfinite(risk_cap) and risk_cap>0
            and isfinite(turnover_cost) and turnover_cost between 0 and 0.1
            and shrinkage between 0 and 1
            and mean_shrinkage between 0 and 1
            and max_weight between 1.0/n_funds and 1
            and len(fixed_weights)=n_funds and abs(list_sum(fixed_weights)-1)<1e-9
            and list_min(fixed_weights)>=0 and list_max(fixed_weights)<=1
        then n_funds else error('投信・日次NAV・公表日・購入可能日・共通月末・36学習/12評価月・リスク/費用/固定配分の入力契約違反')
        end as n_funds,
        pow(1+risk_free_annual,1.0/12)-1 as risk_free_monthly
    from parameters cross join quality
),
fund_returns as (
    select p.month,f.fund_index,p.nav/lag(p.nav) over (partition by p.fund_id order by p.month)-1 as monthly_return
    from panel p join funds f using (fund_id)
),
returns_by_month as (
    select month,list(monthly_return order by fund_index) as returns
    from fund_returns where monthly_return is not null group by month
),
decisions as (
    select distinct r.month as evaluation_month,w.lookback,case when s.sample=1 then 0.0 else v.shrinkage end as shrink
    from returns_by_month r cross join validated v
    cross join (values (24),(36),(60)) w(lookback)
    cross join (values (0),(1)) s(sample)
    where r.month>v.train_end and date_diff('month',v.start_month,v.train_end)>=w.lookback
),
sample_moments as (
    select d.evaluation_month,d.lookback,d.shrink,a.fund_index as i,b.fund_index as j,
        avg(a.monthly_return)*12 as mu,
        covar_samp(a.monthly_return,b.monthly_return)*12 *
            case when a.fund_index=b.fund_index then 1 else 1-d.shrink end as covariance
    from decisions d
    join fund_returns a on a.month>=d.evaluation_month-d.lookback*interval '1 month' and a.month<d.evaluation_month
    join fund_returns b on b.month=a.month
    group by d.evaluation_month,d.lookback,d.shrink,a.fund_index,b.fund_index
    having count(a.monthly_return)=d.lookback and count(b.monthly_return)=d.lookback
),
moments as (
    select m.* replace (case when m.shrink=0 then m.mu else
        (1-v.mean_shrinkage)*m.mu+v.mean_shrinkage*avg(m.mu) over (partition by m.evaluation_month,m.lookback,m.shrink,m.j) end as mu)
    from sample_moments m cross join validated v
),
allocations(i,remaining,units) as (
    select 0::bigint,grid_units::bigint,[]::integer[] from validated
    union all
    select a.i+1,a.remaining-w,list_append(a.units,w::integer)
    from allocations a cross join validated v cross join lateral range(0,a.remaining+1) r(w)
    where a.i<v.n_funds and (a.i+1<v.n_funds or w=a.remaining)
),
grid as (
    select list_transform(units,lambda w: w::double/grid_units) as weights
    from allocations cross join validated where i=n_funds and remaining=0
    union
    select list_transform(range(1,n_funds+1),lambda i: 1.0/n_funds) from validated
),
candidates as (
    select 'candidate' as role,weights from grid cross join validated where list_max(weights)<=max_weight+1e-12
    union all select 'equal_weight',list_transform(range(1,n_funds+1),lambda i: 1.0/n_funds) from validated
    union all select 'fixed',fixed_weights from validated
    union all select 'single:'||f.fund_id,list_transform(range(1,n_funds+1),lambda i: (i=f.fund_index)::double)
    from validated cross join funds f
),
estimates as (
    select m.evaluation_month,m.lookback,m.shrink,c.role,c.weights,
        sum(c.weights[m.i]*m.mu order by m.i) filter (where m.i=m.j) as annual_mean,
        sqrt(greatest(0,sum(c.weights[m.i]*m.covariance*c.weights[m.j] order by m.i,m.j))) as annual_volatility
    from moments m cross join candidates c group by m.evaluation_month,m.lookback,m.shrink,c.role,c.weights
),
ranked as (
    select e.*,(annual_mean-12*v.risk_free_monthly)/nullif(annual_volatility,0) as train_sharpe,
        max(annual_mean) over (partition by evaluation_month,lookback,shrink,role
            order by annual_volatility,annual_mean desc,weights rows between unbounded preceding and 1 preceding) as prior_best
    from estimates e cross join validated v
),
selected as (
    select * replace ('min_variance' as role) from ranked where role='candidate'
    qualify row_number() over (partition by evaluation_month,lookback,shrink order by annual_volatility,annual_mean desc,weights)=1
    union all
    select * replace ('max_sharpe' as role) from ranked where role='candidate' and train_sharpe is not null
    qualify row_number() over (partition by evaluation_month,lookback,shrink order by train_sharpe desc,annual_volatility,weights)=1
    union all
    select r.* replace ('max_return_risk_cap' as role) from ranked r
    where role='candidate' and annual_volatility<=(select risk_cap from validated)
    qualify row_number() over (partition by evaluation_month,lookback,shrink order by annual_mean desc,annual_volatility,weights)=1
    union all select * from ranked where role<>'candidate'
),
complete_strategies as (
    select lookback,shrink,role from selected group by lookback,shrink,role
    having count(*)=(select date_diff('month',train_end,end_month) from validated)
),
realized as (
    select s.*,list_dot_product(s.weights,r.returns) as gross_return,
        list_transform(s.weights,lambda w, i: w*(1+r.returns[i])/(1+list_dot_product(s.weights,r.returns))) as end_weights
    from selected s join complete_strategies using (lookback,shrink,role)
    join returns_by_month r on r.month=s.evaluation_month
),
drift as (
    select *,lag(end_weights) over (partition by lookback,shrink,role order by evaluation_month) as previous_weights from realized
),
trades as (
    select *,case when previous_weights is null then 0.0
        else 0.5*list_sum(list_transform(weights,lambda w, i: abs(w-previous_weights[i]))) end as turnover from drift
),
net as (
    select t.*,(1+gross_return)*(1-turnover*v.turnover_cost)-1 as monthly_return,v.risk_free_monthly
    from trades t cross join validated v
),
wealth as (
    select *,exp(sum(ln(1+monthly_return)) over history) as cumulative_wealth,
        exp(12*avg(ln(1+monthly_return)) over history)-1 as cagr,
        (avg(monthly_return-risk_free_monthly) over history)*sqrt(12)/nullif(stddev_samp(monthly_return) over history,0) as sharpe,
        case when count(*) over recent=12 then (avg(monthly_return-risk_free_monthly) over recent)*sqrt(12)/
            nullif(stddev_samp(monthly_return) over recent,0) end as rolling_sharpe,
        avg(turnover) over history*12 as annual_turnover
    from net
    window history as (partition by lookback,shrink,role order by evaluation_month rows unbounded preceding),
        recent as (partition by lookback,shrink,role order by evaluation_month rows between 11 preceding and current row)
),
drawdowns as (
    select *,cumulative_wealth/greatest(1.0,max(cumulative_wealth) over (
        partition by lookback,shrink,role order by evaluation_month rows unbounded preceding))-1 as drawdown from wealth
),
identities as (select list(fund_id order by fund_index) as fund_ids from funds),
provenance as (select list(distinct source_sha256 order by source_sha256) as source_sha256s from panel),
series as (
    select evaluation_month,lookback,shrink,role,weights,annual_mean,annual_volatility,train_sharpe,
        monthly_return,cumulative_wealth,drawdown,turnover,cagr,sharpe,rolling_sharpe,annual_turnover,
        min(drawdown) over (partition by lookback,shrink,role order by evaluation_month rows unbounded preceding) as max_drawdown
    from drawdowns
    union all
    select evaluation_month,lookback,shrink,'frontier',weights,annual_mean,annual_volatility,train_sharpe,
        null,null,null,null,null,null,null,null,null
    from ranked where role='candidate' and (prior_best is null or annual_mean>prior_best)
)
select evaluation_month,(evaluation_month-lookback*interval '1 month')::date as training_start,
    (evaluation_month-interval '1 month')::date as training_end,
    lookback as training_months,shrink as covariance_shrinkage,role as strategy_id,
    to_json(map(fund_ids,weights)) as allocation,
    annual_mean as train_annual_mean,annual_volatility as train_annual_volatility,train_sharpe,
    monthly_return,cumulative_wealth,drawdown,turnover,cagr,sharpe,rolling_sharpe,annual_turnover,max_drawdown,
    grid_units,case when shrink=0 then 0.0 else mean_shrinkage end as mean_shrinkage,max_weight,risk_free_annual,risk_cap,turnover_cost,source_sha256s
from series cross join identities cross join provenance cross join validated
order by evaluation_month,training_months,covariance_shrinkage,strategy_id,train_annual_volatility,allocation
