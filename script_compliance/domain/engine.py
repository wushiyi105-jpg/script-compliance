"""Orchestration for script-compliance: intake → blacklist facts → model → gates → sheet."""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from script_compliance.domain.facts import build_facts
from script_compliance.domain.gate import GateRejected, check_output, require_pass
from script_compliance.domain.model import ModelConfig, Transport, call_model, config_from_env
from script_compliance.domain.render import render_sheet
from script_compliance.domain.spec import (
    ARTIFACT_KIND,
    MODEL_TASK,
    CaseValidationError,
    canonical_digest,
    load_case,
    validate_case,
)

CST = timezone(timedelta(hours=8))


def now_text() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def _digest(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_draft(case: dict[str, Any]) -> dict[str, Any]:
    """Stage-A compatible draft: validated shell with blacklist facts and no model output."""
    validate_case(case)
    facts = build_facts(case)
    counts = facts["counts"]
    return {
        "schema_version": "0.2",
        "case_id": case["case_id"].strip(),
        "status": "model_pending",
        "stage": "bootstrap",
        "artifact_kind": ARTIFACT_KIND,
        "model_task": MODEL_TASK,
        "input_sha256": canonical_digest(case),
        "hard_fact_summary": {
            "lines": counts["lines"],
            "hits": counts["hits"],
            "violating_lines": counts["violating_lines"],
            "rewrite_lines": counts["rewrite_lines"],
            "delete_lines": counts["delete_lines"],
            "compliance_rate": counts["compliance_rate"],
        },
        "source_refs": [
            {"name": item["name"].strip(), "version": item["version"].strip()}
            for item in case["sources"]
        ],
        "notice": (
            "阶段 A 仅完成输入校验与黑名单命中测算；"
            "合规改写与核对清单必须由运行时模型生成并通过规则复核。"
        ),
    }


def _assemble(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    report: dict[str, Any],
    edited: bool,
) -> dict[str, Any]:
    input_sha = canonical_digest(case)
    facts_sha = _digest(facts)
    model_sha = _digest(output)
    final_sha = _digest(
        {
            "input": input_sha,
            "facts": facts_sha,
            "output": model_sha,
            "edited": edited,
            "gate": report["passed"],
        }
    )
    review = {
        "schema_version": "0.2",
        "review_id": f"SC-{final_sha[:12].upper()}",
        "case_id": case["case_id"].strip(),
        "title": case["title"].strip(),
        "status": "validated",
        "stage": "B",
        "artifact_kind": ARTIFACT_KIND,
        "model_task": MODEL_TASK,
        "input_sha256": input_sha,
        "hard_facts_sha256": facts_sha,
        "model_output_sha256": model_sha,
        "final_sha256": final_sha,
        "edited": edited,
        "created_at": now_text(),
        "source_refs": [
            {"name": item["name"].strip(), "version": item["version"].strip()}
            for item in case["sources"]
        ],
        "hard_facts": facts,
        "model_output": output,
        "gate": report,
    }
    review["comparison_markdown"] = render_sheet(review)
    return review


def run_review(
    case: dict[str, Any],
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    validate_case(case)
    facts = build_facts(case)
    cfg = config if config is not None else config_from_env()
    output, requests = call_model(case, facts, config=cfg, transport=transport)
    report = check_output(output, facts)
    require_pass(report)
    review = _assemble(case, facts, output, report, edited=False)
    review["model_meta"] = {
        "base_url": cfg.base_url,
        "model": cfg.model,
        "http_requests": requests,
        "temperature": 0,
    }
    return review


def apply_edits(
    review: dict[str, Any], rewrites: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Only the compliant rewrites may be edited; findings and evidence stay owned."""
    if review.get("status") == "confirmed":
        raise ValueError("已确认的对照稿不可再改写")
    output = copy.deepcopy(review["model_output"])
    if rewrites is not None:
        if not isinstance(rewrites, list) or not all(isinstance(item, dict) for item in rewrites):
            raise ValueError("rewrites 必须是对象数组")
        output["rewrites"] = [
            {
                "line_id": str(item.get("line_id", "")),
                "original": str(item.get("original", "")),
                "revised": str(item.get("revised", "")),
                "removed_terms": [str(value) for value in item.get("removed_terms", [])],
                "rule_refs": [str(value) for value in item.get("rule_refs", [])],
            }
            for item in rewrites
        ]
    report = check_output(output, review["hard_facts"])
    require_pass(report)
    edited = {
        **review,
        "status": "validated",
        "edited": True,
        "model_output": output,
        "gate": report,
        "updated_at": now_text(),
    }
    model_sha = _digest(output)
    final_sha = _digest(
        {
            "input": edited["input_sha256"],
            "facts": edited["hard_facts_sha256"],
            "output": model_sha,
            "edited": True,
            "gate": True,
        }
    )
    edited["final_sha256"] = final_sha
    edited["model_output_sha256"] = model_sha
    edited["review_id"] = f"SC-{final_sha[:12].upper()}"
    edited["comparison_markdown"] = render_sheet(edited)
    return edited


def confirm_review(review: dict[str, Any]) -> dict[str, Any]:
    if review.get("status") == "confirmed":
        return review
    recomputed = _digest(
        {
            "input": review["input_sha256"],
            "facts": review["hard_facts_sha256"],
            "output": _digest(review["model_output"]),
            "edited": bool(review.get("edited")),
            "gate": bool(review["gate"]["passed"]),
        }
    )
    if recomputed != review["final_sha256"]:
        raise ValueError("内容摘要与确认记录不一致，拒绝确认")
    confirmed = copy.deepcopy(review)
    confirmed["status"] = "confirmed"
    confirmed["confirmed_at"] = now_text()
    confirmed["comparison_markdown"] = render_sheet(confirmed)
    return confirmed


__all__ = [
    "CaseValidationError",
    "GateRejected",
    "apply_edits",
    "build_draft",
    "confirm_review",
    "load_case",
    "now_text",
    "run_review",
]
