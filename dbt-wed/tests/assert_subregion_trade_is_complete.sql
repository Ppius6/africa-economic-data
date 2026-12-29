-- The five subregions together must give the exports and imports of all African areas in
-- fct_bilateral_trade, and each subregion must give those of its countries. Returns the years that
-- differ. Southern Africa has no country figures before 2000, so only the first part covers it there.
{{ config(tags=["clickhouse"]) }}

with
    expected as (
        select
            f.year as year,
            sumIf(f.trade_value_usd, e.is_in_scope) as exports_usd,
            sumIf(f.trade_value_usd, i.is_in_scope) as imports_usd
        from {{ ref("fct_bilateral_trade") }} f
        inner join {{ ref("dim_trade_area") }} e on e.m49_code = f.exporter_m49
        inner join {{ ref("dim_trade_area") }} i on i.m49_code = f.importer_m49
        group by f.year
    ),

    all_subregions as (
        select year, sum(exports_usd) as exports_usd, sum(imports_usd) as imports_usd
        from {{ ref("fct_subregion_trade") }}
        group by year
    ),

    countries as (
        select y.subregion_name as subregion_name, y.year as year, sum(y.exports_usd) as exports_usd, sum(y.imports_usd) as imports_usd
        from {{ ref("fct_country_year") }} y
        where y.exports_usd is not null
        group by subregion_name, year
    )

select 'all' as subregion_name, x.year as year
from expected x
left join all_subregions s on s.year = x.year
where abs(x.exports_usd - s.exports_usd) > 100 or abs(x.imports_usd - s.imports_usd) > 100

union all

select c.subregion_name as subregion_name, c.year as year
from countries c
left join {{ ref("fct_subregion_trade") }} s on s.subregion_name = c.subregion_name and s.year = c.year
where abs(c.exports_usd - s.exports_usd) > 100 or abs(c.imports_usd - s.imports_usd) > 100
