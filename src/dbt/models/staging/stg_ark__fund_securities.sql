{{ config(materialized='ephemeral') }}

select fund, security
from {{ source('ark_snapshot', 'holdings') }}
