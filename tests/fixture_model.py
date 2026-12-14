"""Build gate-compliant model answers from blacklist facts (synthetic fixtures only)."""
from __future__ import annotations

from typing import Any

REVISED = {
    "L-02": "今天直播间到手价 69 元，买二送一，数量有限。",
    "L-03": "这款洁面乳主打温和清洁，帮助带走多余油脂，适合日常使用。",
    "L-04": "我们的洁面乳在同类产品中口碑不错，品质有保障。",
    "L-06": "日常价 199 元，今天直播间立减 130 元，到手更划算。",
    "L-07": "效果因人而异，不满意可按平台规则申请退换。",
    "L-08": "",
    "L-09": "每款洁面都有自己的配方思路，我们的产品主打温和清洁。",
    "L-10": "孕期使用前建议先做局部试用，如有不适请暂停使用。",
    "L-11": "本场活动按平台公示的时段进行，具体以页面公示为准。",
}

REVISED_B = {
    "L-02": "直播间到手价 69 元，买二送一，库存有限。",
    "L-03": "这款洁面乳侧重温和清洁，帮助减少多余油脂，适合日常护理。",
    "L-04": "我们的洁面乳口碑不错，品质有保障，适合日常使用。",
    "L-06": "日常价 199 元，直播间立减 130 元，到手更实惠。",
    "L-07": "效果因人而异，不满意可依平台规则申请退换。",
    "L-08": "",
    "L-09": "每个洁面品牌都有自己的配方思路，我们的产品侧重温和清洁。",
    "L-10": "孕期使用前建议先做局部测试，如有不适请暂停使用。",
    "L-11": "本场活动按平台公示时段进行，具体以页面信息为准。",
}

STATEMENTS = {
    "广告法第九条": "不使用最高级、绝对化用语描述商品，改讲可验证的材质与使用感受。",
    "广告法第十七条": "非医疗商品不谈治疗、根治或功效，只描述清洁与使用体验。",
    "广告法第二十八条": "不承诺无效退款等无法兑现的结果，售后一律按平台规则说明。",
    "价格法第十四条": "价格比较要有真实依据，划线价与限时表述必须与页面公示一致。",
    "平台直播营销规范 5.3": "所有交易留在平台内完成，不引导加微信或线下转账。",
    "反不正当竞争法第八条": "不贬低同类商品或品牌，只陈述自身配方与适用人群。",
}

STATEMENTS_B = {
    "广告法第九条": "描述商品时避免最高级和绝对化表达，优先说明可核查的材质与体验。",
    "广告法第十七条": "普通清洁商品不宣称治疗或功效，只陈述清洁用途与适用人群。",
    "广告法第二十八条": "售后承诺按平台规则执行，不作无效退款等无法兑现的保证。",
    "价格法第十四条": "价格对比要保留页面依据，划线价与活动时段必须与公示一致。",
    "平台直播营销规范 5.3": "交易和付款都在平台内完成，不引导私聊、加微信或线下转账。",
    "反不正当竞争法第八条": "不评价或贬低同类品牌，只介绍自身配方与适用场景。",
}


def _note(line: dict[str, Any], variant: int) -> str:
    if not line["hits"]:
        return f"{line['line_id']} 未命中黑名单，表述可保留，播报时按原句执行。"
    terms = "、".join(line["terms"])
    refs = "、".join(line["rule_refs"])
    suffix = "（第二组口径，硬事实不变）" if variant else ""
    return (
        f"{line['line_id']} 命中{terms}，依据{refs}，"
        f"程序要求{line['required_action']}，改写需保留原句数字。{suffix}"
    )


def build_output(facts: dict[str, Any], variant: int = 0) -> dict[str, Any]:
    findings = []
    rewrites = []
    refs: set[str] = set()
    revised_map = REVISED_B if variant else REVISED
    for line in facts["lines"]:
        findings.append(
            {
                "line_id": line["line_id"],
                "hit_ids": list(line["hit_ids"]),
                "verdict": line["verdict"],
                "severity": line["max_severity"] or "",
                "action": line["required_action"],
                "note": _note(line, variant),
            }
        )
        if line["required_action"] == "无需改写":
            continue
        rewrites.append(
            {
                "line_id": line["line_id"],
                "original": line["text"],
                "revised": revised_map[line["line_id"]],
                "removed_terms": list(line["terms"]),
                "rule_refs": list(line["rule_refs"]),
            }
        )
        refs.update(line["rule_refs"])
    counts = facts["counts"]
    summary = (
        f"本批 {counts['lines']} 句直播话术共命中 {counts['hits']} 处，涉及 "
        f"{counts['violating_lines']} 句，其中禁播级 {counts['by_severity'].get('禁播', 0)} 处、"
        f"必删 {counts['delete_lines']} 句。极限词与价格误导集中在促销口播，"
        "医疗宣称与私下交易风险最高，需要先删后补。改写统一改为可核验的清洁体验与售后规则表述，"
        "保留价格、立减与发货时效等数字事实，删除站外交易引导，复核后再交主播使用。"
    )
    if variant:
        summary += "本版采用第二组合法表述，不改变任何硬事实。"
    statements = STATEMENTS_B if variant else STATEMENTS
    checklist = [
        {"rule_ref": ref, "statement": statements[ref]} for ref in sorted(refs)
    ]
    return {"summary": summary, "findings": findings, "rewrites": rewrites, "checklist": checklist}