{{
    config(
        materialized='table',
        schema='marts',
        engine='MergeTree()',
        order_by=['country_code', 'year', 'partner_code'],
        contract={'enforced': true}
        )
}}

-- One row per African country x partner x year, seen from the country's side. It holds the same
-- figures as fct_bilateral_trade with the names already joined, so that a reader needs no joins:
-- joining dim_country without is_current, for example, counts a country's trade several times.
--
-- Trade between two African countries appears twice, once from each side. Sum it through
-- fct_bilateral_trade for the total.

with areas as (
    select
        m49_code,
        area_name,
        area_type,
        is_in_scope,
        valid_from,
        iso3,
        -- Old and new codes of one country come together. Areas without ISO3 keep their own code.
        cast(coalesce(iso3, toString(m49_code)) as String) as area_code
    from {{ ref('dim_trade_area') }}
),

partners as (
    select
        area_code,
        argMax(area_name, (coalesce(valid_from, toDate32('1900-01-01')), m49_code)) as partner_name,
        any(area_type) as partner_type,
        max(is_in_scope) as partner_is_african
    from areas
    group by area_code
),

countries as (
    select country_code, country_name, region_name, subregion_name
    from {{ ref('dim_country') }}
    where is_current
),

flows as (
    select year, exporter_m49 as country_m49, importer_m49 as partner_m49,
        trade_value_usd as exported, toFloat64(0) as imported
    from {{ ref('fct_bilateral_trade') }}
    union all
    select year, importer_m49 as country_m49, exporter_m49 as partner_m49,
        toFloat64(0) as exported, trade_value_usd as imported
    from {{ ref('fct_bilateral_trade') }}
),

totals as (
    select
        cast(assumeNotNull(c.iso3) as String) as country_code,
        p.area_code as partner_code,
        f.year as year,
        sum(assumeNotNull(f.exported)) as exports_usd,
        sum(assumeNotNull(f.imported)) as imports_usd
    from flows f
    inner join areas c on c.m49_code = f.country_m49
    inner join areas p on p.m49_code = f.partner_m49
    where c.is_in_scope and c.iso3 is not null
    group by country_code, partner_code, year
)

select
    t.country_code as country_code,
    n.country_name as country_name,
    n.region_name as region_name,
    n.subregion_name as subregion_name,
    t.year as year,
    t.partner_code as partner_code,
    cast(p.partner_name as String) as partner_name,
    cast(p.partner_type as LowCardinality(String)) as partner_type,
    cast(p.partner_is_african as Bool) as partner_is_african,
    t.exports_usd as exports_usd,
    t.imports_usd as imports_usd,
    t.exports_usd - t.imports_usd as trade_balance_usd,
    -- What a reader must know about the territory behind the figures. fct_country_year has the
    -- countries without trade of their own as well.
    multiIf(
        t.country_code = 'SDN' and t.year <= 2010, 'Includes South Sudan',
        t.country_code = 'SDN' and t.year = 2011, 'Includes South Sudan until July',
        t.country_code = 'ETH' and t.year <= 1992, 'Includes Eritrea',
        ''
    ) as trade_coverage
from totals t
inner join countries n on n.country_code = t.country_code
inner join partners p on p.area_code = t.partner_code
