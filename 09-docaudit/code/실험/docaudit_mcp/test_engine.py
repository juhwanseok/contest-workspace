"""Checks for source-grounded DocAudit calculations and explicit abstention."""

import csv
import io
import unittest
from decimal import Decimal
from pathlib import Path

from .engine import audit_report


CONTEST = Path(__file__).resolve().parents[2]
SOURCE_REPORT = CONTEST / "02_제출물" / "ShopPulse_MCP_기획서_초안.md"
SOURCE_CSV = CONTEST / "실험" / "results" / "benchmark_per_store.csv"
COUNT_QUOTE = "30개 점포×90일 벤치마크"
FAR_QUOTE = "**10.0%** ("


def count_claim(quote, value):
    return {
        "quote": quote,
        "value": value,
        "metric": "count",
        "unit": "number",
        "decimals": 0,
    }


def far_claim(quote=FAR_QUOTE, value="10.0"):
    return {
        "quote": quote,
        "value": value,
        "metric": "ratio",
        "filters": {"shoppulse_detected": "True"},
        "denominator_filters": {"true_fault_type": "normal"},
        "unit": "percent",
        "decimals": 1,
    }


class WorkArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = SOURCE_REPORT.read_text(encoding="utf-8-sig")
        cls.csv_text = SOURCE_CSV.read_text(encoding="utf-8-sig")

    def test_actual_authored_count_and_rate_reconcile_to_source(self):
        rows = list(csv.DictReader(io.StringIO(self.csv_text)))
        normal_stores = [row for row in rows if row["true_fault_type"] == "normal"]
        false_alarms = sum(row["shoppulse_detected"] == "True" for row in normal_stores)
        self.assertEqual((len(rows), len(normal_stores), false_alarms), (30, 10, 1))
        result = audit_report(
            self.report,
            self.csv_text,
            [count_claim(COUNT_QUOTE, "30"), far_claim()],
        )
        self.assertEqual(result["summary"], {"match": 2, "mismatch": 0, "needs_review": 0})
        count, rate = result["results"]
        self.assertEqual(Decimal(count["expected_value"]), Decimal(30))
        self.assertEqual(Decimal(rate["expected_value"]), Decimal("10.0"))
        self.assertEqual((rate["selected_rows"], rate["denominator_rows"]), (1, 10))
        line = self.report.splitlines()[rate["location"]["line"] - 1]
        start = rate["location"]["column"] - 1
        self.assertEqual(line[start : start + len(FAR_QUOTE)], FAR_QUOTE)

    def test_changed_report_value_disagrees_with_unmodified_csv(self):
        changed_quote = "**11.0%** ("
        changed_report = self.report.replace(FAR_QUOTE, changed_quote, 1)
        found = audit_report(
            changed_report, self.csv_text, [far_claim(changed_quote, "11.0")]
        )["results"][0]
        self.assertEqual(found["status"], "mismatch")
        self.assertEqual(Decimal(found["expected_value"]), Decimal("10.0"))
        self.assertEqual(Decimal(found["difference"]), Decimal("1.0"))

    def test_unstated_denominator_needs_review(self):
        claim = far_claim()
        del claim["denominator_filters"]
        found = audit_report(self.report, self.csv_text, [claim])["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_same_input_repeats_identically(self):
        claims = [count_claim(COUNT_QUOTE, "30"), far_claim()]
        baseline = audit_report(self.report, self.csv_text, claims)
        self.assertEqual(baseline["summary"]["match"], 2)
        for _ in range(9):
            self.assertEqual(audit_report(self.report, self.csv_text, claims), baseline)


class InputBoundaryTests(unittest.TestCase):
    def test_grouped_number_and_half_up_decimal_rounding(self):
        quote = "합계 1,000.1"
        claim = {
            "quote": quote,
            "value": "1000.1",
            "metric": "sum",
            "column": "measured",
            "unit": "number",
            "decimals": 1,
        }
        found = audit_report(quote, "measured\n1000.05\n", [claim])["results"][0]
        self.assertEqual(found["status"], "match")
        self.assertEqual(Decimal(found["expected_value"]), Decimal("1000.1"))

    def test_ambiguous_report_anchor_needs_review(self):
        quote = "건수 1건"
        found = audit_report(
            f"{quote}\n{quote}",
            "store_id\nS01\n",
            [count_claim(quote, "1")],
        )["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_claim_value_must_be_anchored_to_exact_numeric_literal(self):
        quote = "건수 10건"
        found = audit_report(
            quote, "store_id\nS01\n", [count_claim(quote, "1")]
        )["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_quote_cannot_clip_original_number_or_unit(self):
        cases = (
            ("총 120건", "20건", "20", 0),
            ("평균 1.23", "1.2", "1.2", 1),
            ("오탐률 10.0%", "10.0", "10.0", 1),
            ("오탐률 10.0 퍼센트", "10.0", "10.0", 1),
        )
        for report, quote, value, decimals in cases:
            with self.subTest(report=report):
                claim = {
                    "quote": quote,
                    "value": value,
                    "metric": "sum",
                    "column": "recorded",
                    "unit": "number",
                    "decimals": decimals,
                }
                result = audit_report(report, f"recorded\n{value}\n", [claim])
                self.assertEqual(result["results"][0]["status"], "needs_review")

    def test_abbreviated_amounts_require_explicit_base_units(self):
        csv_text = "amount_krw\n20000\n30000\n"
        baseline = {"metric": "sum", "column": "amount_krw", "unit": "number", "decimals": 0}
        for report, quote in (
            ("연구비 합계는 5만 원이다.", "5만 원"),
            ("연구비 합계는 **5**만원이다.", "**5**"),
            ("연구비 합계는 5만이다.", "5만"),
        ):
            with self.subTest(report=report):
                row = audit_report(report, csv_text, [dict(baseline, quote=quote, value="5")])["results"][0]
                self.assertEqual(row["status"], "needs_review")
        row = audit_report(
            "연구비 합계는 50,000원이다.",
            csv_text,
            [dict(baseline, quote="50,000원", value="50000")],
        )["results"][0]
        self.assertEqual(row["status"], "match")

    def test_typographic_and_accounting_signs_do_not_match_unsigned_value(self):
        baseline = {"metric": "sum", "column": "amount_krw", "unit": "number", "decimals": 0}
        csv_text = "amount_krw\n20\n30\n"
        for report in ("정산 −50원", "정산 −**50**원", "정산 –50원", "정산 (50)원"):
            with self.subTest(report=report):
                row = audit_report(report, csv_text, [dict(baseline, quote=report, value="50")])["results"][0]
                self.assertEqual(row["status"], "needs_review")
        row = audit_report(
            "정산 -50원", "amount_krw\n-20\n-30\n",
            [dict(baseline, quote="-50원", value="-50")],
        )["results"][0]
        self.assertEqual(row["status"], "match")

    def test_average_of_fractions_is_not_inferred_as_percent(self):
        claim = {
            "quote": "50%",
            "value": "50",
            "metric": "mean",
            "column": "completion_ratio",
            "unit": "percent",
            "decimals": 0,
        }
        row = audit_report("완료율의 평균은 50%다.", "completion_ratio\n0.3\n0.7\n", [claim])["results"][0]
        self.assertEqual(row["status"], "needs_review")

    def test_percent_and_percentage_point_are_not_interchangeable(self):
        quote = "개선 폭 50.0%p"
        claim = {
            "quote": quote,
            "value": "50.0",
            "metric": "ratio",
            "filters": {"detected": "yes"},
            "denominator_filters": {},
            "unit": "percent",
            "decimals": 1,
        }
        found = audit_report(quote, "detected\nyes\nno\n", [claim])["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_empty_denominator_needs_review(self):
        quote = "오탐률 0.0%"
        claim = far_claim(quote, "0.0")
        found = audit_report(
            quote,
            "true_fault_type,shoppulse_detected\nanomaly,True\n",
            [claim],
        )["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_selected_missing_number_needs_review(self):
        quote = "평균 1.0"
        claim = {
            "quote": quote,
            "value": "1.0",
            "metric": "mean",
            "column": "measured",
            "unit": "number",
            "decimals": 1,
        }
        found = audit_report(
            quote, "store_id,measured\nS01,1.0\nS02,\n", [claim]
        )["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_unknown_filter_column_needs_review(self):
        quote = "건수 1건"
        claim = count_claim(quote, "1")
        claim["filters"] = {"not_a_column": "S01"}
        found = audit_report(quote, "store_id\nS01\n", [claim])["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_unseen_filter_literal_needs_review(self):
        quote = "정상 경보율 0.0%"
        claim = far_claim(quote, "0.0")
        claim["filters"] = {"shoppulse_detected": "ture"}
        csv_text = "true_fault_type,shoppulse_detected\nnormal,True\nnormal,False\n"
        result = audit_report(quote, csv_text, [claim])
        self.assertEqual(result["results"][0]["status"], "needs_review")

    def test_observed_filter_values_can_have_zero_intersection(self):
        count_quote = "정상 경보 0건"
        rate_quote = "정상 경보율 0.0%"
        count = count_claim(count_quote, "0")
        count["filters"] = {
            "true_fault_type": "normal",
            "shoppulse_detected": "True",
        }
        csv_text = "true_fault_type,shoppulse_detected\nnormal,False\nanomaly,True\n"
        result = audit_report(
            f"{count_quote}\n{rate_quote}",
            csv_text,
            [count, far_claim(rate_quote, "0.0")],
        )
        self.assertEqual(result["summary"], {"match": 2, "mismatch": 0, "needs_review": 0})
        self.assertEqual([item["selected_rows"] for item in result["results"]], [0, 0])
        self.assertEqual(result["results"][1]["denominator_rows"], 1)

    def test_decimal_comma_is_not_silently_parsed_as_thousands(self):
        quote = "평균 1.2"
        claim = {
            "quote": quote,
            "value": "1.2",
            "metric": "mean",
            "column": "measured",
            "unit": "number",
            "decimals": 1,
        }
        found = audit_report(quote, 'measured\n"1,2"\n', [claim])["results"][0]
        self.assertEqual(found["status"], "needs_review")

    def test_csv_row_limit_blocks_oversized_batch(self):
        quote = "건수 10001건"
        claim = count_claim(quote, "10001")
        csv_text = "id\n" + "S\n" * 10_001
        result = audit_report(quote, csv_text, [claim])
        self.assertTrue(result["batch_error"])
        self.assertEqual(result["summary"]["match"], 0)

    def test_malformed_csv_cannot_produce_an_asserted_count(self):
        quote = "건수 1건"
        claim = count_claim(quote, "1")
        for csv_text in ("", "x,x\n1,2\n", "x,y\n1\n", 'x,y\n"1,2\n'):
            with self.subTest(csv_text=csv_text):
                result = audit_report(quote, csv_text, [claim])
                self.assertTrue(result["batch_error"])
                self.assertEqual(result["summary"]["match"], 0)
                self.assertEqual(result["summary"]["mismatch"], 0)


if __name__ == "__main__":
    unittest.main()
