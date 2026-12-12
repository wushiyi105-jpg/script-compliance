"""Typer command line for script-compliance."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from script_compliance import __version__
from script_compliance.domain import ai_settings, store
from script_compliance.domain.engine import (
    CaseValidationError,
    GateRejected,
    PlanError,
    apply_edits,
    build_draft,
    confirm_review,
    load_case,
    run_agent_review,
    run_review,
)
from script_compliance.domain.model import ModelError

app = typer.Typer(help="话术合规：黑名单命中与合规改写对照稿")
console = Console()


def default_db() -> Path:
    return store.db_path()


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Validate a case and write a model-pending draft with blacklist facts."""
    try:
        case = load_case(input_path)
        draft = build_draft(case)
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = draft["hard_fact_summary"]
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print(
        f"台词 {summary['lines']} 句，命中 {summary['hits']} 处，"
        f"违规 {summary['violating_lines']} 句，合规率 {summary['compliance_rate']:.0%}"
    )
    console.print("状态：model_pending（阶段 A，尚未调用模型）")


@app.command()
def run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", dir_okay=False)] = None,
) -> None:
    """Call the runtime model, run seven gate families and persist the sheet."""
    ai_settings.apply_env()
    try:
        case = load_case(input_path)
        review = run_review(case)
    except CaseValidationError as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    except (ModelError, GateRejected) as exc:
        console.print(f"[red]模型失败或门禁未通过：{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(db or default_db())
    try:
        store.save_review(conn, review)
    finally:
        conn.close()
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    counts = review["hard_facts"]["counts"]
    console.print(f"[green]复核 {review['review_id']} 已生成[/green]")
    console.print(
        f"台词 {counts['lines']} 句｜命中 {counts['hits']} 处｜违规 {counts['violating_lines']} 句"
        f"｜门禁 {len(review['gate']['checks'])} 项全过"
    )


@app.command()
def agent(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o", dir_okay=False)] = None,
) -> None:
    """Call the runtime planner: read evidence tools first, then emit the gated sheet."""
    ai_settings.apply_env()
    try:
        case = load_case(input_path)
        review = run_agent_review(case)
    except CaseValidationError as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    except (ModelError, GateRejected, PlanError) as exc:
        console.print(f"[red]模型失败、规划越界或门禁未通过：{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(db or default_db())
    try:
        store.save_review(conn, review)
    finally:
        conn.close()
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    plan = review["agent_plan"]
    counts = review["hard_facts"]["counts"]
    console.print(f"[green]复核 {review['review_id']} 已生成[/green]")
    console.print(
        f"台词 {counts['lines']} 句｜命中 {counts['hits']} 处｜违规 {counts['violating_lines']} 句"
        f"｜{plan['step_count']} 步 {plan['tool_calls']} 工具"
        f"｜门禁 {len(review['gate']['checks'])} 项全过"
    )


def _load(db: Path, review_id: str) -> dict:
    conn = store.connect(db)
    try:
        review = store.get_review(conn, review_id)
    finally:
        conn.close()
    if review is None:
        console.print(f"[red]未找到复核：{review_id}[/red]")
        raise typer.Exit(1)
    return review


@app.command()
def show(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Print the stored comparison sheet."""
    review = _load(db or default_db(), review_id)
    console.print(review["comparison_markdown"])


@app.command()
def export(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Export the markdown comparison sheet."""
    review = _load(db or default_db(), review_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(review["comparison_markdown"] + "\n", encoding="utf-8")
    console.print(f"[green]已导出：{out}[/green]")


@app.command()
def revise(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    rewrites_file: Annotated[Path, typer.Option("--rewrites", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Replace compliant rewrites (gates re-run) and store a new version."""
    target = db or default_db()
    review = _load(target, review_id)
    payload = json.loads(rewrites_file.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("rewrites")
    try:
        edited = apply_edits(review, rewrites=payload)
    except (GateRejected, ValueError) as exc:
        console.print(f"[red]改写未通过门禁：{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(target)
    try:
        store.save_review(conn, edited)
    finally:
        conn.close()
    console.print(f"[green]已生成新版本：{edited['review_id']}[/green]")


@app.command()
def confirm(
    review_id: Annotated[str, typer.Option("--review", "-r")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Confirm a stored comparison sheet after digest verification."""
    target = db or default_db()
    review = _load(target, review_id)
    try:
        confirmed = confirm_review(review)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(3) from exc
    conn = store.connect(target)
    try:
        store.save_review(conn, confirmed)
    finally:
        conn.close()
    console.print(f"[green]已确认：{confirmed['review_id']}[/green]")


@app.command()
def history(
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
    limit: Annotated[int, typer.Option("--limit")] = 20,
) -> None:
    """List stored comparison sheets."""
    conn = store.connect(db or default_db())
    try:
        items = store.list_reviews(conn, limit=limit)
    finally:
        conn.close()
    table = Table("复核编号", "状态", "台词", "命中", "违规", "合规率")
    for item in items:
        table.add_row(
            item["review_id"],
            item["status"],
            str(item["lines"]),
            str(item["hits"]),
            str(item["violating"]),
            f"{item['compliance_rate']:.0%}",
        )
    console.print(table)


@app.command(name="settings-show")
def settings_show() -> None:
    """Show saved model settings; the API key is always masked."""
    view = ai_settings.settings_view()
    console.print(f"source={view['source']}")
    console.print(f"base_url={view['base_url'] or '(empty)'}")
    console.print(f"model={view['model'] or '(empty)'}")
    console.print(f"key={view['key_masked'] or '(empty)'}")
    console.print(f"updated_at={view['updated_at'] or '(empty)'}")


@app.command(name="settings-set")
def settings_set(
    base_url: Annotated[str, typer.Option("--base-url")],
    model: Annotated[str, typer.Option("--model")],
    api_key: Annotated[str | None, typer.Option("--api-key")] = None,
) -> None:
    """Persist base url, model and optional API key in local SQLite."""
    try:
        view = ai_settings.save_settings(base_url, model, api_key)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc
    console.print(f"[green]已保存：{view['base_url']} {view['model']} {view['key_masked']}[/green]")


@app.command(name="settings-clear")
def settings_clear() -> None:
    """Clear the stored API key, keeping base url and model."""
    view = ai_settings.clear_key()
    console.print(f"[green]已清除密钥；当前 key={view['key_masked'] or '(empty)'}[/green]")


@app.command(name="settings-probe")
def settings_probe() -> None:
    """Probe the saved model with a minimal JSON request."""
    try:
        result = ai_settings.probe_saved()
    except ModelError as exc:
        console.print(f"[red]探测失败：{exc}[/red]")
        raise typer.Exit(3) from exc
    console.print(f"[green]探测成功：{result}[/green]")


@app.command()
def doctor() -> None:
    """Report package, sample and model configuration availability."""
    root = Path(__file__).resolve().parents[2]
    sample = root / "examples" / "script-compliance-case.json"
    console.print(f"package=script_compliance version={__version__}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    configured = bool(os.environ.get("LLM_BASE_URL")) and bool(os.environ.get("LLM_MODEL"))
    console.print(f"model_config={'ok' if configured else 'missing'}")
    if not sample.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
