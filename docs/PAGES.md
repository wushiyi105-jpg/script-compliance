# 页面说明

| 路径 | 页面 | 内容 |
| --- | --- | --- |
| `/` | 落地页 | 定位、7 个工具、5 步上限、18 项门禁、四步流程 |
| `/workbench` | 工作台 | 载入/粘贴台词 JSON、先查证据再生成、规划轨迹、历史对照稿 |
| `/detail/{id}` | 对照稿详情 | 指标、结论、逐行原句/改写、命中证据、复核意见、核对清单、工具轨迹、摘要链 |
| `/method` | 复核方法 | 六类硬事实规则、模型自由度、18 项门禁与边界 |
| `/assistant` | 模型助手 | 7 个只读工具说明与一次 2 步规划形状 |
| `/settings` | BYOK 设置 | 地址/模型/密钥保存、探测、清除；只回末四位 |
| `/about` | 可靠性 | 失败路径、确认重算与已知边界 |

交互：工作台调用 `POST /agent/reviews`；详情页读取 `/reviews/{id}`、导出 `/card`、确认 `/confirm`；
设置页调用 `/api/settings`、`/api/settings/probe`、`/api/settings/clear-key`。

## 截图

- `docs/screenshots/desktop-landing-1280.png` 1280×1517
- `docs/screenshots/desktop-workbench-1280.png` 1280×1400
- `docs/screenshots/desktop-detail-1280.png` 1280×5733
- `docs/screenshots/desktop-method-1280.png` 1280×1400
- `docs/screenshots/desktop-assistant-1280.png` 1280×1596
- `docs/screenshots/desktop-settings-1280.png` 1280×1400
- `docs/screenshots/desktop-about-1280.png` 1280×1400
- `docs/screenshots/mobile-workbench-390.png` 390×1729
- `docs/screenshots/mobile-detail-390.png` 390×5800（按 5800px 截断）

桌面 `vw=1280`、`sw=1265` 或 `1280`；移动 `vw=390`、`sw=375`，均无横向溢出。
截图为合成规划服务（端口 35742）与 uvicorn（35741）生成，复核编号 `SC-750B4457D76C`，
不是真实 Key，也不代表真实模型质量。
