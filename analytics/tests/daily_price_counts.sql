with expected as (
    select unnest(series) as item
    from read_json_auto('data/prices/current.json')
), actual as (
    select symbol, count(*) as n
    from {{ ref('stg_etf__daily_prices') }}
    group by symbol
)
select coalesce(expected.item.symbol, actual.symbol) as symbol
from expected
full outer join actual on expected.item.symbol = actual.symbol
where expected.item.row_count is distinct from actual.n
