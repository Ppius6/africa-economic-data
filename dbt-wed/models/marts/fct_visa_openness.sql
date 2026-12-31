{{
    config(
        materialized='table',
        schema='marts',
        engine='MergeTree()',
        order_by=['country_code', 'year'],
        contract={'enforced': true}
    )
}}

-- One row per African country and yearly report of the Africa Visa Openness Index, with the
-- country's names, so that a ranking or an average for a region needs no joins.

with current_country as (
    select
        country_code,
        country_name,
        region_name,
        subregion_name
    from {{ ref('dim_country') }}
    where is_current
)

select
    vo.country_code as country_code,
    cc.country_name as country_name,
    cc.region_name as region_name,
    cc.subregion_name as subregion_name,
    vo.report_year as year,
    vo.openness_score as openness_score,
    vo.openness_rank as openness_rank,
    vo.visa_free_percent as visa_free_percent,
    vo.visa_on_arrival_percent as visa_on_arrival_percent,
    vo.visa_required_percent as visa_required_percent,
    vo.visa_free_countries as visa_free_countries,
    vo.visa_on_arrival_countries as visa_on_arrival_countries,
    vo.visa_required_countries as visa_required_countries
from {{ source('pg_bridge', 'stg_visa_openness') }} vo
left join current_country cc
    on cc.country_code = vo.country_code