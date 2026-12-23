"""Recalculate explicitly mapped report claims against a user-supplied CSV."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext

MAX_CSV_CHARS = 500_000
MAX_REPORT_CHARS = 100_000
MAX_ROWS = 10_000
MAX_COLUMNS = 64
MAX_CLAIMS = 50
MAX_QUOTE_CHARS = 500
MAX_TRACE_LINES = 20

METRICS = {"count", "sum", "mean", "ratio"}
UNITS = {"number", "percent", "percentage_point"}
CLAIM_FIELDS = {
    "quote", "value", "metric", "column", "filters", "denominator_filters",
    "unit", "decimals",
}
NUMBER = r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
NUMBER_VALUE = re.compile(NUMBER)
UNIT_SEPARATOR = r"(?:[*]{1,3}|[\x60]{1,3})?[ \t]*"
SOURCE_NUMBER = re.compile(
    rf"(?<![A-Za-z0-9_.,+\-−–—])(?P<value>{NUMBER})"
    rf"(?:{UNIT_SEPARATOR}(?P<unit>%포인트|%p|%P|퍼센트포인트|퍼센트 포인트|pp|%|퍼센트))?"
    rf"(?![A-Za-z0-9_,+\-]|\.[0-9]|{UNIT_SEPARATOR}(?:%|퍼센트|pp))"
)
POINT_UNITS = {"%포인트", "%p", "%P", "퍼센트포인트", "퍼센트 포인트", "pp"}
SCALE_SUFFIX = re.compile(
    rf"{UNIT_SEPARATOR}(?:백|천|만|억|조)+"
    r"(?=[ 	]*(?:원|개|건|명|장|회|킬로|톤|달러|이다|으로|에서|에|이었다|이며)|[\s.,;:)\]]|$)"
)

SOURCE_SIGN = re.compile(r"[−–—][*\x60 	]*$")
ACCOUNTING_START = re.compile(r"\([*\x60 	]*$")
ACCOUNTING_END = re.compile(r"[*\x60 	]*\)")


class AuditError(ValueError):
    """Expected validation failure that the caller can act on."""


@dataclass(frozen=True)
class CsvRow:
    line: int
    values: dict[str, str]


def _read_csv(text: str) -> tuple[dict[str, set[str]], list[CsvRow]]:
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        raise AuditError("CSV 텍스트가 비어 있거나 사용할 수 없습니다.")
    if len(text) > MAX_CSV_CHARS:
        raise AuditError(f"CSV는 {MAX_CSV_CHARS:,}자를 넘을 수 없습니다.")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        headers = next(reader, [])
        if not headers or any(not header.strip() for header in headers):
            raise AuditError("CSV 첫 행에는 비어 있지 않은 열 이름이 필요합니다.")
        if len(headers) > MAX_COLUMNS or len(set(headers)) != len(headers):
            raise AuditError(f"CSV 열 이름은 중복 없이 {MAX_COLUMNS}개 이하여야 합니다.")
        if any(len(header) > 120 for header in headers):
            raise AuditError("CSV 열 이름은 120자를 넘을 수 없습니다.")
        rows = []
        observed = {header: set() for header in headers}
        next_line = reader.line_num + 1
        for row in reader:
            row_start = next_line
            next_line = reader.line_num + 1
            if not row:
                continue
            if len(row) != len(headers):
                raise AuditError(f"CSV {reader.line_num}줄의 열 수가 헤더와 다릅니다.")
            if len(rows) >= MAX_ROWS:
                raise AuditError(f"CSV 데이터는 {MAX_ROWS:,}행을 넘을 수 없습니다.")
            values = dict(zip(headers, row))
            rows.append(CsvRow(row_start, values))
            for key, item in values.items():
                observed[key].add(item)
    except csv.Error as exc:
        raise AuditError("CSV 구문 또는 필드 길이를 확인해 주세요.") from exc
    if not rows:
        raise AuditError("CSV에 계산할 데이터 행이 없습니다.")
    return observed, rows


def _decimal(value: object) -> tuple[Decimal, int]:
    if not isinstance(value, str) or len(value) > 40:
        raise AuditError("숫자는 부호와 소수점을 포함할 수 있는 10진수 문자열이어야 합니다.")
    value = value.strip()
    if NUMBER_VALUE.fullmatch(value) is None:
        raise AuditError("숫자를 10진수로 해석할 수 없습니다.")
    whole, _, fraction = value.replace(",", "").partition(".")
    if len(whole.lstrip("+-")) > 18 or len(fraction) > 12:
        raise AuditError("숫자는 정수부 18자리, 소수부 12자리까지 처리할 수 있습니다.")
    return Decimal(value.replace(",", "")), len(fraction)


def _quote_location(report: str, quote: object) -> tuple[int, dict[str, int]]:
    if not isinstance(quote, str) or not quote.strip() or len(quote) > MAX_QUOTE_CHARS:
        raise AuditError(f"보고서 인용문은 비어 있지 않은 {MAX_QUOTE_CHARS}자 이하여야 합니다.")
    start = report.find(quote)
    if start == -1:
        raise AuditError("인용문을 보고서 원문에서 찾을 수 없습니다.")
    if report.find(quote, start + 1) != -1:
        raise AuditError("인용문이 보고서에서 여러 번 발견됩니다. 주변 문장을 포함해 주세요.")
    return start, {
        "line": report.count("\n", 0, start) + 1,
        "column": start - report.rfind("\n", 0, start),
    }


def _check_quoted_value(
    report: str, quote_start: int, quote_end: int, value: Decimal, unit: str, decimals: int,
) -> None:
    matching_tokens = 0
    for token in SOURCE_NUMBER.finditer(report, quote_start):
        if token.end() > quote_end:
            break
        suffix = token["unit"]
        quoted_unit = "number"
        if suffix in POINT_UNITS:
            quoted_unit = "percentage_point"
        elif suffix:
            quoted_unit = "percent"
        if quoted_unit != unit:
            continue
        try:
            quoted, precision = _decimal(token["value"])
        except AuditError:
            continue
        if quoted == value and precision == decimals:
            prefix = report[max(0, token.start() - 30):token.start()]
            if SOURCE_SIGN.search(prefix) or (
                ACCOUNTING_START.search(prefix) and ACCOUNTING_END.match(report, token.end())
            ):
                raise AuditError("부호가 모호합니다. 마이너스에는 일반 하이픈(-)을 사용해 명확히 표시해 주세요.")
            if SCALE_SUFFIX.match(report, token.end()):
                raise AuditError("축약된 수치 단위를 CSV와 같은 기본 단위로 환산한 후 검산해 주세요.")
            matching_tokens += 1
    if matching_tokens != 1:
        raise AuditError("인용문에 같은 수치·단위·표시 자릿수가 정확히 한 번 있어야 합니다.")


def _filters(value: object, observed: dict[str, set[str]], field: str) -> dict[str, str]:
    if not isinstance(value, dict):
        raise AuditError(f"{field} 항목을 명시해 주세요. 전체 행을 뜻할 때는 빈 조건을 지정합니다.")
    if any(
        not isinstance(key, str) or key not in observed or not isinstance(item, str) or len(item) > 500
        for key, item in value.items()
    ):
        raise AuditError(f"{field}에는 존재하는 CSV 열과 500자 이하의 정확한 문자열 값을 지정해 주세요.")
    if any(item not in observed[key] for key, item in value.items()):
        raise AuditError(f"{field}에 원자료의 해당 열에서 발견되지 않은 값이 있습니다.")
    return dict(sorted(value.items()))


def _select(rows: list[CsvRow], filters: dict[str, str]) -> list[CsvRow]:
    return [row for row in rows if all(row.values[key] == value for key, value in filters.items())]


def _trace_lines(rows: list[CsvRow]) -> list[int]:
    return [row.line for row in rows[:MAX_TRACE_LINES]]


def _display(value: Decimal, decimals: int) -> str:
    rounded = value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return format(rounded.copy_abs() if rounded.is_zero() else rounded, "f")


def _empty_result(claim_index: int, claim: object) -> dict:
    quote = claim.get("quote") if isinstance(claim, dict) else None
    return {
        "claim_index": claim_index,
        "quote": quote if isinstance(quote, str) and len(quote) <= MAX_QUOTE_CHARS else None,
        "location": None,
        "status": "needs_review",
        "reason": None,
        "formula": None,
        "selected_rows": None,
        "denominator_rows": None,
        "selected_csv_lines": None,
        "denominator_csv_lines": None,
        "reported_value": None,
        "expected_value": None,
        "difference": None,
        "raw_value": None,
        "unit": None,
        "decimals": None,
    }


def _evaluate_claim(
    claim: dict, result: dict, report: str, observed: dict[str, set[str]], rows: list[CsvRow],
) -> None:
    if not isinstance(claim, dict) or claim.keys() - CLAIM_FIELDS:
        raise AuditError("지원하는 주장 매핑 항목만 지정해 주세요.")
    quote = claim.get("quote")
    quote_start, result["location"] = _quote_location(report, quote)
    metric, unit, decimals = claim.get("metric"), claim.get("unit"), claim.get("decimals")
    if not isinstance(metric, str) or metric not in METRICS:
        raise AuditError("지원 연산은 count, sum, mean, ratio입니다.")
    if not isinstance(unit, str) or unit not in UNITS:
        raise AuditError("단위는 number, percent, percentage_point 중 하나를 지정해 주세요.")
    if type(decimals) is not int or not 0 <= decimals <= 6:
        raise AuditError("표시 소수 자릿수는 0에서 6 사이의 정수여야 합니다.")
    reported, _ = _decimal(claim.get("value"))
    _check_quoted_value(report, quote_start, quote_start + len(quote), reported, unit, decimals)
    result.update(reported_value=_display(reported, decimals), unit=unit, decimals=decimals)

    filters = _filters(claim.get("filters", {}), observed, "행 조건")
    column = claim.get("column")
    if metric == "ratio":
        if unit != "percent" or column is not None:
            raise AuditError("비율은 행 수 기준 백분율입니다. percent 단위만 지정해 주세요.")
        denominator_filters = _filters(claim.get("denominator_filters"), observed, "분모 조건")
        denominator = _select(rows, denominator_filters)
        numerator = _select(denominator, filters)
        result.update(
            formula={"metric": metric, "filters": filters, "denominator_filters": denominator_filters},
            selected_rows=len(numerator),
            denominator_rows=len(denominator),
            selected_csv_lines=_trace_lines(numerator),
            denominator_csv_lines=_trace_lines(denominator),
        )
        if not denominator:
            raise AuditError("분모 조건에 해당하는 행이 없어 비율을 계산할 수 없습니다.")
        actual = Decimal(len(numerator)) * 100 / Decimal(len(denominator))
    else:
        if claim.get("denominator_filters") is not None:
            raise AuditError("분모 조건은 비율에만 사용합니다.")
        selected = _select(rows, filters)
        result.update(
            formula={"metric": metric, "filters": filters},
            selected_rows=len(selected),
            selected_csv_lines=_trace_lines(selected),
        )
        if metric == "count":
            if unit != "number" or column is not None:
                raise AuditError("행 수는 열 지정 없이 number 단위로 계산합니다.")
            actual = Decimal(len(selected))
        else:
            if unit != "number":
                raise AuditError("합계와 평균에는 본문과 원자료의 단위가 같은 숫자만 사용합니다. 백분율 값의 단위를 확인해 주세요.")
            if not isinstance(column, str) or column not in observed:
                raise AuditError("합계 또는 평균을 구할 CSV 열을 지정해 주세요.")
            result["formula"]["column"] = column
            if not selected:
                raise AuditError("조건에 해당하는 행이 없어 합계 또는 평균을 확인할 수 없습니다.")
            try:
                actual = sum((_decimal(row.values[column])[0] for row in selected), Decimal(0))
            except AuditError as exc:
                raise AuditError("선택한 열에 비어 있거나 계산할 수 없는 값이 있습니다.") from exc
            if metric == "mean":
                actual /= Decimal(len(selected))

    expected = _display(actual, decimals)
    difference = Decimal(result["reported_value"]) - Decimal(expected)
    result.update(
        status="match" if difference.is_zero() else "mismatch",
        expected_value=expected,
        difference=_display(difference, decimals),
        raw_value=format(actual, "f"),
    )


def audit_report(report: str, csv_text: str, claims: list[dict]) -> dict:
    """Return evidence for explicit claim mappings; no claim or filter is inferred.

    Sum and mean use plain numerals already in the same base unit; percentage
    scales and abbreviated magnitudes must be normalized before comparison.
    Ratio selects numerator rows inside the explicit denominator population.
    A condition literal must occur in its CSV column to avoid treating typos as zeroes.
    CSV line traces show up to 20 contributing row starts per population.
    The difference is the reported value minus the recomputed displayed value.
    """
    summary = {"match": 0, "mismatch": 0, "needs_review": 0}
    response = {"results": [], "summary": summary, "batch_error": None}
    if not isinstance(claims, list) or not 1 <= len(claims) <= MAX_CLAIMS:
        response["batch_error"] = f"검산할 주장 매핑을 1개 이상 {MAX_CLAIMS}개 이하로 지정해 주세요."
        return response

    results = [_empty_result(index, claim) for index, claim in enumerate(claims, start=1)]
    response["results"] = results
    try:
        if not isinstance(report, str) or not report.strip() or "\x00" in report:
            raise AuditError("사용할 수 있는 보고서 원문을 입력해 주세요.")
        if len(report) > MAX_REPORT_CHARS:
            raise AuditError(f"보고서 원문은 {MAX_REPORT_CHARS:,}자를 넘을 수 없습니다.")
        observed, rows = _read_csv(csv_text)
    except AuditError as exc:
        response["batch_error"] = str(exc)
        summary["needs_review"] = len(results)
        for result in results:
            result["reason"] = str(exc)
        return response

    with localcontext() as context:
        context.prec = 48
        for claim, result in zip(claims, results):
            try:
                _evaluate_claim(claim, result, report, observed, rows)
            except AuditError as exc:
                result["reason"] = str(exc)
            summary[result["status"]] += 1
    return response
