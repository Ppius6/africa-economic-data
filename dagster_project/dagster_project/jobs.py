from dagster import AssetSelection, define_asset_job

# One job covering the whole pipeline: ingestion -> Postgres (raw/staging/core) -> ClickHouse
# (marts). Dagster resolves execution order from the dependency graph itself (verified
# correct across every layer boundary this session), so selecting "everything" is safe —
# no manual sequencing needed here.
wdi_refresh_job = define_asset_job(
    "wdi_refresh",
    selection=AssetSelection.groups("wdi"),
)

# The HS-chapter chain: the product raw tables and every model built from them.
comtrade_product_assets = AssetSelection.assets(
    "comtrade_product_raw", "comtrade_hs_raw"
).downstream()

# The all-products chain: the rest of the comtrade group.
comtrade_refresh_job = define_asset_job(
    "comtrade_refresh",
    selection=AssetSelection.groups("comtrade") - comtrade_product_assets,
)

comtrade_product_refresh_job = define_asset_job(
    "comtrade_product_refresh",
    selection=comtrade_product_assets,
)

# This job has no schedule. A new report comes out once a year, and its file name must first be
# added to REPORT_FILES in ingestion/visa_openness/reports.py, so run the job by hand after that.
visa_openness_refresh_job = define_asset_job(
    "visa_openness_refresh",
    selection=AssetSelection.groups("visa_openness"),
)