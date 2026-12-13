# Orca Multi-Agent Team Template (`orca-team-template`)

> 一套在真实多仓生产研发中打磨定型的 **Orca Bots + Workers 多智能体研发团队脚手架**。
> 填 1 份 `team.yaml` → 1 条命令渲染全套协同宪章、Bot `SOUL.md`/`MEMORY.md`、项目隔离的 5 分钟零 Token 看门狗、每日小需求盘点任务与安全记忆清理工具。

## 3 档开箱预设

| 预设 | 适用规模 | 包含职能 Bot | 典型线结构 |
|---|---|---|---|
| **[presets/lite.yaml](presets/lite.yaml)** | 小项目 / 单仓快速迭代 | `Manager` / `PM` / `CR` / `QA`（4 席） | 1–2 条开发线 |
| **[presets/standard.yaml](presets/standard.yaml)** | 标准前后端 / 中型应用 | `Manager` / `PM` / `AT` / `CR` / `QA` / `Ops`（6 席） | 前端 / 后端 / 底座 2–4 条线 |
| **[presets/flagship.yaml](presets/flagship.yaml)** | 旗舰多端多仓（多线 + 独立服务端/AI 仓） | 全 7 职能（含人类按需呼起 `UI`）+ 外部独立仓 Bot | 桌面/端侧多线 + 云端独立仓单线 |

## 3 步给新项目建团队

### 第 1 步：复制并填写 1 份 `team.yaml`
```powershell
Copy-Item D:\workspace\code\pai\ai\orca-team-template\presets\standard.yaml D:\your-repo\team.yaml
# 修改 project.name / project.prefix / project.repo_path / lines / external_repos / redlines
```

### 第 2 步：先 `--dry-run` 预览，确认无误再落盘
```powershell
# 1) 预览将生成的所有文件与 Orca 初始化清单（零写入）
python D:\workspace\code\pai\ai\orca-team-template\scripts\render_team.py --config D:\your-repo\team.yaml --dry-run

# 2) 正式渲染文档、脚本与各 Bot 配置草稿到目标项目
python D:\workspace\code\pai\ai\orca-team-template\scripts\render_team.py --config D:\your-repo\team.yaml
```

产物落盘位置（全部在目标项目仓内，不污染其他项目）：
- `docs/orchestration/{README,MANAGER,STAFF-BOTS,LINE-BOTS,BACKLOG,REGRESSION-SUITE}.md`
- `docs/开发计划/顺手微优化池.md`（人类随时丢小需求的零遗漏登记簿）
- `docs/orchestration/scripts/orca-trace-audit.py`（按 `project.prefix` 与 `project.slug` 完全隔离的体检 & 预检脚本）
- `docs/orchestration/bot-profiles/<bot-folder>/{SOUL.md,MEMORY.md}`（各 Bot 专属人设与初始记忆）
- `docs/orchestration/BOOTSTRAP-ORCA.md`（一键建 Bot / 分群 / 绑定定时任务命令清单）

### 第 3 步：在 Orca 落位 Bot 与原生定时任务
1. 按生成的 `docs/orchestration/BOOTSTRAP-ORCA.md` 在 Orca 创建对应 Bot 并编入项目 Group（或已建好同名 Bot 时加 `--sync-bots` 直接同步 `SOUL.md`）；
2. 一键挂载两条**按项目完全隔离的原生零 Token 定时任务**（平时无异常 `skipped_precheck` 0 消耗）：
   ```powershell
   python D:\workspace\code\pai\ai\orca-team-template\scripts\render_team.py --config D:\your-repo\team.yaml --setup-automations
   ```

## 日常维护 2 把利器

1. **1 秒链路与可控性体检**（悬案清空表 / Worker 折损率 / 模型锁审计 / 超 600 字长消息 / 多窗口分裂）：
   ```powershell
   python D:\your-repo\docs\orchestration\scripts\orca-trace-audit.py --hours 24
   ```
2. **安全清理 Bot 过时记忆（永不反弹）**：
   Orca 会自动合并回填手工删掉的 `MEMORY.md` 行，清理旧记忆**必须**走官方 `orca bot memory forget`（本模板已封装批量脚本）：
   ```powershell
   python D:\workspace\code\pai\ai\orca-team-template\scripts\sync_bot_memory.py --bot "【前缀】Manager" --match "过时关键词" --dry-run
   ```

完整治理设计原则见 [docs/GOVERNANCE-CORE.md](docs/GOVERNANCE-CORE.md)。
