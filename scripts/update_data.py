#!/usr/bin/env python3
"""Collect KOSIS DT_1L9U106, validate it, and publish household health statistics.

Only the Python standard library is required. No key or authenticated URL is saved.
"""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
TABLE_ID = "DT_1L9U106"
SOURCE_URL = f"https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId={TABLE_ID}"
API_BASE = "https://kosis.kr/openapi/"
HEALTH_NAMES = {
    "보건": "보건 전체", "의약품": "의약품", "의료용소모품": "의료용 소모품",
    "보건의료용품및기구": "보건의료용품·기구", "보건의료용품기구": "보건의료용품·기구",
    "외래의료서비스": "외래의료서비스", "치과서비스": "치과서비스",
    "기타의료서비스": "기타의료서비스", "입원서비스": "입원서비스",
}
CONTEXT_NAMES = {x: x for x in ["소득", "가계지출", "소비지출", "처분가능소득", "가구원수", "가구주연령"]}
TOTAL_NAMES = {"전체", "전체평균", "전체가구", "전가구", "총가구", "계", "합계", "총계", "전국"}
MISSING = {"", "-", "—", "…", "...", "x", "X", "*", "..", "null", "None"}


def norm(text):
    return re.sub(r"[^가-힣]", "", str(text))


def number(value):
    text = str(value).strip().replace(",", "")
    if value is None or text in MISSING:
        return None
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"숫자로 해석할 수 없는 원자료 값: {text[:40]}") from exc
    if not math.isfinite(value):
        raise ValueError("원자료에 유한하지 않은 수치가 있습니다.")
    return value


def period_info(row):
    text = str(row.get("PRD_DE", "")).strip()
    # KOSIS quarterly periods use YYYYQQ, not YYYYQ. Never treat 01 as month 1.
    match = re.fullmatch(r"((?:19|20)\d{2})(?:0([1-4])|([1-4]))", text)
    if match:
        year, quarter = int(match[1]), int(match[2] or match[3])
        return f"{year}Q{quarter}", year, quarter
    match = re.fullmatch(r"((?:19|20)\d{2})\s*(?:Q|[-./년]|\s)\s*0?([1-4])(?:\s*/\s*4|\s*분기)?", text, re.I)
    if match:
        return f"{match[1]}Q{match[2]}", int(match[1]), int(match[2])
    raise ValueError(f"분기 형식이 올바르지 않습니다: {text[:30]}")


def redact(message, key):
    for variant in {key, quote(key, safe=""), unquote(key)}:
        if variant:
            message = message.replace(variant, "[REDACTED]")
    return message


class KosisClient:
    def __init__(self, key):
        self.key = unquote(key.strip())
        if not self.key:
            raise RuntimeError("KOSIS_API_KEY가 비어 있습니다. 조직 Actions secret의 이름과 저장소 접근 대상을 확인하세요.")

    def get(self, endpoint, **params):
        params = dict(params, apiKey=self.key, orgId="101", tblId=TABLE_ID, format="json", jsonVD="Y")
        request = Request(API_BASE + endpoint + "?" + urlencode(params), headers={"User-Agent": "MedHealthcare-KOSIS/2.0"})
        for attempt in range(3):
            try:
                with urlopen(request, timeout=90) as response:
                    result = json.loads(response.read().decode("utf-8-sig"))
                break
            except HTTPError as exc:
                if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise RuntimeError(f"KOSIS HTTP 오류 {exc.code}; 인증키·이용 상태를 확인하세요.") from None
            except (URLError, TimeoutError):
                if attempt == 2:
                    raise RuntimeError("KOSIS 연결에 실패했습니다. 잠시 후 Actions를 재실행하세요.") from None
            except (ValueError, UnicodeError):
                raise RuntimeError("KOSIS가 JSON 이외의 응답을 반환했습니다.") from None
            time.sleep(2 ** attempt)
        if isinstance(result, dict) and "err" in result:
            message = redact(str(result.get("errMsg", "알 수 없는 오류")), self.key)
            raise RuntimeError(f"KOSIS 오류 {result['err']}: {message[:300]}")
        if not isinstance(result, list) or not result or not all(isinstance(r, dict) for r in result):
            raise RuntimeError("KOSIS 응답이 비어 있거나 관측값 목록 형식이 아닙니다.")
        if any("err" in r for r in result):
            raise RuntimeError("KOSIS가 관측값 대신 오류 목록을 반환했습니다.")
        return result

    def collect(self):
        metadata = self.get("statisticsData.do", method="getMeta", type="PRD", detail="Y")
        available = set()
        frequency = ""
        for entry in metadata:
            fields = {re.sub(r"[^A-Z]", "", k.upper()): v for k, v in entry.items()}
            if "PRDSE" in fields:
                frequency = str(fields["PRDSE"]).strip().upper()
            if frequency not in {"Q", "분기", "분기별"}:
                continue
            # Some tables return PRD_DE, others return STRT_PRD_DE/END_PRD_DE.
            for name in ("PRDDE", "STRTPRDDE", "STARTPRDDE", "ENDPRDDE"):
                for value in re.findall(r"(?<!\d)((?:19|20)\d{2}0[1-4])(?!\d)", str(fields.get(name, ""))):
                    available.add(value)
                for year, quarter in re.findall(r"(?<!\d)((?:19|20)\d{2})\s*(?:Q|[-./년]|\s)\s*0?([1-4])(?:\s*/\s*4|\s*분기)?(?!\d)", str(fields.get(name, "")), re.I):
                    available.add(f"{year}{int(quarter):02}")
        if not available:
            preview = [{k: str(v)[:120] for k, v in row.items() if "PRD" in k.upper()} for row in metadata[:5]]
            raise RuntimeError("수록정보에서 분기 수록기간을 확인하지 못했습니다. 공개 기간 필드: " + redact(json.dumps(preview, ensure_ascii=False), self.key))
        first, last = min(available), max(available)
        records = []
        for year in range(int(first[:4]), int(last[:4]) + 1):
            start, end = max(first, f"{year}01"), min(last, f"{year}04")
            # Annual batches avoid the single-request cell limit.
            batch = self.get("Param/statisticsParameterData.do", method="getList", itmId="ALL",
                             objL1="ALL", objL2="ALL", prdSe="Q", startPrdDe=start, endPrdDe=end)
            records.extend(batch)
            print(f"KOSIS {start}–{end}: {len(batch):,} observations")
        return records, {"period_response": metadata, "first_requested": first, "last_requested": last}


def series_key(row):
    return (str(row.get("ITM_ID", "")), tuple(str(row.get(f"C{i}", "")) for i in range(1, 9)), str(row.get("UNIT_NM", "")))


def tidy_rows(records):
    rows, seen = [], {}
    for source in records:
        if source.get("TBL_ID") != TABLE_ID or source.get("PRD_SE") not in {"Q", "분기", "분기별"}:
            raise ValueError("통계표 또는 주기가 요청한 DT_1L9U106 분기자료와 다릅니다.")
        if not source.get("ITM_ID") or not source.get("ITM_NM"):
            raise ValueError("항목 코드 또는 항목명이 없는 관측값이 있습니다.")
        if not source.get("C1") or not source.get("C2") or not source.get("C1_NM") or not source.get("C2_NM"):
            raise ValueError("소비구간·가구유형 분류가 누락되었습니다.")
        row = dict(source)
        row["PERIOD"], row["YEAR"], row["QUARTER"] = period_info(row)
        row["VALUE_NUM"] = number(row.get("DT"))
        key = (series_key(row), row["PERIOD"])
        if key in seen:
            if seen[key] != row["VALUE_NUM"]:
                raise ValueError(f"같은 항목·분기에서 상충하는 중복 관측값이 있습니다: {row['PERIOD']}")
            continue
        seen[key] = row["VALUE_NUM"]
        rows.append(row)
    return sorted(rows, key=lambda r: (r["YEAR"], r["QUARTER"], series_key(r)))


def pct(current, previous):
    return (current / previous - 1) * 100 if current is not None and previous not in (None, 0) else None


def ratio(numerator, denominator, scale=100):
    return numerator / denominator * scale if numerator is not None and denominator not in (None, 0) else None


def difference(current, previous):
    return current - previous if current is not None and previous is not None else None


def currency_factor(unit):
    return {"원": 1, "천원": 1000, "만원": 10000}.get(str(unit).strip())


def is_total(dimensions):
    return bool(dimensions) and all(norm(x["name"]) in TOTAL_NAMES for x in dimensions)


def derive(rows):
    groups = {}
    for row in rows:
        groups.setdefault(series_key(row), []).append(row)
    summaries, series, annual_rows, quarterly_rows = [], [], [], []
    for key, observations in sorted(groups.items()):
        first = observations[0]
        sid = hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:16]
        # In this table ITM is the household type, C1 the consumption band,
        # and C2 the household account measure (health, income, etc.).
        dims = [{"level": 1, "code": str(first["C1"]), "name": first["C1_NM"]},
                {"level": 0, "code": str(first["ITM_ID"]), "name": first["ITM_NM"]}]
        dims += [{"level": i, "code": str(first[f"C{i}"]), "name": first.get(f"C{i}_NM", str(first[f"C{i}"]))}
                 for i in range(3, 9) if first.get(f"C{i}")]
        measure = first["C2_NM"]
        category = HEALTH_NAMES.get(norm(measure))
        context = CONTEXT_NAMES.get(norm(measure))
        unit = str(first.get("UNIT_NM", ""))
        factor = currency_factor(unit)
        label = " / ".join([measure, *[d["name"] for d in dims]])
        base = {"id": sid, "item_id": first["C2"], "item": measure, "category": category,
                "context": context, "group_id": "|".join(f"{d['level']}:{d['code']}" for d in dims),
                "group": " / ".join(d["name"] for d in dims), "dimensions": dims, "unit": unit,
                "label": label, "is_overall": is_total(dims), "health_related": category is not None}
        by_period = {r["PERIOD"]: r["VALUE_NUM"] for r in observations}
        values = [v for v in by_period.values() if v is not None]
        if not values:
            continue
        annual = {}
        for year in sorted({r["YEAR"] for r in observations}):
            quarter_map = {r["QUARTER"]: r["VALUE_NUM"] for r in observations if r["YEAR"] == year}
            known = [v for v in quarter_map.values() if v is not None]
            complete = set(quarter_map) == {1, 2, 3, 4} and len(known) == 4
            avg = statistics.mean(known) if known else None
            if complete:
                annual[str(year)] = avg
            annual_rows.append({**{k: base[k] for k in ("id", "label", "unit")}, "year": year,
                                "observed_quarters": len(known), "complete_year": complete,
                                "monthly_average": avg, "annualized_won": avg * factor * 12 if complete and factor else None,
                                "method": "분기 단순평균(가공값)" if complete else "공표 분기 평균(연간 아님)"})
        latest = observations[-1]
        y, q = latest["YEAR"], latest["QUARTER"]
        previous = by_period.get(f"{y-1}Q{q}")
        qprev = by_period.get(f"{y}Q{q-1}" if q > 1 else f"{y-1}Q4")
        complete_years = sorted(annual)
        earliest, lastyear = (complete_years[0], complete_years[-1]) if complete_years else (None, None)
        cagr = None
        if earliest != lastyear and annual[earliest] > 0 and annual[lastyear] >= 0:
            cagr = ((annual[lastyear] / annual[earliest]) ** (1 / (int(lastyear)-int(earliest))) - 1) * 100
        mean = statistics.mean(values)
        summary = {**base, "n": len(values), "missing_n": len(observations)-len(values),
                   "first_period": observations[0]["PERIOD"], "latest_period": latest["PERIOD"],
                   "latest_value": latest["VALUE_NUM"], "latest_won": latest["VALUE_NUM"] * factor if latest["VALUE_NUM"] is not None and factor else None,
                   "yoy_change": difference(latest["VALUE_NUM"], previous), "yoy_pct": pct(latest["VALUE_NUM"], previous),
                   "qoq_pct": pct(latest["VALUE_NUM"], qprev), "mean": mean, "median": statistics.median(values),
                   "min": min(values), "max": max(values),
                   "min_periods": [p for p, v in by_period.items() if v == min(values)],
                   "max_periods": [p for p, v in by_period.items() if v == max(values)],
                   "change_since_first_pct": pct(latest["VALUE_NUM"], observations[0]["VALUE_NUM"]),
                   "stddev": statistics.pstdev(values),
                   "cv_pct": statistics.pstdev(values)/mean*100 if mean else None,
                   "annual_average": annual, "cagr_start": earliest, "cagr_end": lastyear, "cagr_pct": cagr}
        summaries.append(summary)
        points = []
        for row in observations:
            year, quarter, value = row["YEAR"], row["QUARTER"], row["VALUE_NUM"]
            prevyear = by_period.get(f"{year-1}Q{quarter}")
            prevq = by_period.get(f"{year}Q{quarter-1}" if quarter > 1 else f"{year-1}Q4")
            point = {"period": row["PERIOD"], "value": value, "won": value * factor if value is not None and factor else None,
                     "yoy_change": difference(value, prevyear), "yoy_pct": pct(value, prevyear), "qoq_pct": pct(value, prevq)}
            points.append(point)
            quarterly_rows.append({"id": sid, "item": base["item"], "group": base["group"], "unit": unit, **point})
        if category or context:
            series.append({**base, "points": points})
    overall = [s for s in series if s["category"] == "보건 전체" and s["is_overall"]]
    if len(overall) != 1:
        candidates = [{"item": s["item"], "group": s["group"], "dimensions": s["dimensions"]}
                      for s in summaries if "보건" in s["item"]][:8]
        raise ValueError(f"전국 전체가구·전체 소비구간의 보건 합계가 유일하지 않습니다({len(overall)}개). 공개 분류 확인: "
                         + json.dumps(candidates, ensure_ascii=False))
    if any(p["value"] is not None and p["won"] is None for p in overall[0]["points"]):
        raise ValueError("보건 합계의 화폐 단위를 원 단위로 변환할 수 없습니다.")
    found_categories = {s["category"] for s in series if s["group_id"] == overall[0]["group_id"] and s["category"]}
    if set(HEALTH_NAMES.values()) != found_categories:
        missing = sorted(set(HEALTH_NAMES.values()) - found_categories)
        raise ValueError("전국 보건 세부항목이 누락되었습니다: " + ", ".join(missing))
    primary = next(s for s in summaries if s["id"] == overall[0]["id"])
    return summaries, series, annual_rows, quarterly_rows, primary


def build_health_metrics(series):
    by_group = {}
    for entry in series:
        items = by_group.setdefault(entry["group_id"], {})
        semantic_key = entry["category"] or entry["context"]
        if semantic_key in items:
            raise ValueError(f"같은 분류에 항목이 중복 매핑되었습니다: {semantic_key}")
        items[semantic_key] = entry
    result = []
    for group_id, entries in by_group.items():
        health = entries.get("보건 전체")
        if not health:
            continue
        point_maps = {category: {p["period"]: p for p in item["points"]} for category, item in entries.items()}
        for point in health["points"]:
            period, total = point["period"], point["won"]
            def get(name, key="won"):
                return point_maps.get(name, {}).get(period, {}).get(key)
            row = {"period": period, "group_id": group_id, "group": health["group"], "is_overall": health["is_overall"],
                   "health_won": total, "yoy_pct": point["yoy_pct"], "qoq_pct": point["qoq_pct"],
                   "share_consumption_pct": ratio(total, get("소비지출")),
                   "share_expenditure_pct": ratio(total, get("가계지출")),
                   "share_income_pct": ratio(total, get("소득")),
                   "share_disposable_income_pct": ratio(total, get("처분가능소득")),
                   "per_member_won": ratio(total, get("가구원수", "value"), 1),
                   "annualized_won": total * 12 if total is not None else None}
            components = []
            for category in dict.fromkeys(HEALTH_NAMES.values()):
                if category == "보건 전체":
                    continue
                component = point_maps.get(category, {}).get(period, {})
                value, change = component.get("won"), component.get("yoy_change")
                factor = currency_factor(entries[category]["unit"]) if category in entries else None
                prev_total = total / (1 + point["yoy_pct"] / 100) if total is not None and point["yoy_pct"] is not None and point["yoy_pct"] != -100 else None
                components.append({"category": category, "won": value, "share_health_pct": ratio(value, total),
                                   "yoy_pct": component.get("yoy_pct"),
                                   "contribution_yoy_pp": ratio(change * factor if change is not None and factor else None, prev_total)})
            row["components"] = components
            known = [c["won"] for c in components if c["won"] is not None]
            row["component_residual_won"] = total - sum(known) if len(known) == 7 and total is not None else None
            result.append(row)
    return result


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (dict, list)) else v for k, v in row.items()})


def save(records, source_meta=None, root=ROOT):
    rows = tidy_rows(records)
    # Preserve a valid public API snapshot even if a later calculation fails.
    for year in sorted({r["YEAR"] for r in rows}):
        write_json(root / "data" / "raw" / f"quarterly-{year}.json", [r for r in records if period_info(r)[1] == year])
    if source_meta:
        write_json(root / "data" / "source_periods.json", source_meta)
    summaries, series, annual, quarterly, primary = derive(rows)
    periods = sorted({r["PERIOD"] for r in rows})
    expected = set()
    if source_meta:
        start, end = source_meta["first_requested"], source_meta["last_requested"]
        expected = {f"{y}Q{q}" for y in range(int(start[:4]), int(end[:4])+1) for q in range(1, 5)
                    if start <= f"{y}{q:02}" <= end}
        if set(periods) != expected:
            raise ValueError("수집 분기와 KOSIS 수록기간이 일치하지 않습니다. 일부 누락된 데이터로 게시하지 않습니다.")
    main_series = next(s for s in series if s["id"] == primary["id"])
    if {p["period"] for p in main_series["points"]} != set(periods):
        raise ValueError("전국 보건 합계 시계열에 누락된 분기가 있습니다.")
    if primary["latest_period"] != periods[-1] or primary["latest_value"] is None:
        raise ValueError("최신 분기의 전국 보건 합계를 확인할 수 없습니다.")
    metadata = {"table_id": TABLE_ID, "table_name": rows[0].get("TBL_NM", "가계동향조사"), "source_url": SOURCE_URL,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "first_period": periods[0], "latest_period": periods[-1],
                "period_count": len(periods), "observation_count": len(rows), "series_count": len(summaries),
                "health_observation_count": sum(norm(r["C2_NM"]) in HEALTH_NAMES for r in rows),
                "frequency": "Q", "verified_live_api": source_meta is not None,
                "annual_method": "4개 분기 모두 수치가 있는 해의 분기 단순평균(가공값). KOSIS 공식 연간 추정치와 다를 수 있음.",
                "per_member_method": "가구당 평균 보건지출 ÷ 평균 가구원수(평균의 비율)",
                "statistic_note": "평균·중앙값·표준편차는 분기별 집계수치의 통계량이며 가구 미시자료 분포 통계가 아닙니다."}
    health_metrics = build_health_metrics(series)
    # Build into a temporary directory. No partial run can replace the published data.
    with tempfile.TemporaryDirectory(prefix="kosis-build-") as temp:
        stage = Path(temp)
        data = stage / "data"
        write_csv(data / "kosis_all_observations.csv", rows)
        write_csv(data / "kosis_health_observations.csv", [r for r in rows if norm(r["C2_NM"]) in HEALTH_NAMES])
        write_csv(data / "derived_metrics.csv", summaries)
        write_csv(data / "annual_summary.csv", annual)
        write_csv(data / "quarterly_metrics.csv", quarterly)
        write_csv(data / "health_burden.csv", [{k: v for k, v in m.items() if k != "components"} for m in health_metrics])
        write_json(data / "metadata.json", metadata)
        write_json(data / "source_periods.json", source_meta)
        payload = {"metadata": metadata, "primary": primary, "series": series,
                   "metrics": summaries, "health_metrics": health_metrics, "annual": annual}
        write_json(stage / "data.json", payload)
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "data").mkdir(parents=True, exist_ok=True)
        shutil.copytree(data, root / "data", dirs_exist_ok=True)
        for file in data.glob("*"):
            if file.is_file():
                shutil.copy2(file, root / "docs" / "data" / file.name)
        shutil.copy2(stage / "data.json", root / "docs" / "data.json")
    return metadata


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, help="이미 수집한 KOSIS JSON으로 계산 재실행(API 검증은 하지 않음)")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.input:
        records, source_meta = json.loads(args.input.read_text(encoding="utf-8-sig")), None
    else:
        records, source_meta = KosisClient(os.environ.get("KOSIS_API_KEY", "")).collect()
    meta = save(records, source_meta, args.output_root)
    print(f"Saved {meta['observation_count']:,} observations, {meta['first_period']}–{meta['latest_period']}")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as stream:
            stream.write(f"### KOSIS collection succeeded\n\n- Table: {TABLE_ID}\n- Period: {meta['first_period']}–{meta['latest_period']}\n- Observations: {meta['observation_count']:,}\n- API credential accepted: {meta['verified_live_api']}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR: " + redact(str(exc), os.environ.get("KOSIS_API_KEY", "")), file=sys.stderr)
        sys.exit(1)
