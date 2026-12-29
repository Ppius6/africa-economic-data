-- The two country tables must give the same exports and imports as fct_bilateral_trade for every
-- country and year. Returns the ones that differ, for example because a join repeated some rows.
{{ config(tags=["clickhouse"]) }}

with
    expected as (
        select country_code, year, sum(exported) as exports_usd, sum(imported) as imports_usd
        from (
            select a.iso3 as country_code, f.year as year, f.trade_value_usd as exported, 0 as imported
            from {{ ref("fct_bilateral_trade") }} f
            inner join {{ ref("dim_trade_area") }} a on a.m49_code = f.exporter_m49
            where a.is_in_scope and a.iso3 is not null
            union all
            select a.iso3 as country_code, f.year as year, 0 as exported, f.trade_value_usd as imported
            from {{ ref("fct_bilateral_trade") }} f
            inner join {{ ref("dim_trade_area") }} a on a.m49_code = f.importer_m49
            where a.is_in_scope and a.iso3 is not null
        )
        group by country_code, year
    ),

    by_partner as (
        select country_code, year, sum(exports_usd) as exports_usd, sum(imports_usd) as imports_usd
        from {{ ref("fct_country_partner_trade") }}
        group by country_code, year
    ),

    by_year as (
        select country_code, year, exports_usd, imports_usd
        from {{ ref("fct_country_year") }}
        where exports_usd is not null
    ),

    stacked as (
        select 'expected' as source, country_code, year, exports_usd, imports_usd from expected
        union all
        select 'by_partner' as source, country_code, year, exports_usd, imports_usd from by_partner
        union all
        select 'by_year' as source, country_code, year, exports_usd, imports_usd from by_year
    )

select country_code, year
from stacked
group by country_code, year
having count() != 3
    or max(exports_usd) - min(exports_usd) > 1
    or max(imports_usd) - min(imports_usd) > 1
