{{ config(materialized='table') }}
with listings as (select * from {{ source('jpx_snapshot', 'listings') }})
select 'management_company' as facet, management_company as value, count(*) as count from listings group by management_company
union all
select 'listing_month', left(listing_date, 7), count(*) from listings group by left(listing_date, 7)
union all
select 'active_etf', cast(active_etf as varchar), count(*) from listings group by active_etf
union all
select 'indicative_nav', cast(indicative_nav as varchar), count(*) from listings group by indicative_nav
