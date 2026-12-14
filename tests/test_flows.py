"""End-to-end flows over the synthetic HTTP model, store, web and CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from script_compliance.domain import store
from script_compliance.domain.engine import apply_edits, confirm_review, run_review
from script_compliance.domain.facts import build_facts
from script_compliance.domain.gate import GateRejected
from script_compliance.domain.model import ModelNotConfigured
from script_compliance.iface.cli import app
from script_compliance.iface.web import app as web_app
from tests.fixture_model import build_output

runner = CliRunner()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch, model_server: Any, tmp_path: Path) -> Any:
    monkeypatch.setenv("LLM_BASE_URL", model_server.base_url)
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-key")
    monkeypatch.setenv("SCRIPT_COMPLIANCE_DB", str(tmp_path / "reviews.sqlite3"))
    return model_server


def good_review(case: dict[str, Any], server: Any) -> dict[str, Any]:
    server.answer(build_output(build_facts(case)))
    return run_review(case)


def test_run_review_produces_validated_sheet(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = good_review(sample_case, configured)
    assert review["review_id"].startswith("SC-")
    assert review["status"] == "validated"
    assert review["gate"]["passed"] is True
    assert review["model_meta"]["http_requests"] == 1
    assert "原句与合规改写对照稿" in review["comparison_markdown"]
    assert "L-11" in review["comparison_markdown"]
    evidence_path = os.environ.get("SCRIPT_COMPLIANCE_SYNTHETIC_EVIDENCE")
    if evidence_path:
        evidence = {
            "artifact_kind": review["artifact_kind"],
            "counts": review["hard_facts"]["counts"],
            "final_sha256": review["final_sha256"],
            "gate_checks": len(review["gate"]["checks"]),
            "gate_passed": review["gate"]["passed"],
            "hard_facts_sha256": review["hard_facts_sha256"],
            "http_requests": 1,
            "input_sha256": review["input_sha256"],
            "lines": len(review["model_output"]["findings"]),
            "model_output_sha256": review["model_output_sha256"],
            "model_run_status": review["status"],
            "review_id": review["review_id"],
            "synthetic": True,
        }
        target = Path(evidence_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def test_run_review_without_model_config_fails(
    sample_case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(ModelNotConfigured):
        run_review(sample_case)


def test_rejected_model_answer_leaves_no_review(
    sample_case: dict[str, Any], configured: Any, tmp_path: Path
) -> None:
    facts = build_facts(sample_case)
    bad = build_output(facts)
    bad["findings"][0]["action"] = "删除"
    configured.answer(bad)
    with pytest.raises(GateRejected):
        run_review(sample_case)
    conn = store.connect(tmp_path / "reviews.sqlite3")
    try:
        assert store.count_reviews(conn) == 0
    finally:
        conn.close()


def test_store_roundtrip_keeps_latest_version(
    sample_case: dict[str, Any], configured: Any, tmp_path: Path
) -> None:
    review = good_review(sample_case, configured)
    conn = store.connect(tmp_path / "reviews.sqlite3")
    try:
        store.save_review(conn, review)
        loaded = store.get_review(conn, review["review_id"])
        assert loaded is not None
        assert loaded["final_sha256"] == review["final_sha256"]
        rewrites = [dict(item) for item in review["model_output"]["rewrites"]]
        rewrites[0]["revised"] = "今天直播间到手价 69 元，买二送一，库存有限。"
        edited = apply_edits(review, rewrites=rewrites)
        assert edited["review_id"] != review["review_id"]
        store.save_review(conn, edited)
        assert store.count_reviews(conn) == 1
        stored = store.get_review(conn, edited["review_id"])
        assert stored is not None and stored["edited"] is True
        by_input = store.get_by_input(conn, review["input_sha256"])
        assert by_input is not None and by_input["review_id"] == edited["review_id"]
    finally:
        conn.close()


def test_apply_edits_only_touches_rewrites(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = good_review(sample_case, configured)
    rewrites = [dict(item) for item in review["model_output"]["rewrites"]]
    rewrites[0]["revised"] = "今天直播间到手价 69 元，买二送一，数量有限，先到先得。"
    edited = apply_edits(review, rewrites=rewrites)
    assert edited["edited"] is True
    assert edited["review_id"] != review["review_id"]
    assert edited["model_output"]["findings"] == review["model_output"]["findings"]
    assert edited["model_output"]["rewrites"][0]["revised"] == rewrites[0]["revised"]
    assert edited["gate"]["passed"] is True


def test_apply_edits_rejects_blacklisted_rewrite(
    sample_case: dict[str, Any], configured: Any
) -> None:
    review = good_review(sample_case, configured)
    rewrites = [dict(item) for item in review["model_output"]["rewrites"]]
    rewrites[0]["revised"] = "全网最低价，今天只要 69 元。"
    with pytest.raises(GateRejected):
        apply_edits(review, rewrites=rewrites)


def test_confirm_checks_digest(sample_case: dict[str, Any], configured: Any) -> None:
    review = good_review(sample_case, configured)
    confirmed = confirm_review(review)
    assert confirmed["status"] == "confirmed"
    tampered = dict(review)
    tampered["final_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        confirm_review(tampered)


def test_web_flow(sample_case: dict[str, Any], configured: Any) -> None:
    configured.answer(build_output(build_facts(sample_case)))
    client = TestClient(web_app)
    created = client.post("/reviews", json=sample_case)
    assert created.status_code == 200, created.text
    review = created.json()
    card = client.get(f"/reviews/{review['review_id']}/card")
    assert card.status_code == 200
    assert "原句与合规改写对照稿" in card.text
    listed = client.get("/reviews").json()
    assert listed and listed[0]["review_id"] == review["review_id"]
    edited = client.post(
        f"/reviews/{review['review_id']}/edits",
        json={"rewrites": review["model_output"]["rewrites"]},
    )
    assert edited.status_code == 200, edited.text
    confirmed = client.post(f"/reviews/{edited.json()['review_id']}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    assert client.get("/reviews/missing-id").status_code == 404


def test_web_reports_model_failure(sample_case: dict[str, Any], configured: Any) -> None:
    client = TestClient(web_app)
    configured.fail(500)
    response = client.post("/reviews", json=sample_case)
    assert response.status_code == 502


def test_cli_run_show_confirm(
    sample_case: dict[str, Any], configured: Any, tmp_path: Path
) -> None:
    case_path = tmp_path / "case.json"
    case_path.write_text(json.dumps(sample_case, ensure_ascii=False), encoding="utf-8")
    db = tmp_path / "reviews.sqlite3"
    configured.answer(build_output(build_facts(sample_case)))
    result = runner.invoke(app, ["run", "--input", str(case_path), "--db", str(db)])
    assert result.exit_code == 0, result.output
    conn = store.connect(db)
    try:
        review_id = store.list_reviews(conn)[0]["review_id"]
    finally:
        conn.close()
    shown = runner.invoke(app, ["show", "--review", review_id, "--db", str(db)])
    assert shown.exit_code == 0
    assert "原句与合规改写对照稿" in shown.output
    confirmed = runner.invoke(app, ["confirm", "--review", review_id, "--db", str(db)])
    assert confirmed.exit_code == 0, confirmed.output
