#!/usr/bin/env python3
"""Verify the published Pages response and render it when Chrome is available."""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.request import urlopen


class DashboardParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.app_visible = False
        self.in_kpis = False
        self.kpi_text = []
        self.analysis_depth = 0
        self.analysis_cards = 0
        self.analysis_text = []
        self.analysis_period = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id") == "app":
            self.app_visible = "hidden" not in attrs
        if attrs.get("id") == "kpis":
            self.in_kpis = True
        if attrs.get("id") == "basicAnalysis":
            self.analysis_depth = 1
            self.analysis_period = attrs.get("data-period")
        elif self.analysis_depth and tag == "div":
            self.analysis_depth += 1
        if self.analysis_depth and "analysis-card" in attrs.get("class", "").split():
            self.analysis_cards += 1

    def handle_endtag(self, tag):
        if self.in_kpis and tag == "section":
            self.in_kpis = False
        if self.analysis_depth and tag == "div":
            self.analysis_depth -= 1

    def handle_data(self, text):
        if self.in_kpis:
            self.kpi_text.append(text)
        if self.analysis_depth:
            self.analysis_text.append(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--screenshot", default="/tmp/dashboard-preview.png")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    last_error = None
    for attempt in range(12):
        try:
            with urlopen(base + "data.json?run=" + os.environ.get("GITHUB_RUN_ID", "manual"), timeout=30) as response:
                payload = json.load(response)
            primary, meta = payload["primary"], payload["metadata"]
            assert primary["is_overall"] and primary["category"] == "보건 전체"
            assert primary["latest_won"] is not None and meta["verified_live_api"]
            for asset in ("", "analysis.js", "dashboard.js", "dashboard.css", "data/kosis_health_observations.csv"):
                with urlopen(base + asset, timeout=30) as response:
                    assert response.status == 200 and response.read(1)
            break
        except Exception as exc:
            last_error = exc
            if attempt == 11:
                raise RuntimeError(f"Pages response verification failed: {last_error}") from None
            time.sleep(5)
    print(f"LIVE_HTTP_OK: {base} {meta['first_period']}–{meta['latest_period']}; latest health={primary['latest_won']:,.0f} won")
    chrome = next((shutil.which(name) for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(name)), None)
    if chrome:
        flags = [chrome, "--headless", "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--no-first-run",
                 "--virtual-time-budget=15000", "--window-size=1365,1000", "--hide-scrollbars"]
        result = subprocess.run(flags + ["--dump-dom", base], capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise RuntimeError("Chrome could not render the published dashboard.")
        dom = DashboardParser()
        dom.feed(result.stdout)
        expected = f"{primary['latest_won']:,.0f}원"
        assert dom.app_visible and expected in "".join(dom.kpi_text), "Rendered KPI does not match the KOSIS data."
        assert "KOSIS API 수집 확인" in result.stdout, "Dashboard reports an error after rendering."
        analysis_text = "".join(dom.analysis_text)
        assert dom.analysis_cards == 6 and dom.analysis_period == meta["latest_period"], "Basic analysis did not render six current-period comparisons."
        assert expected in analysis_text and "NaN" not in analysis_text and "undefined" not in analysis_text, "Basic analysis contains an invalid amount."
        subprocess.run(flags + ["--screenshot=" + str(Path(args.screenshot).resolve()), base], capture_output=True, timeout=60, check=True)
        print("LIVE_BROWSER_OK: JavaScript rendered the expected national health KPI")
        print("LIVE_ANALYSIS_OK: six analysis cards rendered for the current period with the expected national amount")
    else:
        print("LIVE_BROWSER_SKIPPED: Chrome unavailable; HTTP and data checks passed")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(f"\n### Published site verified\n\n- URL: {base}\n- Period: {meta['first_period']}–{meta['latest_period']}\n- National monthly health spending: {primary['latest_won']:,.0f} won\n- HTTP and data checks: passed\n- Browser render: {'passed' if chrome else 'not available'}\n")


if __name__ == "__main__":
    main()
