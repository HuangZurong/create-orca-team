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

## 三、在 Orca 客户端手动创建 Bot 并上线（必看）

> **说明**：目前 Orca 官方 CLI 暂不提供 `bot create` / `group create` 子命令，因此「建分组与建 Bot」这一步需要在 Orca 桌面端界面手动完成，其余文档、人设同步与定时任务均可由 `orca-team` 一键自动化。

按以下 **3 步** 在 Orca 完成团队落位：

1. **在 Orca 界面建分组与 Bot**：
   - 打开目标项目生成的 `docs/orchestration/BOOTSTRAP-ORCA.md`；
   - 在 Orca 侧边栏新建对应的 Bot Group（如 `【XX】v1.0-Dev`）；
   - 按清单逐个新建同名 Bot（**名称必须带项目唯一隔离前缀**，例如 `【XX】Manager`、`【XX】PM`、`【XX】CR`、`【XX】QA`……），建议将对应 Bot 的工作目录/模型按需配好（总控配主力高配模型，其余常驻 Bot 按实配即可）。
2. **一键灌入 `SOUL.md` 并挂载零 Token 定时任务**：
   ```powershell
   cd /path/to/your-project
   orca-team sync --sync-bots --setup-automations
   ```
   - `--sync-bots`：将渲染好的各 Bot `SOUL.md` 自动同步到本机已创建的 `~/.orca/bots/<folder>/SOUL.md`（不暴力覆盖已有 `MEMORY.md`）；
   - `--setup-automations`：幂等注册本项目专属的 **5 分钟进度看门狗** 与 **每日微优化池盘点**（无异常 0 Token 跳过）。
3. **发送冷启动激活话术（零失忆上岗）**：
   - 直接复制 `docs/orchestration/BOOTSTRAP-ORCA.md` 里为每个 Bot 生成的冷启动话术，发给对应 Bot 作为第一条消息；
   - 各 Bot 读取自身 `SOUL.md` / `MEMORY.md` 与 `docs/orchestration/` 宪章后回复 2–3 句职责确认，即可正式开工。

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
- `docs/orchestration/{README,MANAGER,STAFF-BOTS,LINE-BOTS,BACKLOG,REGRESSION-SUITE,BOOTSTRAP-ORCA}.md`
- `docs/开发计划/顺手微优化池.md` — 人类随时提小需求的零遗漏台账
- `docs/orchestration/scripts/orca-trace-audit.py` — 按 `prefix` / `slug` / 精确路径完全隔离的只读审计与零 Token 看门狗预检脚本
- `docs/orchestration/bot-profiles/<folder>/{SOUL.md,MEMORY.md,avatar.png}` — 各 Bot 专属人设、初始记忆与角色图标头像（内置 10 枚通用角色头像，一眼区分职责）

### 日常命令速查

```powershell
orca-team check                                 # 校验 team.yaml 合法性与多项目隔离边界
orca-team sync --dry-run                        # 预览更新（自动保留已有 BACKLOG / 微优化池 / 回归清单）
orca-team sync                                  # 重新渲染文档与审计脚本（加 --force 才覆盖动态台账）
orca-team sync --sync-bots --setup-automations  # 同步已有 Bot 的 SOUL.md 并幂等挂载两条零 Token 定时任务
orca-team audit --hours 24                      # 1 秒只读体检（悬案 / Worker 折损 / 模型锁 / 长消息 / 裂窗）
orca-team memory --audit-all                    # 自动读本地前缀，体检本项目 Bot 记忆体积与重复条目
orca-team memory --bot "【前缀】Manager" --dedupe --dry-run
orca-team memory --bot "【前缀】Manager" --match "过期关键词" --dry-run
```

> **记忆清理铁律**：Orca 会在后台历史库自动“复活”手工删掉的 `MEMORY.md` 行，清理过时或重复记忆**必须**通过 `orca-team memory`（封装官方 `orca bot memory forget`）。

---

## 六、仓库结构与本地验证

```text
create-orca-team/
├─ assets/avatars/*.png                 # 10 枚通用角色头像（manager/pm/at/ui/cr/qa/ops/server/gateway/ai）
├─ bin/orca-team.mjs                    # 零依赖 Node.js 6 步交互式 CLI 入口
├─ docs/GOVERNANCE-CORE.md              # 通用治理宪章（1A/2A/3A/4A + 6 条铁律）
├─ presets/{lite,standard,flagship}.yaml
├─ scripts/
│  ├─ init_config.py                    # 前缀冲突探测与 team.yaml 生成
│  ├─ render_team.py                    # 文档、Bot 画像与审计脚本渲染引擎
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
