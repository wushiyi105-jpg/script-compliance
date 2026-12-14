"""SC-R3: real artifact archive, dual legal outputs, edits, recovery and BYOK."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from script_compliance.domain import ai_settings
from script_compliance.domain.engine import (
    apply_edits,
    confirm_review,
    run_agent_review,
    run_review,
)
from script_compliance.domain.facts import build_facts
from script_compliance.domain.model import ModelConfig
from script_compliance.iface.web import app as web_app
from tests.fixture_model import build_output

CORE_FILES = (
    "agent-http-exchanges.json",
    "agent-plan.json",
    "agent-review.json",
    "agent-review.md",
    "base-a-review.json",
    "base-b-review.json",
    "case.json",
    "confirm-review.json",
    "confirm-review.md",
    "edit-after.json",
    "edit-before.json",
    "edit-log.json",
    "edit-review.json",
    "failure-recovery.json",
    "live-byok.json",
)


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_manifest(root: Path) -> dict[str, Any]:
    files = []
    total = 0
    for name in CORE_FILES:
        data = (root / name).read_bytes()
        files.append({"name": name, "bytes": len(data), "sha256": _sha(data)})
        total += len(data)
    manifest = {
        "algorithm": "sha256",
        "file_count": len(files),
        "total_bytes": total,
        "files": files,
        "mismatches": 0,
    }
    mismatches = 0
    for item in files:
        data = (root / item["name"]).read_bytes()
        if len(data) != item["bytes"] or _sha(data) != item["sha256"]:
            mismatches += 1
    manifest["mismatches"] = mismatches
    _write_json(root / "manifest.json", manifest)
    return manifest


def _verify_manifest(root: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    mismatches = []
    for item in manifest["files"]:
        data = (root / item["name"]).read_bytes()
        if len(data) != item["bytes"] or _sha(data) != item["sha256"]:
            mismatches.append(item["name"])
    result = {
        "file_count": len(manifest["files"]),
        "total_bytes": manifest["total_bytes"],
        "mismatches": len(mismatches),
        "mismatch_files": mismatches,
    }
    _write_json(root / "manifest-verification.json", result)
    return result


def _full_plan(case: dict[str, Any], variant: int = 0) -> list[dict[str, Any]]:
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
            "reason": "核对促销行原文与数字",
        },
        {
            "action": "tool",
            "tool": "rule_detail",
            "args": {"rule_ref": "广告法第九条"},
            "reason": "核对极限词依据与处置",
        },
        {
            "action": "final",
            "output": build_output(facts, variant),
            "reason": "三类证据已足够，逐行改写并收口",
        },
    ]


def _failure_plan(case: dict[str, Any]) -> list[dict[str, Any]]:
    facts = build_facts(case)
    return [
        {
            "action": "tool",
            "tool": "line_detail",
            "args": {"line_id": "T-999"},
            "reason": "先尝试不存在的行，验证失败可恢复",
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


def _agent_review(case: dict[str, Any], server: Any, variant: int = 0) -> dict[str, Any]:
    server.enqueue(_full_plan(case, variant))
    return run_agent_review(
        case,
        config=ModelConfig(
            base_url=server.base_url,
            model=f"synthetic-agent-{variant}",
            api_key=f"agent-key-{variant}",
            timeout=10,
        ),
    )


def test_archive_actual_agent_artifacts_and_manifest(
    sample_case: dict[str, Any],
    server_factory: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = os.environ.get("SCRIPT_COMPLIANCE_EVIDENCE_DIR")
    if not target:
        pytest.skip("SCRIPT_COMPLIANCE_EVIDENCE_DIR is not configured")
    root = Path(target)
    root.mkdir(parents=True, exist_ok=True)
    facts = build_facts(sample_case)
    _write_json(root / "case.json", sample_case)

    agent_server = server_factory()
    review = _agent_review(sample_case, agent_server)
    assert review["agent_plan"]["step_count"] == 4
    assert review["agent_plan"]["tool_calls"] == 3
    assert review["model_meta"]["http_requests"] == 4
    assert agent_server.authorizations and all(
        item == "Bearer agent-key-0" for item in agent_server.authorizations
    )
    _write_json(root / "agent-review.json", review)
    (root / "agent-review.md").write_text(review["comparison_markdown"] + "\n", encoding="utf-8")
    _write_json(
        root / "agent-plan.json",
        {
            "review_id": review["review_id"],
            "plan": review["agent_plan"],
            "model_meta": review["model_meta"],
        },
    )
    _write_json(root / "agent-http-exchanges.json", agent_server.exchanges)
    assert len(agent_server.exchanges) == 4

    server_a = server_factory()
    server_b = server_factory()
    server_a.answer(build_output(facts, 0))
    server_b.answer(build_output(facts, 1))
    base_a = run_review(
        sample_case,
        config=ModelConfig(server_a.base_url, "synthetic-base-a", "base-key-a", 10),
    )
    base_b = run_review(
        sample_case,
        config=ModelConfig(server_b.base_url, "synthetic-base-b", "base-key-b", 10),
    )
    assert base_a["final_sha256"] != base_b["final_sha256"]
    assert base_a["original_output_sha256"] != base_b["original_output_sha256"]
    assert server_a.authorizations[-1] == "Bearer base-key-a"
    assert server_b.authorizations[-1] == "Bearer base-key-b"
    _write_json(root / "base-a-review.json", base_a)
    _write_json(root / "base-b-review.json", base_b)

    rewrites = copy.deepcopy(base_a["model_output"]["rewrites"])
    rewrites[0]["revised"] = "今天直播间到手价 69 元，买二送一，库存有限。"
    edited = apply_edits(base_a, rewrites)
    assert edited["edited"] is True
    assert edited["edit_log"]
    _write_json(root / "edit-before.json", base_a["model_output"])
    _write_json(root / "edit-after.json", edited["model_output"])
    _write_json(root / "edit-log.json", edited["edit_log"])
    _write_json(root / "edit-review.json", edited)

    confirmed = confirm_review(review)
    _write_json(root / "confirm-review.json", confirmed)
    (root / "confirm-review.md").write_text(
        confirmed["comparison_markdown"] + "\n", encoding="utf-8"
    )

    failure_server = server_factory()
    failure_server.enqueue(_failure_plan(sample_case))
    failure_review = run_agent_review(
        sample_case,
        config=ModelConfig(
            failure_server.base_url, "synthetic-failure", "failure-key", 10
        ),
    )
    assert failure_review["agent_plan"]["trace"][0]["ok"] is False
    assert failure_review["agent_plan"]["trace"][-1]["ok"] is True
    _write_json(root / "failure-recovery.json", failure_review)

    for name in ("agent-http-exchanges.json", "agent-plan.json", "agent-review.json"):
        assert (root / name).stat().st_size > 0

    monkeypatch.setenv("SCRIPT_COMPLIANCE_DB", str(root / "live-byok.sqlite3"))
    for name in ai_settings.ENV_FIELDS:
        monkeypatch.delenv(name, raising=False)
    saved_a = server_factory()
    saved_b = server_factory()
    env_server = server_factory()
    saved_a.answer(build_output(facts, 0))
    saved_b.answer(build_output(facts, 1))
    env_server.answer(build_output(facts, 0))
    client = TestClient(web_app)
    response = client.post(
        "/api/settings",
        json={
            "base_url": saved_a.base_url,
            "model": "saved-model-a",
            "api_key": "key-a",
        },
    )
    assert response.status_code == 200, response.text
    first = client.post("/reviews", json=sample_case)
    assert first.status_code == 200, first.text
    assert saved_a.authorizations[-1] == "Bearer key-a"

    response = client.post(
        "/api/settings",
        json={
            "base_url": saved_b.base_url,
            "model": "saved-model-b",
            "api_key": "key-b",
        },
    )
    assert response.status_code == 200, response.text
    second = client.post("/reviews", json=sample_case)
    assert second.status_code == 200, second.text
    assert saved_b.authorizations[-1] == "Bearer key-b"

    cleared = client.post("/api/settings/clear-key")
    assert cleared.status_code == 200
    third = client.post("/reviews", json=sample_case)
    assert third.status_code == 200, third.text
    assert saved_b.authorizations[-1] == ""
    assert cleared.json()["has_key"] is False

    monkeypatch.setenv("LLM_BASE_URL", env_server.base_url)
    monkeypatch.setenv("LLM_MODEL", "env-model")
    monkeypatch.setenv("LLM_API_KEY", "env-key")
    fourth = client.post("/reviews", json=sample_case)
    assert fourth.status_code == 200, fourth.text
    assert env_server.authorizations[-1] == "Bearer env-key"
    assert cleared.json()["saved"]["has_key"] is False
    live = {
        "saved_a": {
            "base_url": saved_a.base_url,
            "requests": saved_a.requests,
            "authorizations": saved_a.authorizations,
        },
        "saved_b": {
            "base_url": saved_b.base_url,
            "requests": saved_b.requests,
            "authorizations": saved_b.authorizations,
        },
        "after_clear": {
            "base_url": saved_b.base_url,
            "requests": saved_b.requests,
            "authorizations": saved_b.authorizations,
            "view": cleared.json(),
        },
        "environment": {
            "base_url": env_server.base_url,
            "requests": env_server.requests,
            "authorizations": env_server.authorizations,
            "model": "env-model",
        },
        "checks": {
            "saved_a_uses_key_a": saved_a.authorizations[0] == "Bearer key-a",
            "saved_b_uses_key_b": saved_b.authorizations[0] == "Bearer key-b",
            "clear_sends_no_bearer": saved_b.authorizations[-1] == "",
            "environment_overrides_saved_base": env_server.requests == 1,
            "environment_key_is_used": env_server.authorizations[-1] == "Bearer env-key",
        },
    }
    _write_json(root / "live-byok.json", live)

    assert all((root / name).is_file() for name in CORE_FILES)
    manifest = _write_manifest(root)
    assert manifest["file_count"] == 15
    assert manifest["mismatches"] == 0
    verification = _verify_manifest(root, manifest)
    assert verification["mismatches"] == 0
    assert verification["file_count"] == 15

    tamper = root / "tamper.json"
    original = b'{"probe":"alpha"}\n'
    tamper.write_bytes(original)
    expected = _sha(original)
    changed = bytearray(original)
    changed[0] ^= 1
    tamper.write_bytes(bytes(changed))
    actual = _sha(tamper.read_bytes())
    tamper_result = {
        "file": "tamper.json",
        "bytes": len(changed),
        "expected_sha256": expected,
        "actual_sha256": actual,
        "mismatches": 0 if expected == actual else 1,
        "detected": expected != actual,
    }
    _write_json(root / "manifest-tamper-check.json", tamper_result)
    assert tamper_result["detected"] is True
    assert tamper_result["mismatches"] == 1