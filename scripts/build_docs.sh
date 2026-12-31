#!/bin/bash
# Builds the dbt documentation site into dbt-wed/target/site. The databases must be running.
set -euo pipefail
cd "$(dirname "$0")/../dbt-wed"

# Each run reads the column types of one database only, so there are two runs and the results are joined.
dbt docs generate --profiles-dir . --target dev --target-path target/docs_postgres
dbt docs generate --profiles-dir . --target clickhouse --target-path target/docs_clickhouse

python - <<'PY'
import json
import shutil
from pathlib import Path

postgres, clickhouse, site = (Path("target") / name for name in ("docs_postgres", "docs_clickhouse", "site"))
catalog, marts = (json.loads((folder / "catalog.json").read_text()) for folder in (postgres, clickhouse))
for part in ("nodes", "sources"):
    catalog[part].update(marts[part])

shutil.rmtree(site, ignore_errors=True)
site.mkdir(parents=True)
(site / "catalog.json").write_text(json.dumps(catalog))
for name in ("index.html", "manifest.json"):  # The page needs only these three files.
    shutil.copy(clickhouse / name, site / name)

models = [key for key in catalog["nodes"] if key.startswith("model.")]
print(f"Documented {len(models)} models in {site.resolve()}")
PY
