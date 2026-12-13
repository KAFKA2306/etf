with snapshot as (
    select *
    from read_json_auto('data/official/jpx-etf-new-listings-2026.json')
), rows as (
    select unnest(records) as record from snapshot
)
select
    cast(record.listing_date as date) as listing_date,
    cast(record.code as varchar) as code,
    record.fund_name as fund_name,
    cast(record.index_name as varchar) as index_name,
    record.management_company as management_company,
    cast(record.trading_unit as bigint) as trading_unit,
    cast(record.trust_fee_percent as double) as trust_fee_percent,
    cast(record.indicative_nav as boolean) as indicative_nav,
    cast(record.active_etf as boolean) as active_etf
from rows
