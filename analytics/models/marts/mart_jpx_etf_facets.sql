with listings as (
    select * from {{ ref('stg_jpx__etf_listings') }}
), flags as (
    select 'true' as flag union all select 'false'
)
select 'management_company' as facet, management_company as value, count(*) as record_count
from listings group by management_company
union all
select 'listing_month', strftime(listing_date, '%Y-%m'), count(*)
from listings group by strftime(listing_date, '%Y-%m')
union all
select 'active_etf', flags.flag, count(listings.code)
from flags left join listings on listings.active_etf = cast(flags.flag as boolean)
group by flags.flag
union all
select 'indicative_nav', flags.flag, count(listings.code)
from flags left join listings on listings.indicative_nav = cast(flags.flag as boolean)
group by flags.flag
