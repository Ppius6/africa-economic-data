-- Checks the rule behind trade_value_usd in both trade facts. Returns the rows that break it.
--
-- The importer's figures are used if the importer reported anything for the year and pair,
-- otherwise the exporter's. In fct_bilateral_product_trade one end is used for all chapters
-- of a pair, because mixing ends counts goods filed under different chapters twice.
{{ config(tags=["clickhouse"]) }}

with
    flows as (
        select
            'fct_bilateral_trade' as fact,
            year,
            exporter_m49,
            importer_m49,
            'TOTAL' as product,
            exporter_reported_usd,
            importer_reported_usd,
            trade_value_usd,
            toString(trade_value_source) as source_used
        from {{ ref("fct_bilateral_trade") }}

        union all

        select
            'fct_bilateral_product_trade' as fact,
            year,
            exporter_m49,
            importer_m49,
            toString(hs_chapter) as product,
            exporter_reported_usd,
            importer_reported_usd,
            trade_value_usd,
            toString(trade_value_source) as source_used
        from {{ ref("fct_bilateral_product_trade") }}
    ),

    expected as (
        select
            *,
            if(
                max(importer_reported_usd is not null) over (
                    partition by fact, year, exporter_m49, importer_m49
                ),
                'importer',
                'exporter'
            ) as expected_source
        from flows
    )

select *
from expected
where
    source_used <> expected_source
    -- No trade value is negative, so -1 stands for NULL in this comparison.
    or ifNull(trade_value_usd, -1) <> ifNull(
        if(expected_source = 'importer', importer_reported_usd, exporter_reported_usd), -1
    )
