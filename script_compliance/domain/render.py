"""Markdown rendering of the original-versus-compliant comparison sheet."""
from __future__ import annotations

from typing import Any


def render_sheet(review: dict[str, Any]) -> str:
    facts = review["hard_facts"]
    output = review.get("model_output") or {}
    counts = facts["counts"]
    findings = {
        item.get("line_id"): item for item in output.get("findings", []) if isinstance(item, dict)
    }
    rewrites = {
        item.get("line_id"): item for item in output.get("rewrites", []) if isinstance(item, dict)
    }
    lines: list[str] = []
    lines.append(f"# 原句与合规改写对照稿 · {review.get('case_id', '')}")
    lines.append("")
    lines.append(
        f"直播间：{facts['room']['platform']}｜类目：{facts['room']['category']}"
        f"｜商品：{facts['product']['name']}（{facts['product']['category']}）"
    )
    refs = "、".join(item["name"] + " " + item["version"] for item in review["source_refs"])
    lines.append(f"依据来源：{refs}")
    lines.append("")
    lines.append("## 一、总览")
    lines.append("")
    lines.append(
        f"- 台词 {counts['lines']} 句｜命中 {counts['hits']} 处"
        f"｜违规 {counts['violating_lines']} 句"
        f"｜必改 {counts['rewrite_lines']} 句｜必删 {counts['delete_lines']} 句"
    )
    lines.append(
        f"- 禁播级 {counts['by_severity'].get('禁播', 0)} 处"
        f"｜高风险 {counts['by_severity'].get('高风险', 0)} 处"
        f"｜合规率 {counts['compliance_rate']:.0%}"
    )
    if counts["by_category"]:
        detail = "、".join(
            f"{name} {count} 处" for name, count in sorted(counts["by_category"].items())
        )
        lines.append(f"- 类别分布：{detail}")
    lines.append("")
    if output.get("summary"):
        lines.append("## 二、结论")
        lines.append("")
        lines.append(output["summary"])
        lines.append("")
    lines.append("## 三、原句与合规改写对照")
    lines.append("")
    lines.append("| 行号 | 说话人 | 原句 | 命中 | 严重度 | 处置 | 合规改写 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for line in facts["lines"]:
        item = rewrites.get(line["line_id"])
        finding = findings.get(line["line_id"], {})
        revised = item.get("revised", "") if item else ""
        if line["required_action"] == "删除":
            shown = "（删除，不再播报）"
        elif revised:
            shown = revised.replace("|", "／")
        else:
            shown = "—"
        terms = "、".join(line["terms"]) if line["terms"] else "无"
        lines.append(
            f"| {line['line_id']} | {line['speaker']} | {line['text'].replace('|', '／')} "
            f"| {terms} | {line['max_severity'] or '—'} "
            f"| {finding.get('action', line['required_action'])} | {shown} |"
        )
    lines.append("")
    lines.append("## 四、命中证据明细")
    lines.append("")
    lines.append("| 命中编号 | 行号 | 命中词 | 类别 | 依据 | 位置 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for line in facts["lines"]:
        for hit in line["hits"]:
            lines.append(
                f"| {hit['hit_id']} | {line['line_id']} | {hit['term']} | {hit['category']} "
                f"| {hit['rule_ref']} | {hit['start']}-{hit['end']} |"
            )
    lines.append("")
    lines.append("## 五、复核意见")
    lines.append("")
    for line in facts["lines"]:
        item = findings.get(line["line_id"], {})
        lines.append(f"- **{line['line_id']}**：{item.get('note', '（未给出说明）')}")
    lines.append("")
    lines.append("## 六、合规核对清单")
    lines.append("")
    for item in output.get("checklist", []):
        lines.append(f"- **{item.get('rule_ref', '')}**：{item.get('statement', '')}")
    lines.append("")
    lines.append("## 七、核对信息")
    lines.append("")
    lines.append(f"- 复核编号：{review.get('review_id', '')}｜状态：{review.get('status', '')}")
    lines.append(
        f"- 台词 {counts['lines']} 句｜命中 {counts['hits']} 处"
        f"｜门禁 {len((review.get('gate') or {}).get('checks', []))} 项"
    )
    lines.append(
        f"- 原模型稿：{review.get('original_output_sha256', '')[:12]}｜"
        f"编辑终稿：{review.get('model_output_sha256', '')[:12]}｜"
        f"编辑条数：{len(review.get('edit_log') or [])}"
    )
    lines.append(
        f"- 摘要：input {review['input_sha256'][:8]} / facts {review['hard_facts_sha256'][:8]} / "
        f"original {review.get('original_output_sha256', '')[:8]} / "
        f"output {review['model_output_sha256'][:8]} / final {review['final_sha256'][:8]}"
    )
    lines.append("")
    lines.append(
        "黑名单命中、位置、严重度、处置与依据均由程序算定；"
        "模型只在命中证据范围内改写，并经同一套规则重新扫描复核。"
    )
    return "\n".join(lines)
