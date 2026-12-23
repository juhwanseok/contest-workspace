"""Summarize complete observed paired timing trials; no non-human result is aggregated."""

import argparse
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
import json
from math import isfinite
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parent
ASSIGNMENTS = {
    1: (("manual", "A"), ("docaudit", "B")),
    2: (("docaudit", "B"), ("manual", "A")),
    3: (("manual", "B"), ("docaudit", "A")),
    4: (("docaudit", "A"), ("manual", "B")),
}
TASK_GROUPS = {"A": ("선행", "확장"), "B": ("정제", "분류")}
REPORTED = {"A": ("5.0", "75.0", "75.0"), "B": ("7.0", "25.0", "75.0")}
STATUSES = {"match", "mismatch", "needs_review", "unanswered"}
PHASES = {"clarified_first", "assumed", "pending"}


def read_expected(task):
    primary, comparison = TASK_GROUPS[task]
    with (ROOT / f"study_{task.lower()}.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    first_group = [row for row in rows if row["팀"] == primary]
    second_group = [row for row in rows if row["팀"] == comparison]
    values = (
        sum(Decimal(row["시간_초"]) for row in first_group) / len(first_group),
        Decimal(sum(row["상태"] == "완료" for row in second_group)) * 100 / len(second_group),
        Decimal(sum(row["상태"] == "완료" for row in first_group)) * 100 / len(first_group),
    )
    conditions = (
        {"column": "시간_초", "filter": {"팀": primary}},
        {"filter": {"상태": "완료"}, "denominator": {"팀": comparison}},
        {"filter": {"상태": "완료"}, "denominator": {"팀": primary}},
    )
    return [
        {
            "status": "match" if Decimal(reported) == value else "mismatch",
            "expected_value": str(value),
            "condition": condition,
        }
        for reported, value, condition in zip(REPORTED[task], values, conditions, strict=True)
    ]


def compare_value(actual, expected):
    if not isinstance(actual, str):
        return False
    try:
        return Decimal(actual.strip().removesuffix("%")) == Decimal(expected)
    except InvalidOperation:
        return False


def session_score(session):
    expected = read_expected(session["task"])
    return sum(
        answer["status"] == gold["status"]
        and compare_value(answer["expected_value"], gold["expected_value"])
        and answer["condition"] == gold["condition"]
        and (item != 3 or answer["phase"] == "clarified_first")
        for item, (answer, gold) in enumerate(zip(session["answers"], expected, strict=True), 1)
    )


def validate_trial(trial):
    if not isinstance(trial, dict):
        return "invalid_record"
    if trial.get("evidence_kind") != "human_observed":
        return "non_human_or_draft"
    assignment = trial.get("assignment")
    if type(assignment) is not int or assignment not in ASSIGNMENTS:
        return "invalid_assignment"
    participant = trial.get("participant_id")
    if not isinstance(participant, str) or not participant.strip():
        return "missing_participant_code"
    sessions = trial.get("sessions")
    if not isinstance(sessions, list) or len(sessions) != 2:
        return "incomplete_pair"
    for position, (session, (mode, task)) in enumerate(zip(sessions, ASSIGNMENTS[assignment], strict=True), 1):
        if not isinstance(session, dict) or (session.get("position"), session.get("mode"), session.get("task")) != (
            position, mode, task
        ):
            return "incorrect_order"
        elapsed = session.get("elapsed_s")
        if type(elapsed) not in (int, float) or not 0 < elapsed < 86400 or not isfinite(elapsed):
            return "invalid_elapsed"
        environment = session.get("environment")
        if not isinstance(environment, str) or not environment.strip():
            return "missing_environment"
        answers = session.get("answers")
        if not isinstance(answers, list) or len(answers) != 3:
            return "incomplete_answers"
        for item, answer in enumerate(answers, 1):
            if not isinstance(answer, dict) or answer.get("item") != item:
                return "invalid_answer_order"
            if not isinstance(answer.get("status"), str) or answer["status"] not in STATUSES:
                return "invalid_answer_status"
            if "expected_value" not in answer or "condition" not in answer:
                return "missing_answer_fields"
            if item == 3 and (not isinstance(answer.get("phase"), str) or answer["phase"] not in PHASES):
                return "missing_clarification_record"
    return None


def analyze(trials):
    invalid = Counter()
    complete = []
    for trial in trials:
        reason = validate_trial(trial)
        if reason:
            invalid[reason] += 1
        else:
            complete.append(trial)
    ids = Counter(trial["participant_id"].strip() for trial in complete)
    valid = [trial for trial in complete if ids[trial["participant_id"].strip()] == 1]
    if n := len(complete) - len(valid):
        invalid["duplicate_participant_code"] += n

    time_pairs = []
    accuracy = Counter({"manual": 0, "docaudit": 0})
    for trial in valid:
        sessions = {session["mode"]: session for session in trial["sessions"]}
        scores = {mode: session_score(session) for mode, session in sessions.items()}
        accuracy.update(scores)
        if scores["manual"] == scores["docaudit"] == 3:
            time_pairs.append((sessions["manual"]["elapsed_s"], sessions["docaudit"]["elapsed_s"]))
    return {
        "completed_observed_pairs": len(valid),
        "excluded_records": dict(invalid),
        "observations_per_method": len(valid) * 3,
        "correct_by_method": dict(accuracy) if valid else None,
        "pairs_with_both_methods_fully_correct": len(time_pairs),
        "timing_summary_s": {
            "manual_median": median(manual for manual, _ in time_pairs),
            "docaudit_median": median(audit for _, audit in time_pairs),
            "median_paired_difference_manual_minus_docaudit": median(manual - audit for manual, audit in time_pairs),
        } if time_pairs else None,
    }


def smoke_test():
    template = json.loads((ROOT / "trial_template.json").read_text(encoding="utf-8-sig"))
    assert analyze([template])["completed_observed_pairs"] == 0
    for task in TASK_GROUPS:
        expected = read_expected(task)
        assert [answer["status"] for answer in expected] == ["match", "mismatch", "match"]
        assert [Decimal(answer["expected_value"]) for answer in expected[1:]] == [Decimal(50), Decimal(75)]
    sessions = []
    for position, (mode, task) in enumerate(ASSIGNMENTS[1], 1):
        answers = [
            {**gold, "item": item, "phase": "clarified_first" if item == 3 else None}
            for item, gold in enumerate(read_expected(task), 1)
        ]
        sessions.append({
            "position": position, "mode": mode, "task": task,
            "elapsed_s": 100 if mode == "manual" else 70,
            "environment": "scripted test data", "answers": answers,
        })
    synthetic = {"participant_id": "internal-test", "assignment": 1, "sessions": sessions}
    assert analyze([dict(synthetic, evidence_kind="synthetic_smoke_test")])["timing_summary_s"] is None
    assert analyze([dict(synthetic, evidence_kind="local_rehearsal")])["timing_summary_s"] is None
    # Exercise the analyzer's observed-record branch with in-memory test doubles.
    observed_test_double = dict(synthetic, evidence_kind="human_observed")
    assert analyze([observed_test_double])["timing_summary_s"]["median_paired_difference_manual_minus_docaudit"] == 30
    assert analyze([observed_test_double] * 2)["completed_observed_pairs"] == 0
    sessions[1]["answers"][2]["phase"] = "assumed"
    incomplete = analyze([observed_test_double])
    assert incomplete["correct_by_method"] == {"manual": 3, "docaudit": 2}
    assert incomplete["timing_summary_s"] is None
    return {"smoke_test": "passed", "test_data": "in-memory synthetic test doubles", "empirical_results": None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("records", nargs="*", type=Path)
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    if args.smoke_test and args.records:
        parser.error("--smoke-test cannot be combined with record files")
    if args.smoke_test:
        output = smoke_test()
    else:
        records = [json.loads(path.read_text(encoding="utf-8-sig")) for path in args.records]
        output = analyze(records)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
