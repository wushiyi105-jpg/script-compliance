# Changelog

## 0.4.1 - 2026-12-14

- 修复 SC-R1：持久化原始 `case`，确认时从 case 重建 input / hard facts / draft；B 阶段禁止 plan，C 阶段必须携带 plan。
- 修复 SC-R1：plan 校验连续步序、成功/失败工具观测重放、唯一末步 final 且绑定原模型稿；确认时校验 plan 摘要、解释、调用信息、final 与 Markdown。
- 修复 SC-R1：`apply_edits` 保留原模型稿、原稿/终稿双 SHA 与 before/after 日志；确认时从原稿按日志重放并逐字比对终稿，无实际变化不制造新版本。
- 修复 SC-R2：业务、设置与 probe 每次实时解析 `effective_config`；外部非空环境字段优先，清除 Key 只清 SQLite 保存值，不再复用旧 Bearer。
- 修复 SC-R3：新增实际 Agent、双合法 base、合法编辑、失败恢复、live BYOK 与 15 文件原始字节 manifest 证据；CI 增加 `test-evidence` artifact。
- 兼容 0.4.0 阶段 C 能力与 7 页 UI；不改变样例、门禁和业务口径。

## 0.4.0 - 2026-12-12

- 阶段 C：7 个只读证据工具（总览、台词、规则、命中、严重度、类别、来源）。
- tool-or-final 规划：最多 5 步，final 前必须成功读证；观测带 SHA-256。
- 确认时逐工具重放内容与 SHA，并重跑 18 项门禁、校验五段摘要。
- BYOK 本机 SQLite 设置、密钥封印与末四位掩码；CLI 新增 agent 与四个 settings 命令。
- 7 页 UI、工作台/详情/助手/设置脚本、9 张桌面与移动截图；样例结果与阶段 B 证据保持不变。

## 0.2.0 - 2026-12-11

- 阶段 B：六类黑名单逐行扫描（长词优先、互不重叠、位置与命中编号），必改/必删/通过判定，
  按类别与严重度汇总。
- 运行时模型四键输出（summary / findings / rewrites / checklist），缺配置、超时、非 2xx、
  非 JSON 一律显式失败。
- 七类门禁 18 项：结构、覆盖、程序一致性、证据回溯、数字保留、规则复扫、规避手段拦截。
- SQLite 保存与改写版本、确认摘要校验；CLI 八命令与 Web 工作台闭环。
- 12 句合成话术样例、规则/模型/门禁/全流程测试、双版本 CI 与合成 HTTP 证据。

## 0.1.0 - 2026-12-10

- 阶段 A 原创骨架、输入样例、契约测试与基础 CI。
