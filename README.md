# create-orca-team (`orca-team`)

> 一套在真实多线、多仓生产研发中打磨定型的 **Orca Bots + Workers 多智能体研发团队脚手架**。
> 在任意项目目录敲一条 `orca-team`，6 步交互式向导即可生成全套协同宪章、Bot `SOUL.md`/`MEMORY.md`、项目隔离的 5 分钟零 Token 看门狗、每日顺手微优化盘点任务与官方防复活记忆清理工具。

---

## 一、安装 `orca-team` 全局命令

### 1. 前置环境
- **Node.js ≥ 18**（运行交互式 CLI，零第三方 npm 依赖，无需 `npm install`）
- **Python ≥ 3.10** + **PyYAML**（解析 `team.yaml` 与模板渲染）：
  ```powershell
  pip install pyyaml
  ```

### 2. 拉取仓库并全局链接
```powershell
git clone git@github.com:HuangZurong/create-orca-team.git
cd create-orca-team

# 全局注册 orca-team 与 create-orca-team 命令
npm link
```

### 3. 验证安装
```powershell
orca-team --version
# 输出：orca-team v1.0.0
```

> **更新与卸载**
> - **更新**：`npm link` 为软链接，在模板仓库内 `git pull` 后全局命令即刻生效，无需重新安装。
> - **卸载**：运行 `npm unlink -g create-orca-team` 即可干净移除。
> - **发布到 npm / 私有源后**：可直接使用 `pnpm create orca-team` / `npm create orca-team` / `npx create-orca-team`。
> - **不装全局也能用**：直接运行 `python <path-to-create-orca-team>/scripts/render_team.py --config <team.yaml>`。

---

## 二、快速开始：6 步交互式初始化（Step-by-Step）

进入任意新项目或现有项目根目录，执行：

```powershell
cd /path/to/your-project
orca-team
```

向导将按以下 **6 步** 引导完成（自动探测当前目录项目名、Git 主干分支与单测/构建门禁，并自动避开本机 Orca 已有项目前缀）：

1. **Step 1/6 · 项目基础信息**：项目名、品牌名、`slug`、唯一隔离前缀（如 `【XX】`）、主干分支；
2. **Step 2/6 · 团队规模与职能 Bot 裁剪**：方向键选 `lite` / `standard` / `flagship` 预设，再通过空格勾选框按需增减 `PM`/`AT`/`UI`/`CR`/`QA`/`Ops`（`Manager` 必选）；
3. **Step 3/6 · 主仓开发线规划（1A）**：沿用预设或逐条自定义开发线（线名、白名单、线内门禁）；
4. **Step 4/6 · 外部独立仓（2A）**：沿用预设、纯单仓清空，或逐个添加独立服务端/AI 仓；
5. **Step 5/6 · 验货模式、模型锁与红线**：选择 `web_or_cli` 或 `desktop_cdp`、锁动态 Worker 模型与推理档位、夜间免打扰时段、敏感禁触路径与界面禁出文案；
6. **Step 6/6 · 总览确认与回退修改**：预览完整配置，支持**一键落盘 / 仅生成 `team.yaml` / 任意回跳修改 Step 1–5 / 取消**。

> **零交互一键模式**（适合脚本或快速试用）：
> ```powershell
> orca-team init -y --preset standard --prefix "【XX】"
> ```

---

## 三、在 Orca 客户端完成上线（防踩坑 4 步自助闭环）

> **说明**：目前 Orca 官方 CLI 暂不提供 `bot create` / `group create` 子命令，因此「建 Bot」这一步在 Orca 桌面端界面完成，其余 **切 worktree、灌入正式 `SOUL.md`、挂零 Token 定时任务、以及全量落位自检** 全部由 `orca-team` 自动完成，无需反复手工排查。

按以下 **4 步** 即可一次性丝滑上线：

1. **按需填写项目专属上下文**：
   - 打开自动生成的 `docs/orchestration/PROJECT-CONTEXT.md`（重跑 `orca-team sync` 永久保留不覆盖），补上本项目特有的本地端口、测试账号、外部链接与特殊工程约定。
2. **在 Orca 界面建 Bot（记住 3 个避坑点）**：
   - 打开 `docs/orchestration/BOOTSTRAP-ORCA.md`，按清单建同名 Bot（**名称严格带项目前缀**，目录名一致）；
   - **SOUL / Instruction 框留白即可**：**切勿把冷启动聊天话术贴进建 Bot 时的 SOUL 框**（否则每轮对话都会重复触发只读初始化）；
   - **显式锁模型 + 上传头像**：务必给每个 Bot 显式选定具体模型与 effort（尤其总控不要留空，防误吃高消耗默认模型），头像直接选 `docs/orchestration/bot-profiles/<folder>/avatar.png`。
3. **1 条命令全部自动收口**：
   ```powershell
   cd /path/to/your-project
   orca-team sync --setup-worktrees --sync-bots --setup-automations
   ```
   - `--setup-worktrees`：按 `team.yaml` 的 `lines` 幂等调用 `orca worktree create` 切出独立开发线；
   - `--sync-bots`：把正式干净的 `SOUL.md` 一键灌入 `~/.orca/bots/<folder>/SOUL.md`（不破坏已有 `MEMORY.md`）；
   - `--setup-automations`：幂等注册本项目专属的 **5 分钟零 Token 进度看门狗** + **每日微优化池盘点**。
4. **1 秒红绿灯自助体检 + 聊天框激活**：
   ```powershell
   orca-team doctor
   ```
   - `orca-team doctor` 会自动核查：是否漏建 Bot、是否漏锁模型、是否未传头像、`SOUL.md` 是否仍是默认模板、`MEMORY.md` 是否为空/重复、worktree 与两条定时任务是否就位；
   - 对提示 `MEMORY.md 为空` 的 Bot，在它们的 **聊天窗口（不是 SOUL 框）** 发 `BOOTSTRAP-ORCA.md` 第 4 步的 1 句话激活消息即可正式开工。

---

## 四、3 档开箱预设

| 预设 | 适用规模 | 默认职能 Bot | 典型线结构 |
| :--- | :--- | :--- | :--- |
| **[presets/lite.yaml](presets/lite.yaml)** | 小项目 / 单仓快速迭代 | `Manager` / `PM` / `CR` / `QA`（4 席） | 1 条核心开发线 |
| **[presets/standard.yaml](presets/standard.yaml)** | 标准前后端 / 中型应用 | `Manager` / `PM` / `AT` / `CR` / `QA` / `Ops`（6 席） | Frontend / Backend 双线 |
| **[presets/flagship.yaml](presets/flagship.yaml)** | 旗舰多端多仓 | 全 7 职能（含人类按需呼起 `UI`）+ 外部独立仓 Bot | 端侧多线 + 云端/AI 独立仓 |

---

## 五、生成产物与日常命令

渲染产物全部落在目标项目仓内，不污染其他项目：
- `team.yaml` — 唯一项目配置清单（修改后随时运行 `orca-team sync`）
- `docs/orchestration/{README,MANAGER,STAFF-BOTS,LINE-BOTS,BACKLOG,REGRESSION-SUITE,PROJECT-CONTEXT,BOOTSTRAP-ORCA}.md`
- `docs/开发计划/顺手微优化池.md` — 人类随时提小需求的零遗漏台账
- `docs/orchestration/scripts/orca-trace-audit.py` — 按 `prefix` / `slug` / 精确路径完全隔离的只读审计与零 Token 看门狗预检脚本
- `docs/orchestration/bot-profiles/<folder>/{SOUL.md,MEMORY.md,avatar.png}` — 各 Bot 专属人设、初始记忆与角色图标头像（内置 11 枚通用角色头像，一眼区分职责）
- `docs/research/{competitors,tech}/` — 启用 `Research` 调研分析师时自动生成的竞品 / 技术调研报告目录

### 日常命令速查

```powershell
orca-team check                                                  # 校验 team.yaml 合法性与多项目隔离边界
orca-team doctor                                                 # 1 秒红绿灯自检（Bot/模型锁/SOUL/MEMORY/worktree/定时任务）
orca-team sync --dry-run                                         # 预览更新（自动保留 BACKLOG/微优化池/回归清单/PROJECT-CONTEXT）
orca-team sync --setup-worktrees --sync-bots --setup-automations # 一键切 worktree + 灌 SOUL + 挂零 Token 定时任务
orca-team audit --hours 24                                       # 1 秒链路与可控性只读体检
orca-team memory --audit-all                                     # 自动读本地前缀，体检本项目 Bot 记忆体积与重复条目
orca-team memory --bot "【前缀】Manager" --dedupe --dry-run
orca-team memory --bot "【前缀】Manager" --match "过期关键词" --dry-run
```

> **记忆清理铁律**：Orca 会在后台历史库自动“复活”手工删掉的 `MEMORY.md` 行，清理过时或重复记忆**必须**通过 `orca-team memory`（封装官方 `orca bot memory forget`）。

---

## 六、仓库结构与本地验证

```text
create-orca-team/
├─ assets/avatars/*.png                 # 11 枚通用角色头像（manager/pm/at/ui/cr/qa/ops/research/server/gateway/ai）
├─ bin/orca-team.mjs                    # 零依赖 Node.js 6 步交互式 CLI 入口
├─ docs/GOVERNANCE-CORE.md              # 通用治理宪章（1A/2A/3A/4A + 6 条铁律）
├─ presets/{lite,standard,flagship}.yaml
├─ scripts/
│  ├─ init_config.py                    # 前缀冲突探测与 team.yaml 生成
│  ├─ render_team.py                    # 文档、Bot 画像、worktree 与定时任务渲染引擎
│  ├─ doctor_team.py                    # 1 秒自助落位体检（orca-team doctor）
│  ├─ orca-trace-audit.template.py      # 项目隔离只读链路审计与零 Token 看门狗模板
│  └─ sync_bot_memory.py                # 官方 memory forget 批量体检与去重封装
├─ tests/test_render_team.py            # 全量自动化回归测试（含 6 步向导与零串扰测试）
└─ package.json
```

运行全量自动化测试：

```powershell
npm test
# 或
python -m unittest discover -s tests -v
```

完整治理设计原则见 [docs/GOVERNANCE-CORE.md](docs/GOVERNANCE-CORE.md)。
