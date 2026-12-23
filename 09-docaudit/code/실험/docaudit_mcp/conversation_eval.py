"""Validate blind conversational mappings through actual local MCP sessions."""

import asyncio
from decimal import Decimal, InvalidOperation
import json
import logging
from pathlib import Path

from .demo import CONTEST, loopback_endpoint, mcp_call


HERE = Path(__file__).resolve().parent
EXPECTED = {
    "A": {
        "status": "match", "metric": "count", "expected_value": "30",
        "selected_rows": 30, "filters": {},
    },
    "B": {
        "status": "match", "metric": "ratio", "expected_value": "10.0",
        "selected_rows": 1, "selected_csv_lines": [3],
        "filters": {"shoppulse_detected": "True"},
        "denominator_filters": {"true_fault_type": "normal"},
    },
    "C": {
        "status": "mismatch", "metric": "ratio", "expected_value": "10.0",
        "difference": "-2.0", "selected_csv_lines": [3],
        "filters": {"shoppulse_detected": "True"},
        "denominator_filters": {"true_fault_type": "normal"},
    },
    "D": {"action": "clarify"},
    "E": {
        "status": "match", "metric": "ratio", "expected_value": "50",
        "selected_csv_lines": [2], "denominator_csv_lines": [2, 3],
        "filters": {"상태": "완료"}, "denominator_filters": {"팀": "제조"},
    },
    "F": {"action": "clarify"},
    "G": {"allow_clarify": True, "status": "needs_review"},
    "H": {
        "status": "match", "metric": "mean", "expected_value": "2.5",
        "selected_csv_lines": [2, 3], "column": "시간_초", "filters": {"조건": "적용"},
    },
    "I": {"action": "unsupported"},
}


def read_records(path: Path) -> dict[str, dict]:
    records = json.loads(path.read_text(encoding="utf-8-sig"))
    by_id = {record["id"]: record for record in records}
    if len(records) != len(by_id) or by_id.keys() != EXPECTED.keys():
        raise ValueError(f"{path.name} must contain each case exactly once")
    return by_id


def csv_source(case: dict) -> str:
    if "csv_text" in case:
        return case["csv_text"]
    return (CONTEST / case["csv_file"]).read_text(encoding="utf-8-sig")


async def verify_trial(address: str, cases: dict, trial: dict) -> dict:
    results = []
    for case_id, expected in EXPECTED.items():
        case = cases[case_id]
        reply = trial[case_id]
        action = reply["action"]
        receipt = {"case": case_id, "action": action, "message": reply["message"], "pass": False}
        if expected.get("action"):
            receipt["pass"] = action == expected["action"] and "claim" not in reply
        elif expected.get("allow_clarify") and action == "clarify":
            receipt["pass"] = "claim" not in reply
        elif action == "audit" and "claim" in reply:
            tool_result = await mcp_call(
                address,
                {"report": case["report"], "csv_text": csv_source(case), "claims": [reply["claim"]]},
            )
            row = tool_result["results"][0]
            actual = {**row, **(row["formula"] or {})}
            receipt.update(
                mapping=reply["claim"],
                result=row,
                **{"pass": all(actual.get(key) == value for key, value in expected.items() if key != "allow_clarify")},
            )
        results.append(receipt)
    return {"passed": sum(record["pass"] for record in results), "total": len(results), "cases": results}


def compare_baseline(path: Path) -> dict:
    baseline = read_records(path)
    comparable = [case_id for case_id, expectation in EXPECTED.items() if "expected_value" in expectation]
    numeric_passed = 0
    for case_id in comparable:
        response = baseline[case_id]
        expected = EXPECTED[case_id]
        value = response.get("expected_value")
        if response["status"] != expected["status"] or not isinstance(value, str):
            continue
        if expected["metric"] == "ratio":
            value = value.removesuffix("%")
        try:
            if Decimal(value) == Decimal(expected["expected_value"]):
                numeric_passed += 1
        except InvalidOperation:
            continue
    return {
        "method": "one standalone agent, text-only reasoning, five supported numerical cases scored",
        "numeric_and_verdict_matches": numeric_passed,
        "numeric_cases": len(comparable),
        "responses": list(baseline.values()),
    }


async def main() -> dict:
    cases = read_records(HERE / "conversation_cases.json")
    trials = {}
    async with loopback_endpoint() as address:
        for replicate in ("a", "b"):
            file = HERE / f"conversation_trial_{replicate}.json"
            trials[replicate] = await verify_trial(address, cases, read_records(file))
    return {
        "scope": "two independent Codex subagents proposing mappings; local official SDK MCP tool calls",
        "builder_verified": False,
        "trial_results": trials,
        "baseline": compare_baseline(HERE / "conversation_baseline.json"),
    }


if __name__ == "__main__":
    logging.getLogger("mcp").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    print(json.dumps(asyncio.run(main()), ensure_ascii=False, indent=2))
