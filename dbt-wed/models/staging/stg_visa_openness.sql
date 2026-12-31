-- One row per country and yearly report of the Africa Visa Openness Index.
-- The 2016 report gives whole percentages but later reports count countries, out of 54 in 2017 and 53 since then. This model turns the counts into percentages, so that every year can be compared.

with source as (
    select * from {{ source('raw', 'visa_openness_raw') }}
),

typed as (
    select
        country_code,
        report_year,
        (raw_record ->> 'no_visa')::int as no_visa,
        (raw_record ->> 'visa_on_arrival')::int as visa_on_arrival,
        (raw_record ->> 'visa_required')::int as visa_required,
        (raw_record ->> 'score')::numeric as openness_score,
        (raw_record ->> 'rank')::int as openness_rank,
        ingested_at
    from source
),

with_total as (
    select 
        *,
        -- 100 in the 2016 report, since its figures are percentages already.
        no_visa + visa_on_arrival + visa_required as total
    from typed
)

select
    country_code,
    report_year,
    round(100.0 * no_visa / total, 1) as visa_free_percent,
    round(100.0 * visa_on_arrival / total, 1) as visa_on_arrival_percent,
    round(100.0 * visa_required / total, 1) as visa_required_percent,
    case when total < 100 then no_visa end as visa_free_countries,
    case when total < 100 then visa_on_arrival end as visa_on_arrival_countries,
    case when total < 100 then visa_required end as visa_required_countries,
    openness_score,
    openness_rank,
    ingested_at
from with_total