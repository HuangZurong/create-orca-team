#!/usr/bin/env node
/**
 * orca-team — 类似 create-umi / @clack/prompts 的 6 步交互式 Orca 多智能体团队脚手架 CLI。
 * 零第三方 npm 依赖，纯 Node.js ESM，毫秒级启动，Windows PowerShell / CMD / Git Bash 全兼容。
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const TEMPLATE_ROOT = path.resolve(__dirname, "..");
const RENDER_SCRIPT = path.join(TEMPLATE_ROOT, "scripts", "render_team.py");
const SYNC_MEMORY_SCRIPT = path.join(TEMPLATE_ROOT, "scripts", "sync_bot_memory.py");
const INIT_CONFIG_SCRIPT = path.join(TEMPLATE_ROOT, "scripts", "init_config.py");
const DOCTOR_SCRIPT = path.join(TEMPLATE_ROOT, "scripts", "doctor_team.py");
const PKG = JSON.parse(fs.readFileSync(path.join(TEMPLATE_ROOT, "package.json"), "utf8"));

const USE_COLOR = Boolean(process.stdout.isTTY) && !process.env.NO_COLOR;
const c = {
  bold: (s) => (USE_COLOR ? `\x1b[1m${s}\x1b[0m` : s),
  dim: (s) => (USE_COLOR ? `\x1b[2m${s}\x1b[0m` : s),
  cyan: (s) => (USE_COLOR ? `\x1b[36m${s}\x1b[0m` : s),
  green: (s) => (USE_COLOR ? `\x1b[32m${s}\x1b[0m` : s),
  yellow: (s) => (USE_COLOR ? `\x1b[33m${s}\x1b[0m` : s),
  red: (s) => (USE_COLOR ? `\x1b[31m${s}\x1b[0m` : s),
  magenta: (s) => (USE_COLOR ? `\x1b[35m${s}\x1b[0m` : s),
};

const PRESETS = [
  {
    value: "lite",
    label: "lite      (4 Bot: Manager/PM/CR/QA + 1 条开发线)",
    desc: "适合单仓快速迭代、MVP 或工具项目",
    defaultStaff: ["manager", "pm", "cr", "qa"],
    defaultLinesDesc: "Core线（单仓主目录直开发）",
    defaultExtDesc: "无外部独立仓",
  },
  {
    value: "standard",
    label: "standard  (6 Bot: +AT/Ops + 前后端双线)",
    desc: "适合标准 Web / 桌面商业项目（推荐）",
    defaultStaff: ["manager", "pm", "at", "cr", "qa", "ops"],
    defaultLinesDesc: "Frontend线 (web/**) + Backend线 (server/**)",
    defaultExtDesc: "无外部独立仓",
  },
  {
    value: "flagship",
    label: "flagship  (7 Bot 含按需 UI + 多线 + 外部独立仓)",
    desc: "适合多端多仓复杂产品（桌面 CDP 验货 + 服务端/AI 独立仓）",
    defaultStaff: ["manager", "pm", "at", "ui", "cr", "qa", "ops"],
    defaultLinesDesc: "App线 + Agent线（独立 worktree 隔离）",
    defaultExtDesc: "Server 仓 + AI 独立微服务仓",
  },
];

const STAFF_CATALOG = [
  { value: "manager", label: "Manager（总控大脑 · 唯一 Needs you 出口）", locked: true },
  { value: "pm", label: "PM     （产品+排期 · 维护《顺手微优化池》）" },
  { value: "at", label: "AT     （架构师 · 编码前跨线/跨仓方案评审）" },
  { value: "ui", label: "UI     （设计师 · 仅人类主动呼起精修视觉/文案）" },
  { value: "cr", label: "CR     （红队终审 · QA 实机确认后最终 1 次终审）" },
  { value: "qa", label: "QA     （黑盒验货 · 真实运行环境端到端截图留证）" },
  { value: "ops", label: "Ops    （发版基建 · 制品构建、公网验真与巡检）" },
  { value: "research", label: "Research（调研分析师 · 竞品与技术选型调研，按需派单）" },
];

const QA_MODES = [
  { value: "web_or_cli", label: "web_or_cli  (Web / CLI / 接口真实环境端到端验货)" },
  { value: "desktop_cdp", label: "desktop_cdp (桌面应用真机 CDP 端口验货 + 截图)" },
];

const EFFORT_MODES = [
  { value: "high", label: "high   (默认推荐 · 质量与耗时平衡)" },
  { value: "xhigh", label: "xhigh  (复杂架构/难题深思)" },
  { value: "medium", label: "medium (轻量改动提速省额度)" },
];

// ===== 非 TTY 管道行队列（防止多次建 readline 丢字节） =====
let pipeLinesPromise = null;
let pipeCursor = 0;

function readPipeLine() {
  if (!pipeLinesPromise) {
    pipeLinesPromise = new Promise((resolve) => {
      let buf = "";
      process.stdin.setEncoding("utf8");
      process.stdin.on("data", (chunk) => {
        buf += chunk;
      });
      process.stdin.on("end", () => {
        resolve(buf.replace(/\r\n/g, "\n").split("\n"));
      });
      process.stdin.resume();
    });
  }
  return pipeLinesPromise.then((lines) => {
    if (pipeCursor >= lines.length) return "";
    return lines[pipeCursor++];
  });
}

function stepBanner(stepNum, totalSteps, title, subtitle = "") {
  const badge = c.bold(c.cyan(`Step ${stepNum}/${totalSteps}`));
  console.log(`${c.dim("│")}`);
  console.log(`${c.cyan("◆")} ${badge} ${c.bold(title)}${subtitle ? c.dim(` — ${subtitle}`) : ""}`);
}

function infoLine(text) {
  console.log(`${c.dim("│")}  ${text}`);
}

function findPython() {
  for (const cand of ["python", "python3", "py"]) {
    const args = cand === "py" ? ["-3", "--version"] : ["--version"];
    const r = spawnSync(cand, args, { encoding: "utf8", windowsHide: true });
    if (r.status === 0) {
      return cand === "py" ? { cmd: "py", prefixArgs: ["-3"] } : { cmd: cand, prefixArgs: [] };
    }
  }
  console.error(c.red("错误：未检测到 Python 3，请先安装 Python 3.10+ 并加入 PATH。"));
  process.exit(1);
}

function runPython(py, scriptPath, args, opts = {}) {
  return spawnSync(py.cmd, [...py.prefixArgs, scriptPath, ...args], {
    stdio: opts.capture ? "pipe" : "inherit",
    encoding: "utf8",
    windowsHide: true,
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
}

function detectGitBranch(dir) {
  const r = spawnSync("git", ["-C", dir, "rev-parse", "--abbrev-ref", "HEAD"], {
    encoding: "utf8",
    windowsHide: true,
  });
  if (r.status === 0) {
    const b = (r.stdout || "").trim();
    if (b && b !== "HEAD") return b;
  }
  return "main";
}

function detectProjectHints(targetDir) {
  const baseName = path.basename(path.resolve(targetDir)) || "MyProject";
  const slug =
    baseName
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-")
      .replace(/^-+|-+$/g, "") || "myproject";

  const words = baseName.split(/[^a-zA-Z0-9]+/).filter(Boolean);
  let initials = "";
  if (words.length >= 2) {
    initials = words.slice(0, 3).map((w) => w[0].toUpperCase()).join("");
  } else {
    const caps = (baseName.match(/[A-Z]/g) || []).join("");
    initials =
      caps.length >= 2
        ? caps.slice(0, 3)
        : baseName.replace(/[^a-zA-Z0-9]/g, "").slice(0, 2).toUpperCase();
  }
  if (initials.length < 2) {
    initials = (slug.replace(/[^a-z0-9]/g, "").slice(0, 2) || "PR").toUpperCase();
  }

  const gates = [];
  const pkgPath = path.join(targetDir, "package.json");
  if (fs.existsSync(pkgPath)) {
    try {
      const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf8"));
      const pm = fs.existsSync(path.join(targetDir, "pnpm-lock.yaml"))
        ? "pnpm"
        : fs.existsSync(path.join(targetDir, "yarn.lock"))
          ? "yarn"
          : "npm";
      const scripts = pkg.scripts || {};
      if (scripts.test) gates.push(`${pm} test`);
      if (scripts.build) gates.push(`${pm} run build`);
    } catch {}
  }
  if (fs.existsSync(path.join(targetDir, "Cargo.toml"))) gates.push("cargo test");
  if (fs.existsSync(path.join(targetDir, "go.mod"))) gates.push("go test ./...");
  if (fs.existsSync(path.join(targetDir, "pyproject.toml")) || fs.existsSync(path.join(targetDir, "pytest.ini"))) {
    gates.push("pytest");
  }

  return {
    name: baseName,
    slug,
    defaultPrefix: `【${initials}】`,
    mainBranch: detectGitBranch(targetDir),
    detectedGates: gates,
    isDesktop: fs.existsSync(path.join(targetDir, "src-tauri")) || fs.existsSync(path.join(targetDir, "cg-rs")),
  };
}

function getExistingPrefixes(py) {
  const res = runPython(py, INIT_CONFIG_SCRIPT, ["--list-prefixes"], { capture: true });
  if (res.status === 0 && res.stdout) {
    try {
      const arr = JSON.parse(res.stdout.trim());
      if (Array.isArray(arr)) return arr;
    } catch {}
  }
  return [];
}

async function askText(question, defaultVal = "") {
  const hint = defaultVal ? c.dim(` (${defaultVal})`) : "";
  const prompt = `${c.dim("│")}  ${c.cyan("?")} ${c.bold(question)}${hint}: `;
  if (!process.stdin.isTTY) {
    process.stdout.write(prompt);
    const ans = (await readPipeLine()).trim();
    console.log(ans || defaultVal);
    return ans || defaultVal;
  }
  return new Promise((resolve) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl.question(prompt, (ans) => {
      rl.close();
      const val = ans.trim();
      resolve(val || defaultVal);
    });
  });
}

async function askConfirm(question, defaultYes = true) {
  const hint = defaultYes ? "Y/n" : "y/N";
  const ans = (await askText(`${question} [${hint}]`, "")).toLowerCase();
  if (!ans) return defaultYes;
  return ans === "y" || ans === "yes";
}

function askSelect(question, options, defaultIndex = 0) {
  if (!process.stdin.isTTY || !process.stdout.isTTY || typeof process.stdin.setRawMode !== "function") {
    return (async () => {
      infoLine(`${c.cyan("?")} ${c.bold(question)}`);
      options.forEach((opt, i) => {
        infoLine(`  ${i + 1}) ${opt.label}${opt.desc ? c.dim(` — ${opt.desc}`) : ""}`);
      });
      const ans = await askText("输入序号", String(defaultIndex + 1));
      const idx = Math.max(0, Math.min(options.length - 1, (parseInt(ans, 10) || defaultIndex + 1) - 1));
      return options[idx].value;
    })();
  }

  return new Promise((resolve) => {
    let idx = defaultIndex;
    let renderedLines = 0;

    const render = () => {
      if (renderedLines > 0) {
        process.stdout.write(`\x1b[${renderedLines}A\x1b[0J`);
      }
      const lines = [
        `${c.dim("│")}  ${c.cyan("?")} ${c.bold(question)} ${c.dim("(↑/↓ 切换，回车确认)")}`,
        ...options.map((opt, i) => {
          const active = i === idx;
          const pointer = active ? c.cyan("❯") : " ";
          const text = active ? c.cyan(c.bold(opt.label)) : opt.label;
          const desc = opt.desc ? c.dim(` — ${opt.desc}`) : "";
          return `${c.dim("│")}    ${pointer} ${text}${desc}`;
        }),
      ];
      process.stdout.write(lines.join("\n") + "\n");
      renderedLines = lines.length;
    };

    const cleanup = () => {
      process.stdin.removeListener("keypress", onKeypress);
      try {
        process.stdin.setRawMode(false);
      } catch {}
      process.stdin.pause();
    };

    const onKeypress = (str, key) => {
      if (!key) return;
      if (key.ctrl && key.name === "c") {
        cleanup();
        console.log(`\n${c.dim("└")} 已取消。`);
        process.exit(130);
      }
      if (key.name === "up" || key.name === "k") {
        idx = (idx - 1 + options.length) % options.length;
        render();
      } else if (key.name === "down" || key.name === "j") {
        idx = (idx + 1) % options.length;
        render();
      } else if (str && /^[1-9]$/.test(str)) {
        const n = parseInt(str, 10) - 1;
        if (n >= 0 && n < options.length) {
          idx = n;
          render();
        }
      } else if (key.name === "return" || key.name === "enter") {
        cleanup();
        if (renderedLines > 0) {
          process.stdout.write(`\x1b[${renderedLines}A\x1b[0J`);
        }
        infoLine(`${c.green("✔")} ${c.bold(question)} ${c.cyan(options[idx].value)}`);
        resolve(options[idx].value);
      }
    };

    readline.emitKeypressEvents(process.stdin);
    process.stdin.setRawMode(true);
    process.stdin.resume();
    process.stdin.on("keypress", onKeypress);
    render();
  });
}

function askMultiSelect(question, options, initialSelected = []) {
  const selected = new Set(initialSelected);
  for (const opt of options) {
    if (opt.locked) selected.add(opt.value);
  }

  if (!process.stdin.isTTY || !process.stdout.isTTY || typeof process.stdin.setRawMode !== "function") {
    return (async () => {
      const defaultCsv = options.filter((o) => selected.has(o.value)).map((o) => o.value).join(",");
      infoLine(`${c.cyan("?")} ${c.bold(question)} ${c.dim("(逗号分隔，直接回车保持默认)")}`);
      options.forEach((opt) => {
        const mark = selected.has(opt.value) ? "[x]" : "[ ]";
        const tag = opt.locked ? " [必选]" : "";
        infoLine(`  ${mark} ${opt.value}: ${opt.label}${tag}`);
      });
      const ans = await askText("勾选列表", defaultCsv);
      const picked = new Set(
        ans
          .split(/[,，\s]+/)
          .map((x) => x.trim().toLowerCase())
          .filter(Boolean)
      );
      for (const opt of options) {
        if (opt.locked) picked.add(opt.value);
      }
      return options.map((o) => o.value).filter((v) => picked.has(v));
    })();
  }

  return new Promise((resolve) => {
    let idx = 0;
    let renderedLines = 0;

    const render = () => {
      if (renderedLines > 0) {
        process.stdout.write(`\x1b[${renderedLines}A\x1b[0J`);
      }
      const lines = [
        `${c.dim("│")}  ${c.cyan("?")} ${c.bold(question)} ${c.dim("(↑/↓ 移动，空格勾选/取消，回车确认)")}`,
        ...options.map((opt, i) => {
          const active = i === idx;
          const checked = selected.has(opt.value);
          const pointer = active ? c.cyan("❯") : " ";
          const box = checked ? c.green("◉") : c.dim("◯");
          const lockTag = opt.locked ? c.dim(" [必选]") : "";
          const text = active ? c.cyan(c.bold(opt.label)) : opt.label;
          return `${c.dim("│")}    ${pointer} ${box} ${text}${lockTag}`;
        }),
      ];
      process.stdout.write(lines.join("\n") + "\n");
      renderedLines = lines.length;
    };

    const cleanup = () => {
      process.stdin.removeListener("keypress", onKeypress);
      try {
        process.stdin.setRawMode(false);
      } catch {}
      process.stdin.pause();
    };

    const onKeypress = (str, key) => {
      if (!key) return;
      if (key.ctrl && key.name === "c") {
        cleanup();
        console.log(`\n${c.dim("└")} 已取消。`);
        process.exit(130);
      }
      if (key.name === "up" || key.name === "k") {
        idx = (idx - 1 + options.length) % options.length;
        render();
      } else if (key.name === "down" || key.name === "j") {
        idx = (idx + 1) % options.length;
        render();
      } else if (key.name === "space" || str === " ") {
        const cur = options[idx];
        if (!cur.locked) {
          if (selected.has(cur.value)) selected.delete(cur.value);
          else selected.add(cur.value);
          render();
        }
      } else if (key.name === "return" || key.name === "enter") {
        cleanup();
        if (renderedLines > 0) {
          process.stdout.write(`\x1b[${renderedLines}A\x1b[0J`);
        }
        const finalList = options.map((o) => o.value).filter((v) => selected.has(v));
        infoLine(`${c.green("✔")} ${c.bold(question)} ${c.cyan(finalList.join(", "))}`);
        resolve(finalList);
      }
    };

    readline.emitKeypressEvents(process.stdin);
    process.stdin.setRawMode(true);
    process.stdin.resume();
    process.stdin.on("keypress", onKeypress);
    render();
  });
}

function parseFlags(argv) {
  const flags = {};
  const positionals = [];
  for (let i = 0; i < argv.length; i++) {
    const tok = argv[i];
    if (tok === "-y" || tok === "--yes") {
      flags.yes = true;
    } else if (tok === "-h" || tok === "--help") {
      flags.help = true;
    } else if (tok === "-v" || tok === "--version") {
      flags.version = true;
    } else if (tok.startsWith("--")) {
      const eq = tok.indexOf("=");
      if (eq !== -1) {
        flags[tok.slice(2, eq)] = tok.slice(eq + 1);
      } else {
        const key = tok.slice(2);
        const next = argv[i + 1];
        if (
          ["dry-run", "force", "sync-bots", "setup-worktrees", "setup-automations", "check", "strict", "audit-all", "dedupe", "include-exact", "all"].includes(key) ||
          !next ||
          next.startsWith("-")
        ) {
          flags[key] = true;
        } else {
          flags[key] = next;
          i++;
        }
      }
    } else {
      positionals.push(tok);
    }
  }
  return { flags, positionals };
}

function splitCsv(raw) {
  return raw
    .split(/[,，;；]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function printHelp() {
  console.log(`
${c.bold(c.cyan(`orca-team v${PKG.version}`))} — Orca 多智能体研发团队（Bots + Workers）6 步交互式脚手架

${c.bold("用法:")}
  orca-team [目标目录]                 进入 6 步交互式向导（支持多选 Bot / 自定义线与外仓 / 回退修改）
  orca-team init [目标目录] [选项]     同上，支持 -y 非交互一键模式
  orca-team sync [目标目录] [选项]     修改 team.yaml 后重新渲染（支持 --setup-worktrees / --sync-bots / --setup-automations）
  orca-team doctor [目标目录]          1 秒自助体检（查漏建 Bot / 漏锁模型 / SOUL / MEMORY / worktree / 定时任务）
  orca-team check [目标目录]           校验 team.yaml 合法性与多项目隔离边界
  orca-team audit [目标目录] [参数]    一键运行本项目只读链路与可控性体检
  orca-team memory [参数]              体检或通过官方 forget 永久清理 Bot 重复/过时记忆

${c.bold("常用选项 (init):")}
  -y, --yes                           跳过向导，使用探测到的默认值一键生成
  --preset <lite|standard|flagship>   指定预设（默认 standard）
  --name <项目名>                     指定项目名
  --slug <英文短标识>                  指定看门狗隔离 slug
  --prefix <【XX】>                   指定 Bot 唯一隔离前缀
  --dry-run                           仅预览配置规格，零写入
  --force                             覆盖已存在的 team.yaml 或动态台账

${c.bold("示例:")}
  orca-team                                    # 6 步交互式向导
  orca-team init -y --preset lite              # 零交互按 lite 预设一键初始化
  orca-team sync --setup-worktrees --sync-bots --setup-automations
  orca-team doctor
  orca-team audit --hours 24
  orca-team memory --audit-all
`);
}

function readPrefixFromLocalTeamYaml(dir) {
  const yamlPath = path.join(dir, "team.yaml");
  if (!fs.existsSync(yamlPath)) return null;
  try {
    const txt = fs.readFileSync(yamlPath, "utf8");
    const m = txt.match(/^\s*prefix:\s*["']?([^"'\r\n#]+?)["']?\s*$/m);
    return m ? m[1].trim() : null;
  } catch {
    return null;
  }
}

async function runStepByStepWizard(state, hints, existingPrefixes, targetDir) {
  const TOTAL = 6;

  async function runStep1() {
    stepBanner(1, TOTAL, "项目基础信息", "定义名称、隔离标识与主干分支");
    state.name = await askText("项目名称", state.name);
    state.brand = await askText("对外产品/品牌名", state.brand || state.name);
    state.slug = (await askText("英文短标识 slug（用于隔离看门狗状态文件）", state.slug))
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-")
      .replace(/^-+|-+$/g, "") || "myproject";

    while (true) {
      state.prefix = await askText("Bot 唯一隔离前缀（如 【MP】，多项目必须唯一）", state.prefix);
      if (state.prefix.length < 2) {
        infoLine(c.red("前缀至少 2 个字符，请重新输入。"));
        continue;
      }
      if (existingPrefixes.includes(state.prefix)) {
        const useAnyway = await askConfirm(
          c.yellow(`本机 Orca 已有项目使用前缀 ${state.prefix}，继续共用会导致看门狗串扰，仍要使用吗？`),
          false
        );
        if (!useAnyway) continue;
      }
      break;
    }
    state.mainBranch = await askText("主干分支名", state.mainBranch);
  }

  async function runStep2() {
    stepBanner(2, TOTAL, "团队规模与职能 Bot 裁剪", "先选预设，再按需增减 Bot");
    const defaultPresetIdx = Math.max(0, PRESETS.findIndex((p) => p.value === state.preset));
    const chosenPreset = await askSelect("选择团队规模预设", PRESETS, defaultPresetIdx);
    const presetMeta = PRESETS.find((p) => p.value === chosenPreset) || PRESETS[1];
    if (chosenPreset !== state.preset || !state.enabledStaff) {
      state.enabledStaff = [...presetMeta.defaultStaff];
      // 切换预设时顺带更新默认 QA 模式建议
      if (!state.qaTouched) {
        state.qaType = chosenPreset === "flagship" || hints.isDesktop ? "desktop_cdp" : "web_or_cli";
      }
    }
    state.preset = chosenPreset;
    state.enabledStaff = await askMultiSelect("勾选需要启用的职能 Bot", STAFF_CATALOG, state.enabledStaff);
  }

  async function runStep3() {
    const presetMeta = PRESETS.find((p) => p.value === state.preset) || PRESETS[1];
    stepBanner(3, TOTAL, "主仓开发线规划（1A 单目录单写者）", `默认：${presetMeta.defaultLinesDesc}`);
    const mode = await askSelect("如何配置主仓开发线？", [
      { value: "preset", label: `沿用 ${state.preset} 预设开发线（${presetMeta.defaultLinesDesc}）` },
      { value: "custom", label: "逐条自定义开发线（线名 / 白名单 / 门禁命令）" },
    ], state.customLines ? 1 : 0);

    if (mode === "preset") {
      state.customLines = null;
      return;
    }

    const lines = [];
    let idx = 1;
    while (true) {
      infoLine(c.magenta(`── 第 ${idx} 条开发线 ──`));
      const defName = idx === 1 ? "Frontend线" : idx === 2 ? "Backend线" : `Line${idx}线`;
      const defId = idx === 1 ? "web" : idx === 2 ? "api" : `line${idx}`;
      const lname = await askText("开发线名称", defName);
      const lid = (await askText("英文 ID（用于分支与 worktree 隔离）", defId)).toLowerCase().replace(/[^a-z0-9_-]+/g, "-");
      const scope = await askText("职责范围", `${lname}核心模块与单元测试`);
      const wlRaw = await askText("文件白名单（逗号分隔，如 web/**,shared/**）", idx === 1 ? "src/**" : "");
      const defaultGate = hints.detectedGates.join(" ; ");
      const gatesRaw = await askText("线内单测/构建门禁（分号或逗号分隔，可留空）", idx === 1 ? defaultGate : "");
      lines.push({
        id: lid || defId,
        name: lname,
        scope,
        whitelist: splitCsv(wlRaw),
        forbidden: [],
        gates: splitCsv(gatesRaw),
      });
      const more = await askConfirm("是否继续添加下一条开发线？", false);
      if (!more) break;
      idx++;
    }
    state.customLines = lines;
  }

  async function runStep4() {
    const presetMeta = PRESETS.find((p) => p.value === state.preset) || PRESETS[1];
    stepBanner(4, TOTAL, "外部独立仓（2A 统一归 Manager 管辖）", `默认：${presetMeta.defaultExtDesc}`);
    const mode = await askSelect("是否需要纳管外部独立仓（如独立后端/AI 服务仓）？", [
      { value: "preset", label: `沿用 ${state.preset} 预设（${presetMeta.defaultExtDesc}）` },
      { value: "custom", label: "手动逐个添加外部独立仓" },
      { value: "none", label: "不需要外部仓（纯单仓项目）" },
    ], 0);

    if (mode === "preset") {
      state.customExternalRepos = null;
      return;
    }
    if (mode === "none") {
      state.customExternalRepos = [];
      return;
    }

    const exts = [];
    const parentDir = path.dirname(targetDir).replace(/\\/g, "/");
    let idx = 1;
    while (true) {
      infoLine(c.magenta(`── 第 ${idx} 个外部独立仓 ──`));
      const defKey = idx === 1 ? "server" : `svc${idx}`;
      const key = (await askText("英文代号（如 server / ai / gateway）", defKey)).toLowerCase().replace(/[^a-z0-9_-]+/g, "-");
      const roleName = await askText("Bot 简称（将自动拼接项目前缀）", key === "server" ? "Server" : key.toUpperCase());
      const repoPath = await askText("外部仓本地路径", `${parentDir}/${state.slug}-${key}`);
      const branch = await askText("外部仓主分支", "main");
      const scope = await askText("职责范围", "独立服务开发、单测自审与测试服联调");
      const gatesRaw = await askText("仓内自测命令（可选，逗号分隔）", "");
      exts.push({
        key: key || defKey,
        name: roleName,
        repo_path: repoPath,
        branch,
        scope,
        gates: splitCsv(gatesRaw),
      });
      const more = await askConfirm("是否继续添加下一个外部独立仓？", false);
      if (!more) break;
      idx++;
    }
    state.customExternalRepos = exts;
  }

  async function runStep5() {
    stepBanner(5, TOTAL, "质量验货、模型锁与项目红线", "锁住模型成本、免打扰时段与安全边界");
    const defaultQaIdx = state.qaType === "desktop_cdp" ? 1 : 0;
    state.qaType = await askSelect("QA 端到端验货模式", QA_MODES, defaultQaIdx);
    state.qaTouched = true;
    if (state.qaType === "desktop_cdp") {
      const portStr = await askText("桌面应用 CDP 调试端口", String(state.cdpPort || 9222));
      state.cdpPort = parseInt(portStr, 10) || 9222;
    }
    state.workerModel = await askText("动态 Worker 锁定模型（agent=antigravity）", state.workerModel);
    const defEffIdx = Math.max(0, EFFORT_MODES.findIndex((e) => e.value === state.workerEffort));
    state.workerEffort = await askSelect("动态 Worker 推理档位 effort", EFFORT_MODES, defEffIdx);
    state.quietHours = await askText("看门狗夜间免打扰时段（HH:MM-HH:MM）", state.quietHours);
    const fPaths = await askText("禁触敏感路径（逗号分隔，可留空沿用默认 .env）", state.forbiddenPaths.join(", "));
    state.forbiddenPaths = splitCsv(fPaths);
    const fCopy = await askText("界面禁出文案/内部词（逗号分隔，可留空）", state.forbiddenCopy.join(", "));
    state.forbiddenCopy = splitCsv(fCopy);
  }

  await runStep1();
  await runStep2();
  await runStep3();
  await runStep4();
  await runStep5();

  // Step 6：总览卡片 + 允许回跳修改任意一步
  while (true) {
    stepBanner(6, TOTAL, "配置总览与最终确认");
    const linesDesc = state.customLines
      ? state.customLines.map((l) => `${l.name}(${l.id})`).join(" / ")
      : `预设默认 (${state.preset})`;
    const extDesc =
      state.customExternalRepos === null
        ? `预设默认 (${state.preset})`
        : state.customExternalRepos.length === 0
          ? "无（纯单仓）"
          : state.customExternalRepos.map((e) => `${state.prefix}${e.name} -> ${e.repo_path}`).join(" ; ");

    infoLine(`${c.dim("项目名称:")} ${c.bold(state.name)} ${c.dim(`(品牌: ${state.brand}, slug: ${state.slug}, 主干: ${state.mainBranch})`)}`);
    infoLine(`${c.dim("隔离前缀:")} ${c.cyan(state.prefix)}   ${c.dim("预设:")} ${c.cyan(state.preset)}`);
    infoLine(`${c.dim("职能 Bot:")} ${state.enabledStaff.map((k) => `${state.prefix}${k.toUpperCase()}`).join("  ")}`);
    infoLine(`${c.dim("主仓开发线:")} ${linesDesc}`);
    infoLine(`${c.dim("外部独立仓:")} ${extDesc}`);
    infoLine(`${c.dim("QA / 模型锁:")} ${state.qaType}${state.qaType === "desktop_cdp" ? `:${state.cdpPort}` : ""} | antigravity/${state.workerModel}/${state.workerEffort}`);
    infoLine(`${c.dim("夜间免打扰:")} ${state.quietHours}   ${c.dim("禁触路径:")} ${state.forbiddenPaths.join(", ") || "默认"}`);

    const action = await askSelect("下一步操作", [
      { value: "render", label: "确认：生成 team.yaml 并渲染全套团队文档与审计脚本" },
      { value: "yaml_only", label: "仅生成 team.yaml（稍后手动微调再跑 orca-team sync）" },
      { value: "edit_1", label: "↩ 返回修改 Step 1（项目基础信息）" },
      { value: "edit_2", label: "↩ 返回修改 Step 2（预设与职能 Bot）" },
      { value: "edit_3", label: "↩ 返回修改 Step 3（主仓开发线）" },
      { value: "edit_4", label: "↩ 返回修改 Step 4（外部独立仓）" },
      { value: "edit_5", label: "↩ 返回修改 Step 5（QA、模型锁与红线）" },
      { value: "cancel", label: "取消退出（不写入任何文件）" },
    ], 0);

    if (action === "edit_1") {
      await runStep1();
    } else if (action === "edit_2") {
      await runStep2();
    } else if (action === "edit_3") {
      await runStep3();
    } else if (action === "edit_4") {
      await runStep4();
    } else if (action === "edit_5") {
      await runStep5();
    } else {
      return action;
    }
  }
}

async function cmdInit(py, argv) {
  const { flags, positionals } = parseFlags(argv);
  const targetDir = path.resolve(positionals[0] || process.cwd());
  const teamYamlPath = path.join(targetDir, "team.yaml");

  console.log(`\n${c.cyan("┌")}  ${c.bold(c.cyan("🐋 orca-team"))} ${c.dim(`v${PKG.version}`)} — Orca 多智能体研发团队 6 步初始化向导`);
  infoLine(`${c.dim("目标目录:")} ${targetDir}`);

  const hints = detectProjectHints(targetDir);
  const existingPrefixes = getExistingPrefixes(py);
  if (hints.detectedGates.length > 0) {
    infoLine(`${c.dim("探测门禁:")} ${hints.detectedGates.join(" ; ")}`);
  }
  if (existingPrefixes.length > 0) {
    infoLine(`${c.dim("本机已有前缀:")} ${existingPrefixes.join(" ")} ${c.dim("(向导会自动防撞车)")}`);
  }

  let defaultPrefix = flags.prefix || hints.defaultPrefix;
  if (!flags.prefix && existingPrefixes.includes(defaultPrefix)) {
    const base = defaultPrefix.replace(/[【】\[\]]/g, "");
    for (let i = 2; i <= 9; i++) {
      const cand = `【${base}${i}】`;
      if (!existingPrefixes.includes(cand)) {
        defaultPrefix = cand;
        break;
      }
    }
  }

  const initPreset = flags.preset || (hints.isDesktop ? "flagship" : "standard");
  const initPresetMeta = PRESETS.find((p) => p.value === initPreset) || PRESETS[1];

  const state = {
    preset: initPresetMeta.value,
    name: flags.name || hints.name,
    brand: flags.name || hints.name,
    slug: flags.slug || hints.slug,
    prefix: defaultPrefix,
    mainBranch: flags["main-branch"] || hints.mainBranch,
    enabledStaff: [...initPresetMeta.defaultStaff],
    customLines: null,
    customExternalRepos: null,
    qaType: flags["qa-type"] || (initPresetMeta.value === "flagship" || hints.isDesktop ? "desktop_cdp" : "web_or_cli"),
    qaTouched: Boolean(flags["qa-type"]),
    cdpPort: 9222,
    workerModel: flags.model || "gemini-4-neon",
    workerEffort: flags.effort || "high",
    quietHours: "23:30-08:30",
    forbiddenPaths: [".env"],
    forbiddenCopy: [],
  };

  if (flags.yes && fs.existsSync(teamYamlPath) && !flags.force) {
    console.error(`${c.dim("└")} ${c.red(`检测到已存在 ${teamYamlPath}，为防误覆盖已停止；重新渲染请跑 \`orca-team sync\`，强制重生成请加 \`--force\`。`)}`);
    return 1;
  }

  let wizardAction = "render";
  let setupWorktrees = Boolean(flags["setup-worktrees"]);
  let setupAutomations = Boolean(flags["setup-automations"]);
  let syncBots = Boolean(flags["sync-bots"]);

  if (!flags.yes) {
    if (fs.existsSync(teamYamlPath) && !flags.force) {
      const overwrite = await askConfirm("检测到当前目录已存在 team.yaml，是否进入向导重新生成并覆盖它？", false);
      if (!overwrite) {
        console.log(`${c.dim("└")} ${c.yellow("已保留现有 team.yaml。如需按现有配置重新渲染，请运行：orca-team sync")}`);
        return 0;
      }
    }
    wizardAction = await runStepByStepWizard(state, hints, existingPrefixes, targetDir);
    if (wizardAction === "cancel") {
      console.log(`${c.dim("└")} 已取消，未写入任何文件。`);
      return 0;
    }
  }

  const spec = {
    preset: state.preset,
    name: state.name,
    brand: state.brand,
    slug: state.slug,
    prefix: state.prefix,
    repo_path: targetDir.replace(/\\/g, "/"),
    main_branch: state.mainBranch,
    enabled_staff: state.enabledStaff,
    qa_type: state.qaType,
    cdp_port: state.cdpPort,
    worker_agent: "antigravity",
    worker_model: state.workerModel,
    worker_effort: state.workerEffort,
    quiet_hours: state.quietHours,
    forbidden_paths: state.forbiddenPaths,
    forbidden_copy: state.forbiddenCopy,
    detected_gates: hints.detectedGates,
  };
  if (state.customLines !== null) spec.lines = state.customLines;
  if (state.customExternalRepos !== null) spec.external_repos = state.customExternalRepos;

  if (flags["dry-run"]) {
    console.log(`${c.dim("│")}`);
    console.log(`${c.dim("└")} ${c.yellow("[DRY-RUN] 预览将生成的配置规格（零写入）：")}`);
    console.log(JSON.stringify(spec, null, 2));
    return 0;
  }

  const genRes = runPython(py, INIT_CONFIG_SCRIPT, ["--spec-json", JSON.stringify(spec), "--out", teamYamlPath]);
  if (genRes.status !== 0) {
    process.exit(genRes.status ?? 1);
  }
  infoLine(`${c.green("✔")} 已生成清单：${c.bold(teamYamlPath)}`);

  const checkRes = runPython(py, RENDER_SCRIPT, ["--config", teamYamlPath, "--check"]);
  if (checkRes.status !== 0) {
    process.exit(checkRes.status ?? 1);
  }

  if (wizardAction === "yaml_only") {
    console.log(`${c.dim("└")} ${c.green("已完成 team.yaml 生成与校验！微调后运行 `orca-team sync` 即可渲染全套文档。")}`);
    return 0;
  }

  if (!flags.yes) {
    console.log();
    const previewRes = runPython(py, RENDER_SCRIPT, ["--config", teamYamlPath, "--dry-run"]);
    if (previewRes.status !== 0) process.exit(previewRes.status ?? 1);

    console.log();
    setupWorktrees = await askConfirm("是否按开发线自动调用 Orca CLI 切出独立 worktree（已注册主仓时推荐选 Y）", false);
    setupAutomations = await askConfirm("是否同时幂等注册 Orca 原生零 Token 定时任务（若尚未建 Bot 建议选 N）", false);
  }

  const renderArgs = ["--config", teamYamlPath];
  if (flags.force) renderArgs.push("--force");
  if (setupWorktrees) renderArgs.push("--setup-worktrees");
  if (syncBots) renderArgs.push("--sync-bots");
  if (setupAutomations) renderArgs.push("--setup-automations");

  console.log();
  const renderRes = runPython(py, RENDER_SCRIPT, renderArgs);
  if (renderRes.status !== 0) {
    process.exit(renderRes.status ?? 1);
  }

  console.log(`
${c.green("└")}  ${c.green(c.bold("🎉 全部落盘完成！"))}接下来只需 3 步自助上线：
   1. 按需补充 ${c.cyan("docs/orchestration/PROJECT-CONTEXT.md")}（本地端口/账号/特殊约束，重跑 sync 永不覆盖）；
   2. 按 ${c.cyan("docs/orchestration/BOOTSTRAP-ORCA.md")} 在 Orca 建 Bot（SOUL 框留白、显式锁模型、上传 avatar.png），建完运行：
      ${c.cyan("orca-team sync --setup-worktrees --sync-bots --setup-automations")}
   3. 运行 ${c.cyan("orca-team doctor")} 1 秒红绿灯验收，确认全绿即可开工！
`);
  return 0;
}

function cmdSync(py, argv, checkOnly = false) {
  const { flags, positionals } = parseFlags(argv);
  const targetDir = path.resolve(positionals[0] || process.cwd());
  const configPath = path.resolve(flags.config || path.join(targetDir, "team.yaml"));
  if (!fs.existsSync(configPath)) {
    console.error(c.red(`未找到配置文件：${configPath}\n请先在项目目录运行：orca-team init`));
    return 1;
  }
  const args = ["--config", configPath];
  if (checkOnly) {
    args.push("--check");
  } else {
    if (flags["dry-run"]) args.push("--dry-run");
    if (flags.force) args.push("--force");
    if (flags["setup-worktrees"]) args.push("--setup-worktrees");
    if (flags["sync-bots"]) args.push("--sync-bots");
    if (flags["setup-automations"]) args.push("--setup-automations");
  }
  const res = runPython(py, RENDER_SCRIPT, args);
  return res.status ?? 1;
}

function cmdDoctor(py, argv) {
  const { flags, positionals } = parseFlags(argv);
  const targetDir = path.resolve(positionals[0] || process.cwd());
  const configPath = path.resolve(flags.config || path.join(targetDir, "team.yaml"));
  if (!fs.existsSync(configPath)) {
    console.error(c.red(`未找到配置文件：${configPath}\n请先在项目目录运行：orca-team init`));
    return 1;
  }
  const args = ["--config", configPath];
  if (flags.strict) args.push("--strict");
  const res = runPython(py, DOCTOR_SCRIPT, args);
  return res.status ?? 1;
}

function cmdAudit(py, argv) {
  let targetDir = process.cwd();
  let passArgs = argv;
  if (argv[0] && !argv[0].startsWith("-") && fs.existsSync(path.join(argv[0], "docs", "orchestration", "scripts", "orca-trace-audit.py"))) {
    targetDir = path.resolve(argv[0]);
    passArgs = argv.slice(1);
  }
  const auditScript = path.join(targetDir, "docs", "orchestration", "scripts", "orca-trace-audit.py");
  if (!fs.existsSync(auditScript)) {
    console.error(c.red(`未找到本项目审计脚本：${auditScript}\n请先运行：orca-team init 或 orca-team sync`));
    return 1;
  }
  const res = runPython(py, auditScript, passArgs);
  return res.status ?? 1;
}

function cmdMemory(py, argv) {
  const passArgs = [...argv];
  if (passArgs.length === 0) {
    passArgs.push("--audit-all");
  }
  if (passArgs.includes("--audit-all") && !passArgs.includes("--prefix") && !passArgs.some((a) => a.startsWith("--prefix="))) {
    const localPrefix = readPrefixFromLocalTeamYaml(process.cwd());
    if (localPrefix) {
      passArgs.push("--prefix", localPrefix);
    }
  }
  const res = runPython(py, SYNC_MEMORY_SCRIPT, passArgs);
  return res.status ?? 1;
}

async function main() {
  const rawArgs = process.argv.slice(2);
  if (rawArgs.includes("-v") || rawArgs.includes("--version")) {
    console.log(`orca-team v${PKG.version}`);
    return 0;
  }
  if (rawArgs.includes("-h") || rawArgs.includes("--help")) {
    printHelp();
    return 0;
  }

  const py = findPython();
  const cmd = rawArgs[0];

  if (!cmd || cmd.startsWith("-")) {
    return await cmdInit(py, rawArgs);
  }
  if (cmd === "init") {
    return await cmdInit(py, rawArgs.slice(1));
  }
  if (cmd === "sync") {
    return cmdSync(py, rawArgs.slice(1), false);
  }
  if (cmd === "check") {
    return cmdSync(py, rawArgs.slice(1), true);
  }
  if (cmd === "doctor") {
    return cmdDoctor(py, rawArgs.slice(1));
  }
  if (cmd === "audit") {
    return cmdAudit(py, rawArgs.slice(1));
  }
  if (cmd === "memory") {
    return cmdMemory(py, rawArgs.slice(1));
  }

  return await cmdInit(py, rawArgs);
}

main()
  .then((code) => process.exit(code ?? 0))
  .catch((err) => {
    console.error(c.red(err?.stack || err?.message || String(err)));
    process.exit(1);
  });
