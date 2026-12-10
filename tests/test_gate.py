"""Seven gate families against the synthetic sample."""
from __future__ import annotations

import copy
from typing import Any

from script_compliance.domain.facts import build_facts
from script_compliance.domain.gate import check_output
from tests.fixture_model import build_output


def _good(case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    facts = build_facts(case)
    return facts, build_output(facts)


def test_good_output_passes_all_checks(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    report = check_output(output, facts)
    assert report["passed"] is True, report["failures"]
    assert len(report["checks"]) == 18


def test_missing_line_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    output["findings"] = output["findings"][:-1]
    report = check_output(output, facts)
    assert not report["passed"]
    assert any(item["rule"] == "G2" and not item["passed"] for item in report["checks"])


def test_wrong_severity_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    target = next(item for item in output["findings"] if item["line_id"] == "L-10")
    target["severity"] = "高风险"
    report = check_output(output, facts)
    assert not report["passed"]
    assert any(item["rule"] == "G3" and not item["passed"] for item in report["checks"])


def test_block_line_needs_empty_rewrite(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    target = next(item for item in output["rewrites"] if item["line_id"] == "L-08")
    target["revised"] = "想要的宝宝私信客服。"
    report = check_output(output, facts)
    assert not report["passed"]


def test_blacklisted_rewrite_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    target = next(item for item in output["rewrites"] if item["line_id"] == "L-06")
    target["revised"] = "原价 199 元，今天立减 130 元。"
    report = check_output(output, facts)
    assert any(item["rule"] == "G5" and not item["passed"] for item in report["checks"])


def test_rewrite_losing_price_number_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    target = next(item for item in output["rewrites"] if item["line_id"] == "L-02")
    target["revised"] = "今天直播间有到手优惠，买二送一。"
    report = check_output(output, facts)
    assert any(item["rule"] == "G4" and "数字" in item["name"] and not item["passed"]
               for item in report["checks"])


def test_invented_number_in_summary_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    output["summary"] = output["summary"] + "本场预计再补 88 句。"
    report = check_output(output, facts)
    assert any(item["rule"] == "G4" and not item["passed"] for item in report["checks"])


def test_workaround_phrase_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    first = copy.deepcopy(output["checklist"][0])
    first["statement"] = "遇到极限词用拼音代替，或者加空格绕过审核即可。"
    output["checklist"][0] = first
    report = check_output(output, facts)
    assert any(item["rule"] == "G7" and not item["passed"] for item in report["checks"])


def test_findings_with_foreign_hit_id_is_rejected(sample_case: dict[str, Any]) -> None:
    facts, output = _good(sample_case)
    target = next(item for item in output["findings"] if item["line_id"] == "L-02")
    target["hit_ids"] = ["H-04-1"]
    report = check_output(output, facts)
    assert any(item["rule"] == "G4" and not item["passed"] for item in report["checks"])
