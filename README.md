# African Economic & Trade Analytics Pipeline

An end-to-end data engineering pipeline for 54 African countries, with three sources:

- **WDI**: economic indicators from the World Bank's World Development Indicators API, historized over time.
- **UN Comtrade**: annual trade between each country and its partners, from the UN Comtrade API.
- **Africa Visa Openness Index**: how freely each country admits citizens of other African countries, from the African Development Bank's yearly PDF reports.

Each source is its own pipeline, with its own Dagster jobs. WDI and Comtrade also have schedules.

The architecture uses PostgreSQL for the raw, staging and core layers and ClickHouse for the marts. Instead of duplicating Postgres data into ClickHouse, the marts query staging and core through a live cross-database bridge, keeping the analytical layer current without an additional data-copy step.

## Tech stack

- **Ingestion**: Python
- **Transformation**: dbt-core (`dbt-postgres` for staging and core, `dbt-clickhouse` for the marts)
- **Warehouses**: Postgres (raw, staging, core) and ClickHouse (marts), in Docker
- **Orchestration**: Dagster
- **BI**: Power BI
- **Chat agent**: DeepSeek, FastAPI, React and TypeScript

## Architecture

![Architecture: public data flows through PostgreSQL into ClickHouse, and the chat agent answers questions from it, with code checking what the AI model writes](architecture.png)

## Documentation

Column-level docs, lineage graph, and test coverage:
**[africa-data-docs.pages.dev](https://africa-data-docs.pages.dev)**

Every mart carries an enforced dbt contract, so a schema change that doesn't match the declared column types fails the build.

## Data scope

- 54 African sovereign states, as a fixed ISO3 list.
- **WDI**: 26 indicators covering growth, trade, demographics, labor, prices, health, education, infrastructure, and agriculture. Observations run from 1990 to the latest year WDI has published, with income classification history starting in 1987.
- **Comtrade**: total goods trade (HS `TOTAL`) by partner, yearly from 1990. Recent years fill in as countries report, which can take two years or more.
- **Comtrade by product**: the same trade split by HS chapter (2-digit product group), yearly from 2000. Before 2000, few African countries reported to Comtrade themselves.
- **Visa openness**: a score from 0 (closed) to 1 (open) for each country, yearly from 2016. It covers entry into a country, not where its own citizens can travel, and the data does not name the nationalities.

## Marts

| Mart | Grain | Pipeline |
|---|---|---|
| `dim_country` | Country × income-classification period (SCD2) | WDI |
| `dim_indicator` | Indicator | WDI |
| `fct_economic_indicator` | Country × indicator × year | WDI |
| `dim_trade_area` | Comtrade area (M49 code): countries, World, customs unions, other areas | Comtrade |
| `bridge_area_country` | Area × member country | Comtrade |
| `fct_bilateral_trade` | Year × exporter × importer | Comtrade |
| `dim_hs_chapter` | HS chapter, with its HS section | Comtrade products |
| `fct_bilateral_product_trade` | Year × exporter × importer × HS chapter | Comtrade products |
| `fct_country_partner_trade` | African country × partner × year, with names | Comtrade |
| `fct_country_year` | African country × year: population, GDP and total trade | Comtrade |
| `fct_subregion_trade` | UN subregion of Africa × year: total trade, and trade among its own countries | Comtrade |
| `fct_visa_openness` | African country × year: openness score, rank and visa rules | Visa openness |

## Key design decisions

- **Raw is untouched.** API responses, and the score lines read from the visa reports, land as JSONB in the `raw` schema. Each load replaces the previous copy, so history is kept in `core`, not here.
- **Ingestion is idempotent.** Each run replaces whole slices in a single transaction: one indicator at a time for WDI, covering every year since 1990, one year and reporting side at a time for Comtrade, covering the last five complete years, and one report at a time for visa openness. Re-runs never leave duplicates. If a source fails or returns incomplete data, the existing rows stay in place and the run reports what it skipped.
- **History is kept.**
  - `dim_country` is an SCD2 dimension. A seed backfills the World Bank's income-classification history (1987 onward), and a dbt snapshot tracks changes from its first run. `dim_country` unions the two.
  - Indicator values are snapshotted too, so when the World Bank revises a figure, the old and new values both stay on record. The fact table reads only the current row.
- **The marts read Postgres through a live bridge.** ClickHouse's `PostgreSQL` table engine exposes staging and core as `pg_bridge.*`, and the mart models read it via `source()`, since dbt can't `ref()` across adapters. No data is copied.

### Comtrade

- **Both ends of each flow are kept.** A country's exports to a partner and the partner's imports from it are reported separately, and they rarely agree. `fct_bilateral_trade` stores both as `exporter_reported_usd` and `importer_reported_usd`. Imports are usually valued including freight and insurance (CIF), exports at the border (FOB).
- **The importer's figures are preferred.** `trade_value_usd` holds the importer's figure where it exists and the exporter's otherwise, and `trade_value_source` says which was used. In `fct_bilateral_product_trade` the choice is made once per country pair and year, not per chapter. The two ends sometimes file the same goods under different chapters, so choosing per chapter would count them twice.
- **Countries that do not report are still covered.** Each year is pulled twice: the 54 countries' own reports, and every country's reports about them. Partners' figures cover countries that don't report, such as Libya or Somalia.
- **Countries are matched on M49 codes, which change over time.** Ethiopia (230, later 231) and Sudan (736, later 729) each have two codes, and the Southern African Customs Union (711) reported for South Africa, Botswana, Lesotho, Namibia and Eswatini until 1999.
- **Summing through `bridge_area_country` double-counts.** It maps the customs union to all five members, so a sum joined through it counts the union's trade once per member. Use it to filter or label, not to total.
- **Scheduled runs refresh only recent years.** A run without arguments re-pulls the last five complete years, about 12 API calls. Each run replaces one year at a time, and keeps the existing rows if the API returns much less than before. For a full refresh, run it by hand with a year range (see below).

### Visa openness

- **The scores are read from PDF files.** The loader finds the page with the score table by itself, because its number changes every year. It keeps a copy of each report in `ingestion/visa_openness/files/`, which Git ignores because the reports are copyrighted.
- **Percentages are used to compare years.** The 2016 report has no counts of nationalities, so those columns are NULL for that year.
- **A new report is added by hand.** One comes out each year, and its file name follows no pattern. Add it to `REPORT_FILES` in `ingestion/visa_openness/reports.py`, run `docker compose up -d --build`, and launch `visa_openness_refresh`.

## Running locally

1. Copy the environment file, add a free UN Comtrade API key as `COMTRADE_API_KEY` (from [comtradedeveloper.un.org](https://comtradedeveloper.un.org)), and start everything:

   ```bash
   cp .env.example .env
   docker compose up -d
   ```

   The first run builds the image and takes a few minutes.

2. Open the Dagster UI at <http://localhost:3100>. To use another port, set `DAGSTER_PORT` in `.env`.

3. Go to Overview → Jobs and launch a run of each pipeline:
   - `wdi_refresh` builds WDI raw, staging and core, then the marts.
   - `comtrade_refresh` does the same for Comtrade. Run `wdi_refresh` first, since Comtrade reads the country list from WDI's staging layer.
   - `comtrade_product_refresh` loads Comtrade trade by HS chapter and builds its marts. Run it after `comtrade_refresh`, which builds the area list it needs. It takes about 45 minutes, and pulls the last five complete years.
   - `visa_openness_refresh` reads the visa reports and builds their mart. Run it after `wdi_refresh`, which builds the country list it needs. It takes about a minute.

To stop: 

- `docker compose down` 

Or delete everything:
- `docker compose down -v` deletes it.

After changing anything, run `docker compose up -d --build`.

### Optional

- **Single asset:** Overview → Assets, select it, click Materialize selected. Use the graph view to see the full dependency chain.
- **Schedules:** `wdi_refresh_schedule` and `comtrade_refresh_schedule` both run Mondays at 6am (Nairobi time). `comtrade_product_refresh_schedule` runs on the 1st of each month at 8am. All three start paused. Turn them on under Overview → Schedules after a manual run of each succeeds. `visa_openness_refresh` has no schedule, because each new report must first be added by hand.
- **Full Comtrade refresh:** `cd ingestion && uv run python -m comtrade.pipeline 1990 2025` re-pulls every year (74 API calls; the free key allows 500 a day). For products, run `uv run python -m comtrade.product_pipeline 2000 2025` from the same folder; it makes about 16 calls and takes about 9 minutes per year.
- **Tests:** `uv run pytest` from the project root.
- **Documentation site:** after changing a model, build the site and publish it to Cloudflare Pages. The databases must be running.

  ```bash
  uv run --env-file .env bash scripts/build_docs.sh
  npx wrangler pages deploy dbt-wed/target/site --project-name africa-data-docs --branch main
  ```

- **Without Dagster:** with the databases running and `uv sync` done, run these in order:

  ```bash
  cd ingestion && uv run python -m wdi.pipeline && uv run python -m comtrade.pipeline
  uv run python -m comtrade.product_pipeline  # about 45 minutes
  uv run python -m visa_openness.pipeline
  cd ../dbt-wed
  uv run dbt build --target dev --select tag:postgres
  uv run dbt build --target clickhouse --select tag:clickhouse
  ```

## Chat agent

A web page that answers questions about the marts in plain language. A language model writes the SQL, and the code checks that every query only reads the marts and that the figures in the answer came from a query.

It starts with everything else in `docker compose up -d`. It needs the marts, and a `DEEPSEEK_API_KEY` in `.env` (from [platform.deepseek.com](https://platform.deepseek.com)). Open <http://localhost:8000>, or set `AGENT_PORT` in `.env` to use another port. Only your own computer can open it, unless you put it online as described below.

Each visitor can ask 10 questions a minute, and everyone together 1,000 a day. Both limits are in `agent/web/limits.py`.

Every question is logged for 90 days, without names or addresses. To see what people asked, what went wrong and what it cost, run:

```bash
docker compose exec agent python -m agent.web.question_log --days 30
```

After changing the agent, run `docker compose up -d --build agent`. To see changes at once while working on it, run it without Docker, which needs Node:

```bash
docker compose stop agent
uv run uvicorn agent.web.server:app --port 8000 --reload
cd agent/frontend && npm ci && npm run dev  # in a second terminal
```

Then open <http://localhost:5173>.

- **Tests:** `uv run pytest` from the project root, and `npm test` in `agent/frontend`.
- **Evaluation:** `uv run python -m agent.evaluation` asks the agent questions with known answers. It calls DeepSeek, so it costs a cent or two. Add `--holdout --repeat 5` to ask separate questions that the agent was never adjusted for, which shows better how accurate it is on new questions.

### Putting the page online

A Cloudflare tunnel gives the page a public address without opening a port on your network. It needs a domain that is on Cloudflare. The page has no login, so anyone with the address can ask questions, within the limits above.

1. In the Cloudflare dashboard, open **Networking > Tunnels** and create a tunnel. Copy only the token from the installation command that it shows: the long text that starts with `eyJ`.
2. Add these lines to `.env`. Without the second one, all visitors share a single limit of 10 questions a minute. The third one starts the tunnel with everything else in `docker compose up -d`.

   ```bash
   TUNNEL_TOKEN=your_tunnel_token
   VISITOR_ADDRESS_HEADER=CF-Connecting-IP
   COMPOSE_PROFILES=online
   ```

3. Run `docker compose up -d --build`, and wait until the dashboard shows the tunnel as connected.
4. In the tunnel's **Routes** tab, add a **Published application**. Choose the address, and enter `http://agent:8000` as the service URL.

To take the page offline, run `docker compose stop tunnel`. The next `docker compose up -d` puts it back online, unless you remove `COMPOSE_PROFILES` from `.env`. The page is only online while this computer is awake and Docker is running. Cloudflare's quick tunnels, which need no domain, do not suit this page, because they do not support its live progress.

## Future directions

- **African transport network** (roads, air routes), modeled as an edge-list fact table.

## License

The code is available under the [MIT License](LICENSE). The data is not covered by it: World Bank data is under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), UN Comtrade data has its own terms of use, and the Africa Visa Openness reports are marked "All rights reserved" by their publisher.
