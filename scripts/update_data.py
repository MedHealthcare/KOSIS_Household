#!/usr/bin/env python3
"""Fetch the complete available KOSIS DT_1L9U106 series and build dashboard assets."""
import csv
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
import re
import statistics
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DOCS = ROOT / "docs"
TABLE_ID = "DT_1L9U106"
API_URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"


def get_api_key():
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    if not key:
        raise RuntimeError("KOSIS_API_KEY is empty or unavailable to this repository. Check the organization secret name and repository access.")
    return key


def fetch():
    params = {
        "method": "getList", "apiKey": get_api_key(), "format": "json", "jsonVD": "Y",
        "orgId": "101", "tblId": TABLE_ID, "itmId": "ALL", "objL1": "ALL", "objL2": "ALL",
        "prdSe": "Q", "newEstPrdCnt": "100",
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "MedHealthcare-KOSIS-Household/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        payload = response.read()
    try:
        result = json.loads(payload.decode("utf-8-sig"))
    except Exception as exc:
        raise RuntimeError(f"KOSIS returned a non-JSON response ({exc}).") from exc
    if isinstance(result, dict) and any(k.lower() in {"err", "error", "err_msg", "errmsg"} for k in result):
        raise RuntimeError("KOSIS API returned an error: " + json.dumps(result, ensure_ascii=False)[:1000])
    if not isinstance(result, list):
        raise RuntimeError("Unexpected KOSIS response shape: " + json.dumps(result, ensure_ascii=False)[:1000])
    if not result:
        raise RuntimeError("KOSIS returned no observations. Verify API access and table parameters.")
    return result


def tidy_rows(records):
    # Preserve every returned dimension so later analysis can use every available cut.
    out = []
    for source in records:
        row = {str(k): v for k, v in source.items()}
        value = row.get("DT")
        try:
            row["VALUE_NUM"] = float(str(value).replace(",", "")) if value not in (None, "", "-") else None
        except ValueError:
            row["VALUE_NUM"] = None
        out.append(row)
    return out


def period_info(row):
    for key in ("PRD_DE", "PRD_NM"):
        text = str(row.get(key, ""))
        match = re.search(r"(20\d{2})\D*([1-4])(?:\D|$)", text)
        if match:
            return f"{match.group(1)}Q{match.group(2)}", int(match.group(1)), int(match.group(2))
        digits = re.sub(r"\D", "", text)
        if len(digits) == 5 and digits.startswith("20") and digits[4] in "1234":
            return f"{digits[:4]}Q{digits[4]}", int(digits[:4]), int(digits[4])
    return str(row.get("PRD_DE", "")), None, None


def derive(rows):
    # One series is an item crossed with every classification dimension.
    excluded = {"PRD_DE", "PRD_NM", "PRD_SE", "DT", "VALUE_NUM", "LST_CHN_DE"}
    groups = {}
    for row in rows:
        dimensions = tuple((key, str(row.get(key, ""))) for key in row if key not in excluded and (key in ("ITM_ID", "ITM_NM") or re.fullmatch(r"C[1-8](?:_NM)?", key)))
        groups.setdefault(dimensions, []).append(row)
    metrics = []
    for dimensions, observations in groups.items():
        series = []
        for row in observations:
            p, year, quarter = period_info(row)
            value = row.get("VALUE_NUM")
            if year is not None and quarter is not None and value is not None:
                series.append({"period": p, "year": year, "quarter": quarter, "value": value})
        if not series:
            continue
        series.sort(key=lambda x: (x["year"], x["quarter"]))
        vals = [x["value"] for x in series]
        by_period = {x["period"]: x["value"] for x in series}
        latest = series[-1]
        yoy = by_period.get(f"{latest['year']-1}Q{latest['quarter']}")
        annual = {}
        for year in sorted({x["year"] for x in series}):
            y = [x["value"] for x in series if x["year"] == year]
            if len(y) == 4:
                annual[str(year)] = sum(y) / 4
        labels = dict(dimensions)
        names = [str(labels.get("ITM_NM", ""))] + [str(labels.get(f"C{i}_NM", "")) for i in range(1, 9)]
        health = any(re.search(r"보건|의료", name) for name in names)
        std = statistics.pstdev(vals) if len(vals) > 1 else 0
        metrics.append({
            "item_id": labels.get("ITM_ID", ""), "item": labels.get("ITM_NM", ""),
            "classes": [labels.get(f"C{i}_NM", "") for i in range(1, 9) if labels.get(f"C{i}_NM", "")],
            "label": " / ".join(x for x in names if x), "health_related": health,
            "n": len(vals), "first_period": series[0]["period"], "first_value": vals[0],
            "latest_period": latest["period"], "latest_value": latest["value"],
            "yoy_value": yoy, "yoy_change": latest["value"] - yoy if yoy is not None else None,
            "yoy_pct": (latest["value"] / yoy - 1) * 100 if yoy not in (None, 0) else None,
            "mean": statistics.mean(vals), "median": statistics.median(vals), "min": min(vals),
            "min_period": next(x["period"] for x in series if x["value"] == min(vals)),
            "max": max(vals), "max_period": next(x["period"] for x in series if x["value"] == max(vals)),
            "stddev": std, "cv_pct": (std / statistics.mean(vals) * 100) if statistics.mean(vals) else None,
            "annual_average": annual,
            "change_2019_2025": annual["2025"] - annual["2019"] if "2019" in annual and "2025" in annual else None,
            "cagr_2019_2025_pct": ((annual["2025"] / annual["2019"]) ** (1/6) - 1) * 100 if annual.get("2019", 0) > 0 and annual.get("2025", 0) > 0 else None,
        })
    return metrics


def save(records):
    DATA.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    (DATA / "kosis_raw.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = tidy_rows(records)
    fields = list(dict.fromkeys(k for row in rows for k in row.keys()))
    with (DATA / "kosis_all_observations.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    health_rows = []
    for row in rows:
        labels = " ".join(str(row.get(k, "")) for k in ("ITM_NM", *[f"C{i}_NM" for i in range(1, 9)]))
        if "보건" in labels or "의료" in labels:
            health_rows.append(row)
    with (DATA / "kosis_health_observations.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(health_rows)
    metrics = derive(rows)
    metric_fields = ["item_id", "item", "classes", "label", "health_related", "n", "first_period", "first_value", "latest_period", "latest_value", "yoy_value", "yoy_change", "yoy_pct", "mean", "median", "min", "min_period", "max", "max_period", "stddev", "cv_pct", "annual_average", "change_2019_2025", "cagr_2019_2025_pct"]
    with (DATA / "derived_metrics.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=metric_fields, extrasaction="ignore")
        writer.writeheader()
        for metric in metrics:
            item = dict(metric)
            item["classes"] = " | ".join(item["classes"])
            item["annual_average"] = json.dumps(item["annual_average"], ensure_ascii=False)
            writer.writerow(item)
    periods = sorted({period_info(r)[0] for r in rows if period_info(r)[1] is not None})
    metadata = {
        "source": "통계청·국가데이터처 KOSIS 가계동향조사",
        "table_id": TABLE_ID,
        "table_name": "소비구간별 가구당 월평균 가계수지(전국, 1인이상, 명목)",
        "frequency": "분기", "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "observation_count": len(rows), "health_observation_count": len(health_rows),
        "series_count": len(metrics), "health_series_count": sum(x["health_related"] for x in metrics),
        "first_period": periods[0] if periods else None, "latest_period": periods[-1] if periods else None,
        "period_count": len(periods),
        "note": "KOSIS API에서 반환된 모든 항목·분류 차원을 보존. 통계량은 각 항목·분류 시계열별 분기 관측치로 계산. 연간 평균은 4개 분기가 모두 있는 해만 산출."
    }
    health_metrics = [m for m in metrics if m["health_related"]]
    def overall_rank(m):
        labels = " ".join(m["classes"])
        return (0 if "전체" in labels else 1, 0 if "전국" in labels else 1, m["label"])
    latest_health = sorted([m for m in health_metrics if m["latest_period"] == metadata["latest_period"]], key=overall_rank)
    analysis = {"metrics": metrics, "latest_health": latest_health[:30], "latest_all_health": latest_health[0] if latest_health else None}
    (DATA / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    (DOCS / "data.json").write_text(json.dumps({"metadata": metadata, "analysis": analysis, "rows": rows}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    deploy_data = DOCS / "data"
    deploy_data.mkdir(exist_ok=True)
    for name in ("kosis_all_observations.csv", "kosis_health_observations.csv", "kosis_raw.json", "derived_metrics.csv", "analysis.json", "metadata.json"):
        shutil.copy2(DATA / name, deploy_data / name)


def main():
    records = fetch()
    save(records)
    print(f"Saved {len(records)} KOSIS observations; period {records[0].get('PRD_DE','?')} to {records[-1].get('PRD_DE','?')}")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
