"""Provision the four saved questions and link their native field filters."""

import os
import time

import requests
from dotenv import load_dotenv

load_dotenv()
BASE = os.getenv("MB_URL", "http://localhost:3000").rstrip("/")
TITLE = "NYC 311 · Street operations"
WHERE = " FROM fct_requests WHERE TRUE [[AND {{period}}]] [[AND {{borough}}]] "
PARAMS = [
    {
        "id": "period",
        "type": "date/all-options",
        "name": "Request date",
        "slug": "period",
    },
    {"id": "borough", "type": "string/=", "name": "Borough", "slug": "borough"},
]
CHARTS = [
    (
        "Weekly request volume",
        "line",
        "SELECT date_trunc('week', request_date) AS week, count(*) AS requests"
        + WHERE
        + "GROUP BY 1 ORDER BY 1",
        {"graph.dimensions": ["week"], "graph.metrics": ["requests"]},
        (0, 0, 16, 5),
    ),
    (
        "Average hours to close",
        "scalar",
        "SELECT round(avg(resolution_hours), 1) AS hours" + WHERE,
        {},
        (16, 0, 8, 5),
    ),
    (
        "Top five problems by borough",
        "bar",
        "WITH counts AS (SELECT borough, complaint_type, count(*) AS requests"
        + WHERE
        + "GROUP BY 1, 2), top_types AS (SELECT complaint_type FROM counts GROUP BY 1 "
        "ORDER BY sum(requests) DESC, complaint_type LIMIT 5) SELECT borough, complaint_type, requests "
        "FROM counts JOIN top_types USING (complaint_type) ORDER BY borough, requests DESC",
        {
            "graph.dimensions": ["borough", "complaint_type"],
            "graph.metrics": ["requests"],
            "stackable.stack_type": "stacked",
        },
        (0, 5, 12, 7),
    ),
    (
        "Requests by time of day",
        "table",
        "SELECT lpad((floor(hour(opened_at)/4)::int*4)::varchar,2,'0') || ':00' AS block_start, "
        + ", ".join(
            f'count(*) FILTER (WHERE isodow(opened_at) = {n}) AS "{label}"'
            for n, label in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), 1)
        )
        + WHERE
        + "GROUP BY 1 ORDER BY 1",
        {},
        (12, 5, 12, 7),
    ),
]


def provision():
    client = requests.Session()

    def api(method, path, body=None):
        response = client.request(method, BASE + "/api/" + path, json=body, timeout=120)
        if not response.ok:
            raise RuntimeError(
                f"{method} {path}: {response.status_code} {response.text[:1200]}"
            )
        return response.json() if response.content else None

    for _ in range(150):
        try:
            if api("GET", "health")["status"] == "ok":
                break
        except (requests.RequestException, RuntimeError):
            pass
        time.sleep(2)
    else:
        raise RuntimeError("Metabase startup timed out")
    email, password = os.environ["MB_EMAIL"], os.environ["MB_PASSWORD"]
    token = api("GET", "session/properties").get("setup-token")
    if token:
        api(
            "POST",
            "setup",
            {
                "token": token,
                "user": {
                    "email": email,
                    "password": password,
                    "first_name": "Operations",
                    "last_name": "Admin",
                    "site_name": TITLE,
                },
                "prefs": {"site_name": TITLE, "allow_tracking": False},
            },
        )
    session = api("POST", "session", {"username": email, "password": password})["id"]
    client.headers["X-Metabase-Session"] = session
    db = next(
        (d for d in api("GET", "database")["data"] if d["name"] == "NYC 311"), None
    )
    if not db:
        db = api(
            "POST",
            "database",
            {
                "name": "NYC 311",
                "engine": "duckdb",
                "details": {
                    "database_file": "/warehouse/analytics.duckdb",
                    "read_only": True,
                },
            },
        )
    for _ in range(45):
        tables = api("GET", f"database/{db['id']}/metadata")["tables"]
        table = next((t for t in tables if t["name"] == "fct_requests"), None)
        if table and table.get("fields"):
            break
        time.sleep(2)
    else:
        raise RuntimeError("Fact table missing after metadata sync")
    fields = {field["name"]: field["id"] for field in table["fields"]}
    tags = {}
    for p, column in zip(PARAMS, ["request_date", "borough"]):
        key = p["id"]
        tags[key] = {
            "id": key,
            "name": key,
            "display-name": p["name"],
            "type": "dimension",
            "dimension": ["field", fields[column], None],
            "widget-type": p["type"],
        }
    results = api("GET", "search?q=Street%20operations&models=dashboard")["data"]
    dash = next((d for d in results if d["name"] == TITLE), None)
    if not dash:
        dash = api("POST", "dashboard", {"name": TITLE, "parameters": PARAMS})
    path = f"dashboard/{dash['id']}"
    old = api("GET", path)["dashcards"]
    layout = []
    for i, (name, display, sql, settings, box) in enumerate(CHARTS, 1):
        existing = next((d for d in old if d.get("card", {}).get("name") == name), None)
        body = {
            "name": name,
            "display": display,
            "dataset_query": {
                "type": "native",
                "database": db["id"],
                "native": {"query": sql, "template-tags": tags},
            },
            "visualization_settings": settings,
        }
        card = (
            api("PUT", f"card/{existing['card_id']}", body)
            if existing
            else api("POST", "card", body)
        )
        col, row, width, height = box
        mappings = [
            {
                "parameter_id": p["id"],
                "card_id": card["id"],
                "target": ["dimension", ["template-tag", p["id"]]],
            }
            for p in PARAMS
        ]
        layout.append(
            {
                "id": existing["id"] if existing else -i,
                "card_id": card["id"],
                "col": col,
                "row": row,
                "size_x": width,
                "size_y": height,
                "parameter_mappings": mappings,
                "visualization_settings": {},
            }
        )
    api("PUT", path, {"width": "full", "parameters": PARAMS, "dashcards": layout})
    return dash["id"], session, api


if __name__ == "__main__":
    dash_id, _, _ = provision()
    print(f"{BASE}/dashboard/{dash_id}")
