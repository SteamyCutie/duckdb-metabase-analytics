"""Build a validated replacement warehouse from NYC Open Data or a supplied CSV."""

import argparse
import csv
import os
import shutil
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import requests
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
COLUMNS = "unique_key created_date closed_date borough complaint_type".split()
MODELS = Path(__file__).resolve().parents[1] / "sql/models.sql"


def fetch(path):
    with requests.Session() as client:
        client.mount(
            "https://",
            HTTPAdapter(
                max_retries=Retry(
                    total=4,
                    backoff_factor=1,
                    status_forcelist=(429, 500, 502, 503, 504),
                )
            ),
        )
        if os.getenv("SOCRATA_APP_TOKEN"):
            client.headers["X-App-Token"] = os.environ["SOCRATA_APP_TOKEN"]

        def query(**fields):
            response = client.get(
                URL, params={"$" + k: v for k, v in fields.items()}, timeout=(10, 90)
            )
            response.raise_for_status()
            return response.json()

        end = date.fromisoformat(
            query(select="max(created_date) as newest")[0]["newest"][:10]
        )
        if abs((date.today() - end).days) > 14:
            raise ValueError(f"Unexpected source watermark {end}")
        start = end - timedelta(days=28)
        window = f"agency='DOT' AND created_date >= '{start}T00:00:00' AND created_date < '{end}T00:00:00'"
        count = int(query(select="count(*) as n", where=window)[0]["n"])
        print(f"NYC DOT requests in [{start}, {end}): {count}", flush=True)
        written = 0
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            cursor = ""
            while True:
                clause = window + (f" AND unique_key > '{cursor}'" if cursor else "")
                page = query(
                    select=",".join(COLUMNS),
                    where=clause,
                    order="unique_key",
                    limit=10000,
                )
                writer.writerows(page)
                written += len(page)
                if len(page) < 10000:
                    break
                last = page[-1]["unique_key"]
                if not last.isdigit() or last <= cursor:
                    raise ValueError("Invalid pagination cursor")
                cursor = last
        if written != count:
            raise ValueError("Source changed during extraction; retry refresh")


def build(source, dbfile):
    with duckdb.connect(str(dbfile)) as db:
        db.read_csv(str(source), header=True, all_varchar=True).create_view("raw_input")
        db.execute(MODELS.read_text())
        raw, valid, ids = db.execute("""SELECT (SELECT count(*) FROM staging_311),
            count(*), count(distinct request_id) FROM fct_requests""").fetchone()
        if not valid or ids != valid or valid < 0.9 * raw:
            raise ValueError(
                f"Quality check failed: raw={raw}, valid={valid}, distinct={ids}"
            )
        db.execute(
            """CREATE TABLE refresh_audit AS SELECT current_timestamp AS refreshed_at,
                      ? AS source_rows, ? AS accepted_rows, min(request_date) AS first_day,
                      max(request_date) AS last_day FROM fct_requests""",
            [raw, valid],
        )
        print(
            f"Accepted {valid:,} / {raw:,} requests; excluded {raw - valid:,}",
            flush=True,
        )


def refresh(target, csv_file=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as directory:
        work = Path(directory)
        source = csv_file or work / "nyc_311.csv"
        if not csv_file:
            fetch(source)
        new = work / "new.duckdb"
        build(source, new)
        if target.exists():
            shutil.copy2(target, work / "backup")
            os.replace(work / "backup", target.with_suffix(".duckdb.bak"))
        os.replace(new, target)


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--csv",
        type=Path,
        help="Use an existing DOT extract with the documented columns",
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("WAREHOUSE", "data/analytics.duckdb")),
    )
    args = parser.parse_args()
    refresh(args.database, args.csv)
