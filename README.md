# 话术合规

生成 + 合规双用：把直播话术逐句过黑名单，程序算定命中位置、类别、严重度与处置，
运行时模型只在命中证据内改写，改写稿再用同一套规则复扫，产出「原句与合规改写对照稿」。

本仓是 `next40-20261210` 批次的第 16 个独立项目，服务电商/零售直播场景，不做通用聊天壳。

## 当前阶段

阶段 C 已完成：在阶段 B 的规则命中与 18 项门禁之上，补 7 个只读证据工具、
tool-or-final 规划（最多 5 步，final 前必须成功读证）、确认时从原始 case 重建事实与草稿、
逐工具重放成功/失败观测、唯一末步 final 绑定原模型稿、编辑原稿/终稿双 SHA 与 before/after 日志、
实时 BYOK 本机设置、7 页 UI、9 张桌面/移动截图与 85 分自检。0.4.1 为 `SC-R1/R2/R3` 整改轮。
真实模型效果另行评测，不在本仓声明。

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

## 证据规划（tool-or-final）

模型先做规划，每次只输出一个决定：

- 查证据：`compliance_overview`、`line_detail`、`rule_detail`、`hit_detail`、
  `severity_detail`、`category_detail`、`source_lookup` 共 7 个只读工具；
- 收口：输出四键正式结果，直接走同一套 18 项门禁。

最多 5 步，final 前至少成功调用一个工具。每条观测带 SHA-256；工具成功步重算观测内容与摘要，
失败步重放同一 `Type: message`，异常步必须为空观测；plan 必须有且仅有一个 final 且为末步，
final 输出逐字等于原模型稿。B 阶段（直接四键）禁止 plan，C 阶段（Agent）缺少 plan 拒绝确认。
规划轨迹、工具顺序、摘要链与解释写入对照稿并可在详情页查看。

## 编辑与确认

原模型稿永久保留；人工改写只允许改 `rewrites`，另存终稿、`original_output_sha256`、
`model_output_sha256`、`edited_output_sha256` 与 before/after 日志。确认时从原模型稿按日志重放，
逐字比对终稿，原稿与终稿都必须重过 18 项门禁；无实际变化不生成新版本。确认后不可再改写，
再次确认会重新校验全部摘要与 Markdown，任一篡改均拒绝。

## BYOK 与页面

设置页把地址、模型名与密钥写入本机 SQLite 单行表，密钥加 nonce 封印，响应只回末四位；
每次业务调用、Agent 规划与 probe 都实时解析 `effective_config`：外部非空环境字段优先，
空字段才回退到 SQLite。清除密钥只清保存值，不删除外部环境变量，也不会继续发送旧 Bearer。
7 页：`/` 落地、`/workbench` 工作台、`/detail/{id}` 对照稿详情、`/method` 方法、
`/assistant` 模型助手、`/settings` 设置、`/about` 可靠性。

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
python -m script_compliance agent --input examples/script-compliance-case.json
uvicorn script_compliance.iface.web:app --reload
```

CLI：`intake / run / agent / show / export / revise / confirm / history / doctor / settings-show / settings-set / settings-clear / settings-probe`；
`agent` 先查证据再出对照稿，`run` 直接四键，`revise` 只替换改写稿并重跑门禁，`confirm` 校验摘要后定稿。

Web：`GET /`、`GET /workbench`、`GET /detail/{id}`、`GET /method`、`GET /assistant`、
`GET /settings`、`GET /about`、`POST /agent/reviews`、`GET /api/settings`、`POST /api/settings`、
`POST /api/settings/probe`、`POST /api/settings/clear-key`，并保留阶段 B 的
`POST /intake`、`POST /reviews`、`GET /reviews`、`GET /reviews/{id}`、`GET /reviews/{id}/card`、
`POST /reviews/{id}/edits`、`POST /reviews/{id}/confirm`、`GET /sample`、`GET /healthz`。
工作台可载入样例、查证据生成、查看规划轨迹、打开详情、改写、确认定稿。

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

Seraphina Quinn · GitHub @wushiyi105-jpg · MarlysVervaeke@outlook.com
