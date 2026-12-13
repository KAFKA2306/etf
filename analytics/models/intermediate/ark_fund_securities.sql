{{ config(materialized='ephemeral') }}

select fund, security
from {{ source('ark_comparison', 'comparison_holdings') }}
