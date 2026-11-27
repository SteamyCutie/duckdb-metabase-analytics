# NYC 311 street operations

A DuckDB warehouse and an interactive Metabase dashboard for New York City Department of Transportation (DOT) service requests. Operations staff can track incoming volume, identify the most reported problems by borough, and see when reports arrive. The [weekly workflow](https://github.com/SteamyCutie/duckdb-metabase-analytics/actions/workflows/update.yml) publishes a ready-to-query database and dashboard screenshots.

![NYC DOT operations dashboard with weekly volume, closure time, borough breakdown and weekday-by-hour matrix](dashboard/screenshots/overview.png)

[View the Queens dashboard](dashboard/screenshots/queens.png) · [System architecture](docs/architecture.md) · [SQL models](sql/models.sql)

The pictured collection covers October 29 through November 25, 2026. Of 18,230 source rows, 18,130 passed the location and request-field checks. Of those, 12,647 had a usable close time, averaging 82.7 hours. Both dashboard screenshots use the same collection.

## Start the platform

Use Python 3.11+ and Docker with Compose. From the repository root, create a virtual environment and activate it (`source .venv/bin/activate` on macOS/Linux or `.\.venv\Scripts\Activate.ps1` on Windows).

```sh
python -m venv .venv
# Activate the environment first
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `MB_EMAIL` and a strong `MB_PASSWORD` in the local `.env` file. Then run:

```sh
python -m scripts.refresh
docker compose up -d
python -m dashboard.provision
```

Open the dashboard URL printed by the last command and sign in. Provisioning creates the first administrator on a fresh instance, connects the read-only warehouse, and creates the linked questions. Run it again with the same administrator credentials to update the project's questions. Metabase listens at `localhost:3000`. It uses a pinned image with the DuckDB community driver installed.

For offline setup, download **nyc311-analytics** from a successful workflow run and extract `data/analytics.duckdb` under the repository root in place of the refresh command. To refresh an existing installation, run `docker compose stop metabase`, run `python -m scripts.refresh`, then run `docker compose start metabase`. The restart opens the newly published database. To restore a local backup, stop Metabase, copy `data/analytics.duckdb.bak` over the current database and start Metabase.

## Dashboard guide

Select **Request date** and **Borough** at the top to apply the same cohort to all four cards. The date refers to when the request was opened. Clear both filters to view the full extract.

| Question | How to read it |
| --- | --- |
| Weekly request volume | Count of accepted requests by Monday-start week. First and last weeks can be partial. |
| Average hours to close | Mean elapsed hours among requests with a usable close timestamp. Open requests and negative durations still count toward volume. Recent cohorts have had less time to close. |
| Top five problems by borough | Stacks the five most frequent problem types within the selected filters. The ranking recalculates when you select a borough or a period. |
| Requests by time of day | A weekday-by-time pivot counts incoming requests in four-hour blocks. Each row begins at the displayed New York local time. |

Use a card's **… → Download results** menu to export filtered data as CSV or XLSX. For team use, create named users in **Admin → People**, assign a viewer group, grant view access to the dashboard's collection, and review that group's database and download permissions. Keep provisioning credentials with the administrator.

## Data and metrics

The source is [NYC Open Data’s 311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/d/erm2-nwe9). The extractor takes records assigned to DOT across the **28 complete calendar days preceding the newest source date**. It skips the newest, potentially partial day. This scope keeps a full refresh practical on a laptop. Counts measure reports submitted to 311; they depend on residents' reporting behavior.

- `staging_311` normalizes IDs, borough names, problem types and local timestamps. The city labels the source field `complaint_type` as “Problem.”
- `fct_requests` retains one request per key with a valid creation time, a known borough and a nonblank problem type. It preserves open requests. Duration uses the source's local wall-clock timestamps, so a closure spanning a daylight-saving transition can differ from absolute elapsed time by one hour.
- `daily_complaints` provides counts, valid closure counts and total closure hours by date, borough and problem type. Divide the sum of hours by the sum of valid closures to recompute a weighted mean.
- `refresh_audit` reports the load time, source and accepted counts, and the first and last accepted dates.

The extractor uses keyset pagination, retries transient HTTP failures, and checks fetched count against the source count. It fails on a source watermark more than 14 days from today. Publication requires a nonempty fact table, unique request IDs and at least 90% of source records accepted. These checks catch typical partial or malformed loads; concurrent upstream edits can still change field values during extraction.

## Operations

GitHub Actions refreshes **Sundays at 04:17 UTC** and supports **Run workflow** on demand. It runs the regression test, downloads live data, builds DuckDB, provisions Metabase, executes every question with and without filters, and renders both dashboard views in Chrome. Successful artifacts are retained for 30 days. A local refresh needs a network connection to NYC Open Data or a supplied CSV.

```sh
python -m unittest discover -s tests -v
python -m scripts.refresh --csv data/raw/nyc_311.csv --database data/trial.duckdb
```

Supply a DOT-only CSV with the columns `unique_key,created_date,closed_date,borough,complaint_type`. A blank closure time is valid. The `WAREHOUSE` environment setting changes the refresh output. Compose expects `data/analytics.duckdb`; place any alternative output there before launching the dashboard. Set `SOCRATA_APP_TOKEN` to use your own NYC Open Data quota. Public extracts work without a token.

To inspect the warehouse with the DuckDB CLI:

```sql
.open data/analytics.duckdb
SELECT * FROM refresh_audit;
SELECT borough, sum(requests) AS requests,
       round(sum(total_resolution_hours) / nullif(sum(closed_with_duration), 0), 1) AS avg_hours
FROM daily_complaints GROUP BY borough ORDER BY requests DESC;
```
