{{
    config(
        materialized='table',
        schema='marts',
        engine='MergeTree()',
        order_by=['year', 'hs_chapter', 'exporter_m49', 'importer_m49'],
        contract={'enforced':true}
    )
}}

-- One row per year x exporter x importer x HS chapter (2000 onwards), with both ends' reported figures.
-- Join exporter_m49 and importer_m49 to dim_trade_area, and hs_chapter to dim_hs_chapter, for names.
--
-- trade_value_usd is the figure to use by default. It is importer-first, as in
-- fct_bilateral_trade, but the end is chosen once per year x exporter x importer and used for
-- all of its chapters. The two ends can file the same goods under different chapters, so
-- choosing per chapter would count those goods twice (about 3% too much in most years).
-- Where the importer reported the pair but not this chapter, trade_value_usd is NULL.

with
    flows as (
        select
            *,
            max(importer_reported_usd is not null) over (
                partition by year, exporter_m49, importer_m49
            ) as importer_reported_pair
        from {{ source('pg_bridge', 'int_comtrade_product_flows') }}
    )

select
    year,
    exporter_m49,
    importer_m49,
    cast(hs_chapter as LowCardinality(String)) as hs_chapter,
    exporter_reported_usd,
    importer_reported_usd,
    if(importer_reported_pair, importer_reported_usd, exporter_reported_usd) as trade_value_usd,
    cast(
        if(importer_reported_pair, 'importer', 'exporter') as LowCardinality(String)
    ) as trade_value_source,
    cast(importer_value_basis as LowCardinality(Nullable(String))) as importer_value_basis,
    cast(reported_by as LowCardinality(String)) as reported_by,
    is_intra_african,
    cast(exporter_hs_edition as LowCardinality(Nullable(String))) as exporter_hs_edition,
    cast(importer_hs_edition as LowCardinality(Nullable(String))) as importer_hs_edition
from flows
