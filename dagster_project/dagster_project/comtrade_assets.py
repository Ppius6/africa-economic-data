import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from dagster import AssetExecutionContext, AssetKey, AssetOut, MaterializeResult, MetadataValue, multi_asset
from dagster_dbt import DagsterDbtTranslator, DbtCliResource, DbtProject, dbt_assets

# Load environment variables from the project's .env file.
load_dotenv(Path(__file__).parent.joinpath("../../.env").resolve())

RELATIVE_PATH_TO_DBT_PROJECT = "../../dbt-wed"

# Find the dbt project containing the SQL models.
dbt_project = DbtProject(
    project_dir=Path(__file__).parent.joinpath(
        RELATIVE_PATH_TO_DBT_PROJECT).resolve(),
)

# Prepare dbt files when running Dagster locally in development mode.
dbt_project.prepare_if_dev()

# Map ClickHouse models to the PostgreSQL assets they depend on.
_EXTRA_POSTGRES_DEPS = {
    "model.dbt_project.dim_trade_area": [
        AssetKey(["staging", "stg_comtrade_areas"]),
    ],
    "model.dbt_project.fct_bilateral_trade": [
        AssetKey(["core", "int_comtrade_bilateral_flows"]),
    ],
    "model.dbt_project.fct_bilateral_product_trade": [
        AssetKey(["core", "int_comtrade_product_flows"]),
    ],
    "model.dbt_project.dim_hs_chapter": [
        AssetKey(["staging", "stg_comtrade_hs"]),
    ],
}

# Add these dependencies to Dagster's asset graph.


class BridgeDbtTranslator(DagsterDbtTranslator):
    def get_asset_spec(self, manifest, unique_id, project):
        spec = super().get_asset_spec(manifest, unique_id, project)
        extra_deps = _EXTRA_POSTGRES_DEPS.get(unique_id)
        if extra_deps:
            spec = spec.merge_attributes(deps=extra_deps)
        return spec

# Build staging tables and historical data in PostgreSQL.


@dbt_assets(
    manifest=dbt_project.manifest_path,
    select=(
        "stg_comtrade_areas stg_comtrade_trade stg_comtrade_hs stg_comtrade_product_trade "
        "int_comtrade_bilateral_flows int_comtrade_product_flows"
    ),
    name="comtrade_postgres_dbt_assets",
)
def comtrade_postgres_dbt_assets(
    context: AssetExecutionContext,
    dbt: DbtCliResource
):

    yield from dbt.cli(
        ["build", "--target", "dev"],
        context=context
    ).stream()

# Build tables and views in ClickHouse


@dbt_assets(
    manifest=dbt_project.manifest_path,
    select="dim_trade_area dim_hs_chapter fct_bilateral_trade bridge_area_country fct_bilateral_product_trade "
           "fct_country_partner_trade fct_country_year fct_subregion_trade",
    name="comtrade_clickhouse_dbt_assets",
    dagster_dbt_translator=BridgeDbtTranslator(),
)
def comtrade_clickhouse_dbt_assets(
    context: AssetExecutionContext,
    dbt: DbtCliResource
):

    yield from dbt.cli(
        ["build", "--target", "clickhouse"],
        context=context
    ).stream()


# Availing the ingestion code for importing.
sys.path.insert(
    0, str(Path(__file__).parent.joinpath("../../ingestion").resolve()))

from comtrade.pipeline import run as run_comtrade_ingestion  # noqa: E402

# Refresh the raw tables together as one Dagster operation.


@multi_asset(
    outs={
        "comtrade_trade_raw": AssetOut(key=AssetKey(["comtrade_trade_raw"])),
        "comtrade_reporters_raw": AssetOut(key=AssetKey(["comtrade_reporters_raw"])),
        "comtrade_partner_areas_raw": AssetOut(key=AssetKey(["comtrade_partner_areas_raw"])),
    },
    group_name="comtrade",
    can_subset=False,
)
def comtrade_raw_tables(context: AssetExecutionContext):
    """
    Fetch UN Comtrade annual trade data and reference data into PostgreSQL
    raw.comtrade_raw, raw.comtrade_reporters_raw, and
    raw.comtrade_partner_areas_raw. Replace reference tables in full
    and trade rows per query side and year.
    """
    # Fetch UN Comtrade data and save it to PostgreSQL.
    run_comtrade_ingestion()

    common_note = MetadataValue.text(
        "UN Comtrade API — reference tables replaced in full; trade rows replaced per query side and year")

    # Tell Dagster that each raw table has been updated.
    yield MaterializeResult(asset_key="comtrade_trade_raw", metadata={"source": common_note})
    yield MaterializeResult(asset_key="comtrade_reporters_raw", metadata={"source": common_note})
    yield MaterializeResult(asset_key="comtrade_partner_areas_raw", metadata={"source": common_note})


from comtrade.product_pipeline import run as run_comtrade_product_ingestion  # noqa: E402

# Refresh the HS-chapter raw tables. This runs in its own job (comtrade_product_refresh)
# because a run takes about 45 minutes, against a few minutes for the all-products data.


@multi_asset(
    outs={
        "comtrade_product_raw": AssetOut(key=AssetKey(["comtrade_product_raw"])),
        "comtrade_hs_raw": AssetOut(key=AssetKey(["comtrade_hs_raw"])),
    },
    group_name="comtrade",
    can_subset=False,
)
def comtrade_product_raw_tables(context: AssetExecutionContext):
    """
    Fetch UN Comtrade trade by HS chapter (2-digit) and the HS reference into PostgreSQL
    raw.comtrade_product_raw and raw.comtrade_hs_raw. Replace the HS reference in full
    and trade rows per query side and year, for the last five complete years from 2000.
    """
    run_comtrade_product_ingestion()

    common_note = MetadataValue.text(
        "UN Comtrade API by HS chapter — HS reference replaced in full; trade rows replaced per query side and year")

    yield MaterializeResult(asset_key="comtrade_product_raw", metadata={"source": common_note})
    yield MaterializeResult(asset_key="comtrade_hs_raw", metadata={"source": common_note})
