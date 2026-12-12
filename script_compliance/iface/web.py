"""FastAPI entry point for script-compliance."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from script_compliance import __version__
from script_compliance.domain import ai_settings, store
from script_compliance.domain.engine import (
    CaseValidationError,
    GateRejected,
    apply_edits,
    build_draft,
    confirm_review,
    run_agent_review,
    run_review,
)
from script_compliance.domain.model import ModelError
from script_compliance.domain.plan import PlanError

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "script-compliance-case.json"

app = FastAPI(title="话术合规", version=__version__)
templates = Jinja2Templates(directory=str(PACKAGE / "templates"))
app.mount("/static", StaticFiles(directory=str(PACKAGE / "static")), name="static")


class SettingsBody(BaseModel):
    base_url: str
    model: str
    api_key: str | None = None


def db_path() -> Path:
    return store.db_path()


def _load(review_id: str) -> dict[str, Any]:
    conn = store.connect(db_path())
    try:
        review = store.get_review(conn, review_id)
    finally:
        conn.close()
    if review is None:
        raise HTTPException(status_code=404, detail="复核不存在")
    return review


def _page(request: Request, name: str, title: str, **extra: Any) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name=name,
        context={
            "title": title,
            "version": __version__,
            "model_task": "依据命中证据改写违规话术并经规则复核",
            "artifact": "原句与合规改写对照稿",
            "difference": "先扫黑名单，再让模型在证据内改写",
            **extra,
        },
    )


@app.get("/", response_class=HTMLResponse)
def landing(request: Request) -> HTMLResponse:
    return _page(request, "landing.html", "话术合规 · 原句与改写对照")


@app.get("/workbench", response_class=HTMLResponse)
def workbench(request: Request) -> HTMLResponse:
    return _page(request, "workbench.html", "工作台 · 话术合规")


@app.get("/detail/{review_id}", response_class=HTMLResponse)
def detail_page(request: Request, review_id: str) -> HTMLResponse:
    return _page(request, "detail.html", "对照稿详情 · 话术合规", review_id=review_id)


@app.get("/method", response_class=HTMLResponse)
def method_page(request: Request) -> HTMLResponse:
    return _page(request, "method.html", "复核方法 · 话术合规")


@app.get("/assistant", response_class=HTMLResponse)
def assistant_page(request: Request) -> HTMLResponse:
    return _page(request, "assistant.html", "模型助手 · 话术合规")


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    return _page(request, "settings.html", "模型设置 · 话术合规")


@app.get("/about", response_class=HTMLResponse)
def about_page(request: Request) -> HTMLResponse:
    return _page(request, "about.html", "可靠性说明 · 话术合规")


@app.get("/sample")
def sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/reviews")
def create_review(case: dict[str, Any]) -> dict[str, Any]:
    try:
        review = run_review(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelError as exc:
        raise HTTPException(status_code=502, detail=f"模型失败：{exc}") from exc
    except GateRejected as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": "模型输出未通过门禁", "failures": exc.report["failures"]},
        ) from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, review)
    finally:
        conn.close()
    return review


@app.post("/agent/reviews")
def create_agent_review(case: dict[str, Any]) -> dict[str, Any]:
    ai_settings.apply_env()
    try:
        review = run_agent_review(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelError as exc:
        raise HTTPException(status_code=502, detail=f"模型失败：{exc}") from exc
    except GateRejected as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": "模型输出未通过门禁", "failures": exc.report["failures"]},
        ) from exc
    except PlanError as exc:
        raise HTTPException(status_code=409, detail=f"规划被拒绝：{exc}") from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, review)
    finally:
        conn.close()
    return review


@app.get("/reviews")
def list_reviews() -> list[dict[str, Any]]:
    conn = store.connect(db_path())
    try:
        return store.list_reviews(conn)
    finally:
        conn.close()


@app.get("/reviews/{review_id}")
def get_review(review_id: str) -> dict[str, Any]:
    return _load(review_id)


@app.get("/reviews/{review_id}/card", response_class=PlainTextResponse)
def get_card(review_id: str) -> str:
    return _load(review_id)["comparison_markdown"]


@app.post("/reviews/{review_id}/edits")
def edit_review(review_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    review = _load(review_id)
    try:
        edited = apply_edits(review, rewrites=payload.get("rewrites"))
    except (GateRejected, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, edited)
    finally:
        conn.close()
    return edited


@app.post("/reviews/{review_id}/confirm")
def confirm(review_id: str) -> dict[str, Any]:
    review = _load(review_id)
    try:
        confirmed = confirm_review(review)
    except (ValueError, PlanError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    conn = store.connect(db_path())
    try:
        store.save_review(conn, confirmed)
    finally:
        conn.close()
    return {"review_id": confirmed["review_id"], "status": confirmed["status"]}


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return ai_settings.settings_view()


@app.post("/api/settings")
def put_settings(body: SettingsBody) -> dict[str, Any]:
    try:
        return ai_settings.save_settings(body.base_url, body.model, body.api_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/settings/probe")
def probe_settings() -> dict[str, Any]:
    try:
        return ai_settings.probe_saved()
    except ModelError as exc:
        raise HTTPException(status_code=502, detail=f"探测失败：{exc}") from exc


@app.post("/api/settings/clear-key")
def clear_settings_key() -> dict[str, Any]:
    return ai_settings.clear_key()


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
