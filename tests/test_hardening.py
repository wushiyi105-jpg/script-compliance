"""Confirmation, plan binding and edit-log hardening for SC-R1."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from script_compliance.domain.engine import (
    apply_edits,
    confirm_review,
    run_agent_review,
    run_review,
)
from script_compliance.domain.facts import build_facts
from tests.fixture_model import build_output


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch, model_server: Any, tmp_path: Path) -> Any:
    monkeypatch.setenv("LLM_BASE_URL", model_server.base_url)
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-key")
    monkeypatch.setenv("SCRIPT_COMPLIANCE_DB", str(tmp_path / "reviews.sqlite3"))
    return model_server


def _full_plan(case: dict[str, Any]) -> list[dict[str, Any]]:
    facts = build_facts(case)
    return [
        {
            "action": "tool",
            "tool": "compliance_overview",
            "args": {},
            "reason": "先确认本场命中规模与禁播级数量",
        },
        {
            "action": "tool",
            "tool": "line_detail",
            "args": {"line_id": "L-02"},
            "reason": "核对最严重促销行的原文与数字",
        },
        {
            "action": "tool",
            "tool": "rule_detail",
            "args": {"rule_ref": "广告法第九条"},
            "reason": "核对极限词依据与处置",
        },
        {
            "action": "final",
            "output": build_output(facts),
            "reason": "总览、行级与规则证据已足够，逐行改写",
        },
    ]


def _failure_plan(case: dict[str, Any]) -> list[dict[str, Any]]:
    facts = build_facts(case)
    return [
        {
            "action": "tool",
            "tool": "line_detail",
            "args": {"line_id": "T-999"},
            "reason": "先尝试一个不存在的行，验证失败可恢复",
        },
        {
            "action": "tool",
            "tool": "compliance_overview",
            "args": {},
            "reason": "失败后改查总览继续",
        },
        {
            "action": "final",
            "output": build_output(facts),
            "reason": "总览证据已足够，逐行改写",
        },
    ]


def _good_direct(case: dict[str, Any], server: Any) -> dict[str, Any]:
    server.answer(build_output(build_facts(case)))
    return run_review(case)


def test_confirm_rebuilds_from_case_and_rejects_tampered_case(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = _good_direct(sample_case, configured)
    assert confirm_review(review)["status"] == "confirmed"
    tampered = copy.deepcopy(review)
    tampered["case"]["facts"]["lines"][0]["text"] = "被篡改的台词"
    with pytest.raises(ValueError, match="重算"):
        confirm_review(tampered)


def test_stage_b_rejects_plan_and_stage_c_requires_plan(
    sample_case: dict[str, Any], configured: Any
) -> None:
    direct = _good_direct(sample_case, configured)
    with_plan = copy.deepcopy(direct)
    with_plan["agent_plan"] = {"trace": []}
    with pytest.raises(ValueError, match="B 阶段"):
        confirm_review(with_plan)

    configured.enqueue(_full_plan(sample_case))
    agent = run_agent_review(sample_case)
    without_plan = copy.deepcopy(agent)
    without_plan["agent_plan"] = None
    with pytest.raises(ValueError, match="C 阶段"):
        confirm_review(without_plan)


def test_plan_final_must_bind_original_output(
    sample_case: dict[str, Any], configured: Any
) -> None:
    configured.enqueue(_full_plan(sample_case))
    review = run_agent_review(sample_case)
    tampered = copy.deepcopy(review)
    tampered["agent_plan"]["trace"][-1]["output"]["summary"] = "另一份未记录的终稿"
    with pytest.raises(ValueError, match="规划|final|原始"):
        confirm_review(tampered)


def test_edit_log_preserves_original_and_replays(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = _good_direct(sample_case, configured)
    rewrites = copy.deepcopy(review["model_output"]["rewrites"])
    rewrites[0]["revised"] = "今天直播间到手价 69 元，买二送一，库存有限。"
    edited = apply_edits(review, rewrites)
    assert edited["edited"] is True
    assert edited["original_output"] == review["model_output"]
    assert edited["original_output_sha256"] == review["model_output_sha256"]
    assert edited["edited_output_sha256"] == edited["model_output_sha256"]
    assert edited["edit_log"][0]["before"] == review["model_output"]["rewrites"]
    assert edited["edit_log"][0]["after"] == rewrites
    assert confirm_review(edited)["status"] == "confirmed"


def test_edit_without_actual_change_is_idempotent(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = _good_direct(sample_case, configured)
    assert apply_edits(review, review["model_output"]["rewrites"]) is review
    assert review["edited"] is False
    assert review["edit_log"] == []


def test_edit_log_bypass_and_tamper_are_rejected(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = _good_direct(sample_case, configured)
    rewrites = copy.deepcopy(review["model_output"]["rewrites"])
    rewrites[0]["revised"] = "今天直播间到手价 69 元，买二送一，库存有限。"
    edited = apply_edits(review, rewrites)
    tampered = copy.deepcopy(edited)
    tampered["model_output"]["findings"][0]["note"] = "未记录的修改"
    with pytest.raises(ValueError, match="摘要|日志|当前稿"):
        confirm_review(tampered)


def test_markdown_and_confirmed_record_tamper_are_rejected(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = _good_direct(sample_case, configured)
    tampered = copy.deepcopy(review)
    tampered["comparison_markdown"] = "被篡改的 Markdown"
    with pytest.raises(ValueError, match="Markdown"):
        confirm_review(tampered)

    confirmed = confirm_review(review)
    changed = copy.deepcopy(confirmed)
    changed["model_output"]["rewrites"][0]["revised"] = "已被再次篡改"
    with pytest.raises(ValueError):
        confirm_review(changed)


def test_failed_tool_error_must_replay_exactly(
    sample_case: dict[str, Any], configured: Any
) -> None:
    configured.enqueue(_failure_plan(sample_case))
    review = run_agent_review(sample_case)
    assert review["agent_plan"]["trace"][0]["ok"] is False
    assert confirm_review(review)["status"] == "confirmed"
    tampered = copy.deepcopy(review)
    tampered["agent_plan"]["trace"][0]["error"] = "ToolArgumentError: unknown ticket: T-999"
    with pytest.raises(ValueError, match="error|错误|规划"):
        confirm_review(tampered)


def test_json_roundtrip_keeps_confirmable(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = _good_direct(sample_case, configured)
    rewrites = copy.deepcopy(review["model_output"]["rewrites"])
    rewrites[0]["revised"] = "今天直播间到手价 69 元，买二送一，库存有限。"
    edited = apply_edits(review, rewrites)
    reloaded = json.loads(json.dumps(edited, ensure_ascii=False, sort_keys=True))
    assert confirm_review(reloaded)["status"] == "confirmed"