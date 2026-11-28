"""Regression tests use synthetic values only; they are never production data."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("update_data", Path(__file__).resolve().parents[1] / "scripts/update_data.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def fixture():
    items = [
        ("N", "06. 보건", 100, "원"), ("N1", "의약품", 20, "원"),
        ("T112", "의료용 소모품", 5, "원"), ("T113", "보건의료용품 및 기구", 5, "원"),
        ("T114", "외래의료서비스", 30, "원"), ("T115", "치과서비스", 10, "원"),
        ("T116", "기타의료서비스", 5, "원"), ("T117", "입원서비스", 25, "원"),
        ("T100", "소비지출", 1000, "원"), ("T101", "소득", 2000, "원"),
        ("T102", "가구원수", 2, "명"),
    ]
    rows = []
    for year in (2019, 2020):
        for q in (1, 2, 3, 4):
            for group, name in (("Q0", "전체 평균"), ("Q1", "100만원 미만")):
                for iid, item, value, unit in items:
                    scale = 1.1 if year == 2020 and unit == "원" else 1
                    rows.append({"ORG_ID": "101", "TBL_ID": app.TABLE_ID, "TBL_NM": "SYNTHETIC TEST ONLY",
                                 "ITM_ID": "T110", "ITM_NM": "전체가구", "C1": group, "C1_NM": name,
                                 "C2": iid, "C2_NM": item, "UNIT_NM": unit,
                                 "PRD_SE": "Q", "PRD_DE": f"{year}{q:02}", "DT": str(value*scale)})
    return rows


class PipelineTests(unittest.TestCase):
    def test_kosis_official_quarter_format(self):
        for text in ("201901", "20191", "2019Q1", "2019-01", "2019 1/4", "2019.1/4"):
            self.assertEqual(app.period_info({"PRD_DE": text}), ("2019Q1", 2019, 1))
        with self.assertRaises(ValueError):
            app.period_info({"PRD_DE": "201905"})

    def test_missing_is_not_zero(self):
        self.assertIsNone(app.number("-"))
        self.assertIsNone(app.number(None))
        self.assertEqual(app.number("0"), 0)
        self.assertEqual(app.number("1,234"), 1234)

    def test_overall_and_medicine_are_explicit(self):
        summaries, series, annual, points, primary = app.derive(app.tidy_rows(fixture()))
        self.assertEqual(primary["category"], "보건 전체")
        self.assertTrue(primary["is_overall"])
        self.assertEqual(len([s for s in series if s["health_related"]]), 16)
        self.assertIn("의약품", {s["category"] for s in series})

    def test_rates_annualization_and_components(self):
        summaries, series, annual, points, primary = app.derive(app.tidy_rows(fixture()))
        self.assertAlmostEqual(primary["latest_value"], 110)
        self.assertAlmostEqual(primary["yoy_pct"], 10)
        self.assertEqual(primary["annual_average"]["2019"], 100)
        self.assertAlmostEqual(primary["cagr_pct"], 10)
        latest = next(r for r in app.build_health_metrics(series) if r["is_overall"] and r["period"] == "2020Q4")
        self.assertAlmostEqual(latest["share_consumption_pct"], 10)
        self.assertAlmostEqual(latest["per_member_won"], 55)
        self.assertAlmostEqual(latest["annualized_won"], 1320)
        self.assertAlmostEqual(sum(r["share_health_pct"] for r in latest["components"]), 100)
        self.assertAlmostEqual(sum(r["contribution_yoy_pp"] for r in latest["components"]), 10)
        self.assertAlmostEqual(latest["component_residual_won"], 0)

    def test_partial_year_never_becomes_complete(self):
        rows = [r for r in fixture() if r["PRD_DE"] != "202004"]
        _, _, annual, _, primary = app.derive(app.tidy_rows(rows))
        self.assertNotIn("2020", primary["annual_average"])
        latest = next(r for r in annual if r["id"] == primary["id"] and r["year"] == 2020)
        self.assertFalse(latest["complete_year"])
        self.assertIsNone(latest["annualized_won"])

    def test_zero_denominator(self):
        self.assertIsNone(app.pct(10, 0))
        self.assertIsNone(app.ratio(1, 0))
        self.assertEqual(app.ratio(0, 5), 0)

    def test_duplicate_identity_ignores_json_field_order(self):
        rows = fixture()
        rows.append(dict(reversed(list(rows[0].items()))))
        self.assertEqual(len(app.tidy_rows(rows)), len(fixture()))
        rows[-1]["DT"] = "999"
        with self.assertRaisesRegex(ValueError, "중복"):
            app.tidy_rows(rows)

    def test_units_are_converted_before_ratios(self):
        rows = fixture()
        for row in rows:
            if row["UNIT_NM"] == "원":
                row["UNIT_NM"] = "천원"
        _, series, _, _, primary = app.derive(app.tidy_rows(rows))
        self.assertAlmostEqual(primary["latest_won"], 110000)
        latest = next(r for r in app.build_health_metrics(series) if r["is_overall"] and r["period"] == "2020Q4")
        self.assertAlmostEqual(latest["share_consumption_pct"], 10)

    def test_missing_overall_fails_instead_of_choosing_first_item(self):
        rows = [r for r in fixture() if r["C2"] != "N"]
        with self.assertRaisesRegex(ValueError, "유일"):
            app.derive(app.tidy_rows(rows))

    def test_missing_health_detail_is_not_silently_omitted(self):
        rows = [r for r in fixture() if r["C2"] != "N1"]
        with self.assertRaisesRegex(ValueError, "의약품"):
            app.derive(app.tidy_rows(rows))

    def test_actual_table_axes_are_preserved(self):
        _, _, _, _, primary = app.derive(app.tidy_rows(fixture()))
        self.assertEqual(primary["item_id"], "N")
        self.assertEqual(primary["item"], "06. 보건")
        self.assertEqual(primary["group_id"], "1:Q0|0:T110")

    def test_metadata_chunks_all_available_years(self):
        client = app.KosisClient("synthetic-test-key")
        periods = [{"PRD_SE": "Q", "PRD_DE": f"{year}{q:02}"} for year in (2019, 2020) for q in (1, 2, 3, 4)]
        with patch.object(client, "get", side_effect=[periods, fixture()[:88], fixture()[88:]]) as mocked:
            records, source = client.collect()
            self.assertEqual(source["first_requested"], "201901")
            self.assertEqual(source["last_requested"], "202004")
            self.assertEqual(mocked.call_count, 3)
            self.assertEqual(mocked.call_args_list[1].kwargs["startPrdDe"], "201901")
            self.assertEqual(len(records), len(fixture()))

    def test_metadata_start_and_end_period_fields(self):
        client = app.KosisClient("synthetic-test-key")
        metadata = [{"PRD_SE": "Q", "STRT_PRD_DE": "201901", "END_PRD_DE": "202004"}]
        with patch.object(client, "get", side_effect=[metadata, fixture()[:88], fixture()[88:]]):
            records, source = client.collect()
            self.assertEqual(source["first_requested"], "201901")
            self.assertEqual(source["last_requested"], "202004")

    def test_live_metadata_separate_frequency_header_and_human_periods(self):
        client = app.KosisClient("synthetic-test-key")
        metadata = [{"PRD_SE": "분기"}, {"PRD_DE": "2019 1/4"}, {"PRD_DE": "2020 4/4"}]
        with patch.object(client, "get", side_effect=[metadata, fixture()[:88], fixture()[88:]]):
            records, source = client.collect()
            self.assertEqual(source["first_requested"], "201901")
            self.assertEqual(source["last_requested"], "202004")

    def test_atomic_outputs_and_coverage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            meta = app.save(fixture(), root=root)
            self.assertEqual(meta["period_count"], 8)
            self.assertFalse(meta["verified_live_api"])
            payload = json.loads((root / "docs/data.json").read_text())
            self.assertEqual(payload["primary"]["category"], "보건 전체")
            before = (root / "docs/data.json").read_bytes()
            incomplete = [r for r in fixture() if r["PRD_DE"] != "201902"]
            with self.assertRaisesRegex(ValueError, "일치"):
                app.save(incomplete, {"first_requested": "201901", "last_requested": "202004"}, root)
            self.assertEqual((root / "docs/data.json").read_bytes(), before)

    def test_auth_error_does_not_disclose_key(self):
        text = app.redact("URL?apiKey=private%2Bkey%3D", "private+key=")
        self.assertNotIn("private", text)
        with self.assertRaisesRegex(RuntimeError, "비어"):
            app.KosisClient("")


if __name__ == "__main__":
    unittest.main()
