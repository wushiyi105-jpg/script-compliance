# 话术合规

生成 + 合规双用：把直播话术逐句过黑名单，程序算定命中位置、类别、严重度与处置，
运行时模型只在命中证据内改写，改写稿再用同一套规则复扫，产出「原句与合规改写对照稿」。

本仓是 `next40-20261210` 批次的第 16 个独立项目，服务电商/零售直播场景，不做通用聊天壳。

## 当前阶段

阶段 B 已完成：黑名单命中、必改/必删判定、模型改写、七类门禁、SQLite 保存、确认定稿、
CLI/Web 工作台与同 SHA 合成 HTTP 证据均已就位。真实模型效果另行评测，不在本仓声明。

## 核心模型任务

> 依据命中证据改写违规话术并经规则复核

正式产物：原句与合规改写对照稿

## 硬事实（程序算定）

六类黑名单规则，全部带类别、严重度、处置与依据标签：

| 规则 | 类别 | 严重度 | 处置 | 依据标签 |
| --- | --- | --- | --- | --- |
| RX-EXTREME | 极限词 | 高风险 | 改写 | 广告法第九条 |
| RX-MEDICAL | 医疗宣称 | 禁播 | 改写 | 广告法第十七条 |
| RX-ABSOLUTE | 绝对化承诺 | 高风险 | 改写 | 广告法第二十八条 |
| RX-PRICE | 价格误导 | 高风险 | 改写 | 价格法第十四条 |
| RX-PRIVATE | 私下交易 | 禁播 | 删除 | 平台直播营销规范 5.3 |
| RX-DISPARAGE | 贬低竞品 | 高风险 | 改写 | 反不正当竞争法第八条 |

- 扫描做 NFKC + 小写归一化，长词优先、互不重叠，输出起止位置与命中编号 `H-行号-序号`。
- 每行必改 / 必删 / 无需改写由命中处置决定；禁播级单独计数。
- 数字事实（价格、立减、发货时效）登记在行上，改写必须原样保留，不得新增原句没有的数字。
- 样例：12 句台词、14 处命中、9 句违规（必改 8、必删 1）、禁播级 3 句、合规率 25%。

## 模型输出（四键）

`summary`（80-500 字）、`findings`（逐行结论，含命中编号、严重度、处置、20-160 字说明）、
`rewrites`（必改必删行逐条改写，删除行留空）、`checklist`（按依据标签给主播可执行提示）。
缺配置、超时、非 2xx、非 JSON、缺键/多键一律显式失败，不落正式结果。

## 七类门禁（18 项）

- G1 结构：四键长度、字段集合与类型。
- G2 覆盖：findings 覆盖全部台词；rewrites 恰好覆盖必改必删行；checklist 覆盖全部命中依据。
- G3 一致：结论、严重度、处置与程序逐行一致，禁播行不得判为通过。
- G4 证据：命中编号必须属于本行；删除词与依据限本行；说明文字数字可回溯；改写保留原句数字且不跨行借用。
- G5 复核：改写稿重新过同一套黑名单，必须零命中；必删行必须留空；改写长度 5-120 字。
- G6 引用：行号与依据标签均可解析。
- G7 禁用：不得教规避审核（拼音、谐音、加空格、拆字），不得声称平台已审核或官方认可。

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m script_compliance intake --input examples/script-compliance-case.json --out draft.json
export LLM_BASE_URL=http://127.0.0.1:8000/v1 LLM_MODEL=your-model LLM_API_KEY=local
python -m script_compliance run --input examples/script-compliance-case.json
uvicorn script_compliance.iface.web:app --reload
```

CLI：`intake / run / show / export / revise / confirm / history / doctor`；
`run` 调用模型并过门禁，`revise` 只替换改写稿并重跑门禁，`confirm` 校验摘要后定稿。

Web：`GET /`、`POST /intake`、`POST /reviews`、`GET /reviews`、`GET /reviews/{id}`、
`GET /reviews/{id}/card`、`POST /reviews/{id}/edits`、`POST /reviews/{id}/confirm`、
`GET /sample`、`GET /healthz`。工作台可载入样例、运行复核、逐行改写、重跑门禁、确认定稿。

SQLite 按 `(case_id, input_sha256)` upsert；改写生成新 `SC-` 编号，已确认不可再改写。

## 目录

```text
script_compliance/
  domain/       spec / facts / model / gate / render / store / engine
  iface/        Typer CLI / FastAPI Web
  templates/    Web 工作台
examples/       合成输入
docs/           能力边界、构建状态、商用标准
tests/          规则、模型、门禁与全流程测试（合成 HTTP，不连真实模型）
```

## 开发边界

- Python 3.10+；运行时依赖与开发依赖分开。
- 不在仓库内提交真实 Key；`.env.example` 仅列变量名。
- 本地只做 ruff、编译与合成 HTTP 冒烟；完整测试与证据由远端 CI 在 3.10 / 3.12 双版本执行。
- 黑名单为依据标签的工程化摘要，不替代法务意见；正式上线须按地区与平台规则替换词表并标注版本。

## 作者

罗之之 · GitHub @wushiyi105-jpg · 15071889700
