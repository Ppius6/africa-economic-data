{{
    config(
        materialized='table',
        schema='marts',
        engine='MergeTree()',
        order_by=['subregion_name', 'year'],
        contract={'enforced': true}
        )
}}

-- One row per UN subregion of Africa x year with its total trade.
--
-- Until 1999 the five countries of Southern Africa were reported together as the Southern African
-- Customs Union (M49 code 711). They have no figures of their own for those years, so adding up the
-- countries gives nothing. Here the union's figure stands for the subregion.

with areas as (
    select a.m49_code as m49_code, c.subregion_name as subregion_name
    from {{ ref('dim_trade_area') }} a
    inner join {{ ref('dim_country') }} c on c.country_code = a.iso3 and c.is_current = 1

    union all

    select a.m49_code as m49_code, 'Southern Africa' as subregion_name
    from {{ ref('dim_trade_area') }} a
    where a.m49_code = 711
),

sides as (
    select
        e.subregion_name as subregion_name,
        f.year as year,
        f.trade_value_usd as exported,
        0 as imported,
        if(f.is_intra_african, f.trade_value_usd, 0) as exported_to_africa,
        0 as imported_from_africa,
        if(i.subregion_name = e.subregion_name, f.trade_value_usd, 0) as traded_within
    from {{ ref('fct_bilateral_trade') }} f
    inner join areas e on e.m49_code = f.exporter_m49
    left join areas i on i.m49_code = f.importer_m49

    union all

    select
        i.subregion_name as subregion_name,
        f.year as year,
        0 as exported,
        f.trade_value_usd as imported,
        0 as exported_to_africa,
        if(f.is_intra_african, f.trade_value_usd, 0) as imported_from_africa,
        0 as traded_within
    from {{ ref('fct_bilateral_trade') }} f
    inner join areas i on i.m49_code = f.importer_m49
),

totals as (
    select
        subregion_name,
        year,
        sum(s.exported) as exports_usd,
        sum(s.imported) as imports_usd,
        sum(s.exported_to_africa) as exports_to_africa_usd,
        sum(s.imported_from_africa) as imports_from_africa_usd,
        sum(s.traded_within) as trade_within_subregion_usd
    from sides s
    group by subregion_name, year
)

select
    cast(t.subregion_name as String) as subregion_name,
    cast(t.year as Int32) as year,
    cast(t.exports_usd as Float64) as exports_usd,
    cast(t.imports_usd as Float64) as imports_usd,
    cast(t.exports_usd - t.imports_usd as Float64) as trade_balance_usd,
    cast(t.exports_to_africa_usd as Float64) as exports_to_africa_usd,
    cast(t.imports_from_africa_usd as Float64) as imports_from_africa_usd,
    -- The customs union did not report the trade among its members, which is not the same as zero.
    cast(if(t.subregion_name = 'Southern Africa' and t.year <= 1999, null, t.trade_within_subregion_usd)
        as Nullable(Float64)) as trade_within_subregion_usd,
    multiIf(
        t.subregion_name = 'Southern Africa' and t.year <= 1999,
        'Reported as the Southern African Customs Union, without the trade among its five members',
        t.subregion_name = 'Northern Africa' and t.year <= 2010, 'Includes South Sudan',
        t.subregion_name = 'Northern Africa' and t.year = 2011, 'Includes South Sudan until July',
        t.subregion_name = 'Eastern Africa' and t.year <= 2011, 'Without South Sudan, which is included in Northern Africa',
        ''
    ) as trade_coverage
from totals t
