{{
    config(
        materialized='table',
        schema='marts',
        engine='MergeTree()',
        order_by=['country_code', 'year'],
        contract={'enforced': true}
        )
}}

-- One row per African country x year with its size and its total trade, so that totals, balances,
-- shares of GDP and figures for a whole region need no joins.
--
-- The two sources are stacked and then grouped. A sum of only NULLs is NULL, so a year without
-- trade data stays empty and does not become zero.

with measures as (
    select
        country_code,
        year,
        if(indicator_code = 'SP.POP.TOTL', value, null) as population,
        if(indicator_code = 'NY.GDP.MKTP.CD', value, null) as gdp_usd,
        cast(null as Nullable(Float64)) as exports_usd,
        cast(null as Nullable(Float64)) as imports_usd,
        cast(null as Nullable(Float64)) as exports_to_africa_usd,
        cast(null as Nullable(Float64)) as imports_from_africa_usd
    from {{ ref('fct_economic_indicator') }}
    where indicator_code in ('SP.POP.TOTL', 'NY.GDP.MKTP.CD')

    union all

    select
        country_code,
        year,
        null as population,
        null as gdp_usd,
        exports_usd,
        imports_usd,
        if(partner_is_african, exports_usd, 0) as exports_to_africa_usd,
        if(partner_is_african, imports_usd, 0) as imports_from_africa_usd
    from {{ ref('fct_country_partner_trade') }}
),

totals as (
    select
        country_code,
        year,
        sum(m.population) as population,
        sum(m.gdp_usd) as gdp_usd,
        sum(m.exports_usd) as exports_usd,
        sum(m.imports_usd) as imports_usd,
        sum(m.exports_to_africa_usd) as exports_to_africa_usd,
        sum(m.imports_from_africa_usd) as imports_from_africa_usd
    from measures m
    group by country_code, year
)

select
    t.country_code as country_code,
    c.country_name as country_name,
    c.region_name as region_name,
    c.subregion_name as subregion_name,
    t.year as year,
    t.population as population,
    t.gdp_usd as gdp_usd,
    t.exports_usd as exports_usd,
    t.imports_usd as imports_usd,
    t.exports_usd - t.imports_usd as trade_balance_usd,
    t.exports_to_africa_usd as exports_to_africa_usd,
    t.imports_from_africa_usd as imports_from_africa_usd,
    -- What a reader must know about the territory behind the trade figures.
    multiIf(
        t.country_code = 'SDN' and t.year <= 2010, 'Includes South Sudan',
        t.country_code = 'SDN' and t.year = 2011, 'Includes South Sudan until July',
        t.country_code = 'SSD' and t.year <= 2011, 'Included in Sudan',
        t.country_code = 'ETH' and t.year <= 1992, 'Includes Eritrea',
        t.country_code = 'ERI' and t.year <= 1992, 'Included in Ethiopia',
        t.country_code in ('BWA', 'LSO', 'NAM', 'SWZ', 'ZAF') and t.year <= 1999,
        'Reported together as the Southern African Customs Union',
        ''
    ) as trade_coverage
from totals t
inner join {{ ref('dim_country') }} c on c.country_code = t.country_code and c.is_current = 1
