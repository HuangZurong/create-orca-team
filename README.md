# Orca Multi-Agent Team Template (`orca-team-template`)

> 一套在真实多仓生产研发中打磨定型的 **Orca Bots + Workers 多智能体研发团队脚手架**。
> 填 1 份 `team.yaml` → 1 条命令渲染全套协同宪章、Bot `SOUL.md`/`MEMORY.md`、项目隔离的 5 分钟零 Token 看门狗、每日小需求盘点任务与安全记忆清理工具。

## 3 档开箱预设

| 预设 | 适用规模 | 包含职能 Bot | 典型线结构 |
|---|---|---|---|
| **[presets/lite.yaml](presets/lite.yaml)** | 小项目 / 单仓快速迭代 | `Manager` / `PM` / `CR` / `QA`（4 席） | 1–2 条开发线 |
| **[presets/standard.yaml](presets/standard.yaml)** | 标准前后端 / 中型应用 | `Manager` / `PM` / `AT` / `CR` / `QA` / `Ops`（6 席） | 前端 / 后端 / 底座 2–4 条线 |
| **[presets/flagship.yaml](presets/flagship.yaml)** | 旗舰多端多仓（多线 + 独立服务端/AI 仓） | 全 7 职能（含人类按需呼起 `UI`）+ 外部独立仓 Bot | 桌面/端侧多线 + 云端独立仓单线 |

## 1 条命令给新项目建团队（类似 `create-umi` 交互脚手架）

本仓库已提供零依赖全局 CLI `orca-team`（首次在本仓库运行一次 `npm link` 即可在任意目录使用）：

```powershell
cd D:\your-repo

# 1）交互式向导（自动探测项目名/Git分支/单测门禁，方向键选预设，预览后一键落盘）
orca-team

# 或：零交互按指定预设直接生成
orca-team init -y --preset standard --prefix "【XX】"
```

产物落盘位置（全部在目标项目仓内，不污染其他项目）：
- `team.yaml`（唯一项目配置清单，改完随时 `orca-team sync`）
- `docs/orchestration/{README,MANAGER,STAFF-BOTS,LINE-BOTS,BACKLOG,REGRESSION-SUITE}.md`
- `docs/开发计划/顺手微优化池.md`（人类随时丢小需求的零遗漏登记簿）
- `docs/orchestration/scripts/orca-trace-audit.py`（按 `project.prefix` 与 `project.slug` 完全隔离的体检 & 预检脚本）
- `docs/orchestration/bot-profiles/<bot-folder>/{SOUL.md,MEMORY.md}`（各 Bot 专属人设与初始记忆）
- `docs/orchestration/BOOTSTRAP-ORCA.md`（一键建 Bot / 分群 / 绑定定时任务命令清单）

### 日常全部短命令

```powershell
orca-team check                                 # 校验 team.yaml 与多项目隔离边界
orca-team sync --dry-run                        # 预览更新（自动保留已有 BACKLOG/微优化池/回归清单）
orca-team sync --sync-bots --setup-automations  # 同步已有 Bot 的 SOUL.md + 幂等挂载零 Token 定时任务
orca-team audit --hours 24                      # 1 秒链路与可控性只读体检
orca-team memory --audit-all                    # 只读扫描本项目 Bot 记忆体积与重复项
orca-team memory --bot "【前缀】Manager" --dedupe --dry-run
```

> 若无需全局安装，也支持直接运行 `python D:\workspace\code\pai\ai\orca-team-template\scripts\render_team.py --config <team.yaml>`。

完整治理设计原则见 [docs/GOVERNANCE-CORE.md](docs/GOVERNANCE-CORE.md)。
