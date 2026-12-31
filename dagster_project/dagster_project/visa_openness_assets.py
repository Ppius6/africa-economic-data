import sys
from pathlib import Path

from dagster import AssetExecutionContext, AssetKey, MaterializeResult, MetadataValue, asset
from dagster_dbt import DagsterDbtTranslator, DbtCliResource, dbt_assets

from .wdi_assets import dbt_project

sys.path.insert(
    0, str(Path(__file__).parent.joinpath("../../ingestion").resolve())
)

from visa_openness.pipeline import run as run_visa_openness_ingestion  # noqa: E402
from visa_openness.reports import REPORT_FILES  # noqa: E402

@asset(key="visa_openness_raw", group_name="visa_openness")
def visa_openness_raw_table(context: AssetExecutionContext):
    """
    Read the country scores from the Africa Visa Openness reports into PostgreSQL
    raw.visa_openness_raw. Replace the rows of each report year.
    """
    run_visa_openness_ingestion()

    return MaterializeResult(metadata={
        "source": MetadataValue.text("Africa Visa Openness reports (PDF); rows replaced per report year"),
        "latest_report": max(REPORT_FILES),
    })


# Build the staging table in PostgreSQL.
@dbt_assets(
    manifest=dbt_project.manifest_path,
    select="stg_visa_openness",
    name="visa_openness_postgres_dbt_assets",
)
def visa_openness_postgres_dbt_assets(
        context: AssetExecutionContext,
        dbt: DbtCliResource):

    yield from dbt.cli(
        ["build", "--target", "dev"],
        context=context
    ).stream()

class VisaOpennessDbtTranslator(DagsterDbtTranslator):
    """
    Tells Dagster that the mart reads the staging table, because dbt only sees the bridge between them.
    """
    def get_asset_spec(self, manifest, unique_id, project):
        spec = super().get_asset_spec(manifest, unique_id, project)
        if unique_id == "model.dbt_project.fct_visa_openness":
            spec = spec.merge_attributes(deps=[AssetKey(["staging", "stg_visa_openness"])])
        return spec


# Build the mart in ClickHouse.
@dbt_assets(
    manifest=dbt_project.manifest_path,
    select="fct_visa_openness",
    name="visa_openness_clickhouse_dbt_assets",
    dagster_dbt_translator=VisaOpennessDbtTranslator(),
)
def visa_openness_clickhouse_dbt_assets(
        context: AssetExecutionContext,
        dbt: DbtCliResource):

    yield from dbt.cli(
        ["build", "--target", "clickhouse"],
        context=context
    ).stream()
