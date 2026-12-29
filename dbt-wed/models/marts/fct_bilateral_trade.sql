{{
    config(
        materialized='table',
        schema='marts',
        engine='MergeTree()',
        order_by=['year', 'exporter_m49', 'importer_m49'],
        contract={'enforced': true}
        )
}}

-- One row per year x exporter x importer, with both ends' reported figures.
-- Join exporter_m49 and importer_m49 to dim_trade_area for names and types.
--
-- trade_value_usd is the figure to use by default: the importer's where it exists, otherwise
-- the exporter's. Importers usually record goods more carefully, because they charge duty on
-- them. trade_value_source says which end it came from, since importer figures usually include
-- freight and insurance (CIF) and exporter figures do not (FOB).

select
    year,
    exporter_m49,
    importer_m49,
    exporter_reported_usd,
    importer_reported_usd,
    coalesce(importer_reported_usd, exporter_reported_usd) as trade_value_usd,
    cast(
        if(importer_reported_usd is not null, 'importer', 'exporter')
        as LowCardinality(String)
    ) as trade_value_source,
    cast(importer_value_basis as LowCardinality(Nullable(String))) as importer_value_basis,
    cast(reported_by as LowCardinality(String)) as reported_by,
    is_intra_african,
    cast(exporter_hs_edition as LowCardinality(Nullable(String))) as exporter_hs_edition,
    cast(importer_hs_edition as LowCardinality(Nullable(String))) as importer_hs_edition
from {{ source('pg_bridge', 'int_comtrade_bilateral_flows') }}
