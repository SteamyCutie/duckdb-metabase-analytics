"""Execute each question with both filters and capture the rendered dashboard."""

from pathlib import Path

from playwright.sync_api import sync_playwright
from dashboard.provision import BASE, CHARTS, provision


def main():
    dash, session, api = provision()
    cards = api("GET", f"dashboard/{dash}")["dashcards"]
    assert len(cards) == len(CHARTS)
    for card in cards:
        for params in (
            [],
            [
                {
                    "id": "borough",
                    "type": "string/=",
                    "target": ["dimension", ["template-tag", "borough"]],
                    "value": ["QUEENS"],
                },
                {
                    "id": "period",
                    "type": "date/relative",
                    "target": ["dimension", ["template-tag", "period"]],
                    "value": "past30days",
                },
            ],
        ):
            result = api(
                "POST", f"card/{card['card_id']}/query", {"parameters": params}
            )
            assert result["status"] == "completed" and result["data"]["rows"], (
                card["card"]["name"],
                result.get("error"),
            )
    out = Path("dashboard/screenshots")
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--no-sandbox"])
        page = browser.new_page(
            viewport={"width": 1560, "height": 1000}, device_scale_factor=1
        )
        page.context.add_cookies(
            [{"name": "metabase.SESSION", "value": session, "url": BASE}]
        )
        for name, suffix in [("overview", ""), ("queens", "?borough=QUEENS")]:
            page.goto(f"{BASE}/dashboard/{dash}{suffix}#fullscreen")
            for title, *_ in CHARTS:
                page.get_by_text(title, exact=True).last.wait_for(timeout=90000)
            page.wait_for_function(
                """() => [...document.querySelectorAll('[data-testid="dashcard"]')].filter(
              c => [...c.querySelectorAll('svg,canvas')].some(el=>el.getBoundingClientRect().width>120)
            ).length >= 2""",
                timeout=90000,
            )
            page.get_by_text("00:00", exact=True).last.wait_for(timeout=60000)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)
        browser.close()


if __name__ == "__main__":
    main()
