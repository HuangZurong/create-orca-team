#!/usr/bin/env node
/**
 * orca-team — 类似 create-umi / create-vite 的交互式 Orca 多智能体团队脚手架 CLI。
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
const PKG = JSON.parse(fs.readFileSync(path.join(TEMPLATE_ROOT, "package.json"), "utf8"));

const USE_COLOR = Boolean(process.stdout.isTTY) && !process.env.NO_COLOR;
const c = {
  bold: (s) => (USE_COLOR ? `\x1b[1m${s}\x1b[0m` : s),
  dim: (s) => (USE_COLOR ? `\x1b[2m${s}\x1b[0m` : s),
  cyan: (s) => (USE_COLOR ? `\x1b[36m${s}\x1b[0m` : s),
  green: (s) => (USE_COLOR ? `\x1b[32m${s}\x1b[0m` : s),
  yellow: (s) => (USE_COLOR ? `\x1b[33m${s}\x1b[0m` : s),
  red: (s) => (USE_COLOR ? `\x1b[31m${s}\x1b[0m` : s),
};

const PRESETS = [
  {
    value: "lite",
    label: "lite      (4 Bot: Manager/PM/CR/QA + 1 条开发线)",
    desc: "适合单仓快速迭代、MVP 或工具项目",
  },
  {
    value: "standard",
    label: "standard  (6 Bot: +AT/Ops + 前后端双线)",
    desc: "适合标准 Web / 桌面商业项目（推荐）",
  },
  {
    value: "flagship",
    label: "flagship  (7 Bot 含按需 UI + 多线 + 外部独立仓)",
    desc: "适合多端多仓复杂产品（桌面 CDP 验货 + 服务端/AI 独立仓）",
  },
];

const QA_MODES = [
  { value: "web_or_cli", label: "web_or_cli  (Web / CLI / 接口真实环境端到端验货)" },
  { value: "desktop_cdp", label: "desktop_cdp (桌面应用真机 CDP 端口 9222 验货 + 截图)" },
];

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
  const res = spawnSync(py.cmd, [...py.prefixArgs, scriptPath, ...args], {
    stdio: opts.capture ? "pipe" : "inherit",
    encoding: "utf8",
    windowsHide: true,
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  });
  return res;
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
  const slug = baseName
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "") || "myproject";

  // 从目录名提取 2~3 位大写首字母作默认隔离前缀
  const words = baseName.split(/[^a-zA-Z0-9]+/).filter(Boolean);
  let initials = "";
  if (words.length >= 2) {
    initials = words.slice(0, 3).map((w) => w[0].toUpperCase()).join("");
  } else {
    const caps = (baseName.match(/[A-Z]/g) || []).join("");
    initials = caps.length >= 2 ? caps.slice(0, 3) : baseName.replace(/[^a-zA-Z0-9]/g, "").slice(0, 2).toUpperCase();
  }
  if (initials.length < 2) initials = (slug.replace(/[^a-z0-9]/g, "").slice(0, 2) || "PR").toUpperCase();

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
  if (fs.existsSync(path.join(targetDir, "Cargo.toml"))) {
    gates.push("cargo test");
  }
  if (fs.existsSync(path.join(targetDir, "go.mod"))) {
    gates.push("go test ./...");
  }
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

function askText(question, defaultVal = "") {
  return new Promise((resolve) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    const hint = defaultVal ? c.dim(` (${defaultVal})`) : "";
    rl.question(`${c.cyan("?")} ${c.bold(question)}${hint}: `, (ans) => {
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
  // 非交互 TTY 退化为数字选择
  if (!process.stdin.isTTY || !process.stdout.isTTY || typeof process.stdin.setRawMode !== "function") {
    return (async () => {
      console.log(`${c.cyan("?")} ${c.bold(question)}`);
      options.forEach((opt, i) => {
        console.log(`  ${i + 1}) ${opt.label}${opt.desc ? c.dim(` — ${opt.desc}`) : ""}`);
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
        `${c.cyan("?")} ${c.bold(question)} ${c.dim("(↑/↓ 切换，回车确认)")}`,
        ...options.map((opt, i) => {
          const active = i === idx;
          const pointer = active ? c.cyan("❯") : " ";
          const text = active ? c.cyan(c.bold(opt.label)) : opt.label;
          const desc = opt.desc ? c.dim(` — ${opt.desc}`) : "";
          return `  ${pointer} ${text}${desc}`;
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
        console.log(c.dim("\n已取消。"));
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
        console.log(`${c.green("✔")} ${c.bold(question)} ${c.cyan(options[idx].value)}`);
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
          ["dry-run", "force", "sync-bots", "setup-automations", "check", "audit-all", "dedupe", "include-exact", "all"].includes(key) ||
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

function printHelp() {
  console.log(`
${c.bold(c.cyan(`orca-team v${PKG.version}`))} — Orca 多智能体研发团队（Bots + Workers）交互式脚手架

${c.bold("用法:")}
  orca-team [目标目录]                 进入交互式向导，在当前/指定目录一键搭建 Orca 团队
  orca-team init [目标目录] [选项]     同上，支持非交互一键模式
  orca-team sync [目标目录] [选项]     修改 team.yaml 后重新渲染（默认保留已有台账）
  orca-team check [目标目录]           校验 team.yaml 合法性与多项目隔离边界
  orca-team audit [目标目录] [参数]    一键运行本项目只读链路与可控性体检
  orca-team memory [参数]              体检或通过官方 forget 永久清理 Bot 重复/过时记忆

${c.bold("常用选项 (init):")}
  -y, --yes                   跳过交互，使用探测到的默认值一键生成
  --preset <lite|standard|flagship>  指定预设（默认 standard）
  --name <项目名>             指定项目名
  --slug <英文短标识>          指定看门狗隔离 slug
  --prefix <【XX】>           指定 Bot 唯一隔离前缀
  --dry-run                   仅生成/预览清单，不渲染落盘文档
  --force                     覆盖已存在的 team.yaml 或动态台账

${c.bold("示例:")}
  orca-team                                    # 在当前目录交互式初始化
  orca-team init -y --preset lite              # 零交互按 lite 预设一键初始化
  orca-team sync --sync-bots --setup-automations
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

async function cmdInit(py, argv) {
  const { flags, positionals } = parseFlags(argv);
  const targetDir = path.resolve(positionals[0] || process.cwd());
  const teamYamlPath = path.join(targetDir, "team.yaml");

  console.log(`\n${c.bold(c.cyan("🐋 orca-team"))} ${c.dim(`v${PKG.version}`)} — Orca 多智能体研发团队初始化\n`);
  console.log(`${c.dim("目标目录:")} ${targetDir}`);

  const hints = detectProjectHints(targetDir);
  const existingPrefixes = getExistingPrefixes(py);
  if (hints.detectedGates.length > 0) {
    console.log(`${c.dim("探测门禁:")} ${hints.detectedGates.join(" ; ")}`);
  }
  if (existingPrefixes.length > 0) {
    console.log(`${c.dim("本机已有前缀:")} ${existingPrefixes.join(" ")} ${c.dim("(请避免重复)")}`);
  }
  console.log();

  let preset = flags.preset || (hints.isDesktop ? "flagship" : "standard");
  let name = flags.name || hints.name;
  let slug = flags.slug || hints.slug;
  let prefix = flags.prefix || hints.defaultPrefix;
  let mainBranch = flags["main-branch"] || hints.mainBranch;
  let qaType = flags["qa-type"] || (preset === "flagship" || hints.isDesktop ? "desktop_cdp" : "web_or_cli");
  let workerModel = flags.model || "gemini-4-neon";
  let setupAutomations = Boolean(flags["setup-automations"]);

  // 自动避开本机已有前缀的默认值
  if (!flags.prefix && existingPrefixes.includes(prefix)) {
    const base = prefix.replace(/[【】\[\]]/g, "");
    for (let i = 2; i <= 9; i++) {
      const cand = `【${base}${i}】`;
      if (!existingPrefixes.includes(cand)) {
        prefix = cand;
        break;
      }
    }
  }

  if (flags.yes && fs.existsSync(teamYamlPath) && !flags.force) {
    console.error(c.red(`检测到已存在 ${teamYamlPath}，为防误覆盖已停止；重新渲染请跑 \`orca-team sync\`，强制重生成请加 \`--force\`。`));
    return 1;
  }

  if (!flags.yes) {
    if (fs.existsSync(teamYamlPath) && !flags.force) {
      const overwrite = await askConfirm("检测到当前目录已存在 team.yaml，是否重新生成覆盖它？", false);
      if (!overwrite) {
        console.log(c.yellow("已保留现有 team.yaml。如需按现有配置重新渲染，请运行：orca-team sync"));
        return 0;
      }
    }

    const defaultPresetIdx = Math.max(0, PRESETS.findIndex((p) => p.value === preset));
    preset = await askSelect("选择团队预设规模", PRESETS, defaultPresetIdx);
    name = await askText("项目名称", name);
    slug = (await askText("英文短标识 slug（用于看门狗状态隔离）", slug))
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-");

    while (true) {
      prefix = await askText("Bot 唯一隔离前缀（如 【MP】，多项目必须唯一）", prefix);
      if (prefix.length < 2) {
        console.log(c.red("  前缀至少 2 个字符，请重新输入。"));
        continue;
      }
      if (existingPrefixes.includes(prefix)) {
        const useAnyway = await askConfirm(
          c.yellow(`本机 Orca 已有项目使用前缀 ${prefix}，继续共用会导致看门狗串扰，仍要使用吗？`),
          false
        );
        if (!useAnyway) continue;
      }
      break;
    }

    mainBranch = await askText("主干分支名", mainBranch);
    const defaultQaIdx = preset === "flagship" || hints.isDesktop ? 1 : 0;
    qaType = await askSelect("QA 端到端验货模式", QA_MODES, defaultQaIdx);
    workerModel = await askText("动态 Worker 锁定模型（agent=antigravity, effort=high）", workerModel);
    setupAutomations = await askConfirm("渲染后顺手注册 Orca 原生零 Token 定时任务（若尚未建 Bot 建议选 N）", false);
  }

  const spec = {
    preset,
    name,
    brand: name,
    slug,
    prefix,
    repo_path: targetDir.replace(/\\/g, "/"),
    main_branch: mainBranch,
    qa_type: qaType,
    worker_agent: "antigravity",
    worker_model: workerModel,
    worker_effort: "high",
    detected_gates: hints.detectedGates,
  };

  if (flags["dry-run"]) {
    console.log(c.yellow("\n[DRY-RUN] 预览将生成的配置规格（零写入）："));
    console.log(JSON.stringify(spec, null, 2));
    return 0;
  }

  const genRes = runPython(py, INIT_CONFIG_SCRIPT, ["--spec-json", JSON.stringify(spec), "--out", teamYamlPath]);
  if (genRes.status !== 0) {
    process.exit(genRes.status ?? 1);
  }
  console.log(`\n${c.green("✔")} 已生成清单：${c.bold(teamYamlPath)}`);

  // 前置校验 + dry-run 预览
  const checkRes = runPython(py, RENDER_SCRIPT, ["--config", teamYamlPath, "--check"]);
  if (checkRes.status !== 0) {
    process.exit(checkRes.status ?? 1);
  }

  console.log();
  const previewRes = runPython(py, RENDER_SCRIPT, ["--config", teamYamlPath, "--dry-run"]);
  if (previewRes.status !== 0) {
    process.exit(previewRes.status ?? 1);
  }

  if (!flags.yes) {
    console.log();
    const go = await askConfirm("确认将以上团队文档、Bot 画像与项目隔离脚本写入当前目录？", true);
    if (!go) {
      console.log(c.yellow("已停止渲染（team.yaml 已保留，随时可运行 `orca-team sync` 继续）。"));
      return 0;
    }
  }

  const renderArgs = ["--config", teamYamlPath];
  if (flags.force) renderArgs.push("--force");
  if (flags["sync-bots"]) renderArgs.push("--sync-bots");
  if (setupAutomations) renderArgs.push("--setup-automations");

  console.log();
  const renderRes = runPython(py, RENDER_SCRIPT, renderArgs);
  if (renderRes.status !== 0) {
    process.exit(renderRes.status ?? 1);
  }

  console.log(`
${c.green(c.bold("🎉 初始化完成！"))}接下来只需 2 步即可开工：
  1. 按需微调 ${c.cyan("team.yaml")} 中的开发线白名单与门禁命令，改完运行 ${c.cyan("orca-team sync")}；
  2. 按 ${c.cyan("docs/orchestration/BOOTSTRAP-ORCA.md")} 在 Orca 建好 Bot 后，运行：
     ${c.cyan("orca-team sync --sync-bots --setup-automations")}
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
    if (flags["sync-bots"]) args.push("--sync-bots");
    if (flags["setup-automations"]) args.push("--setup-automations");
  }
  const res = runPython(py, RENDER_SCRIPT, args);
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
  // 在项目目录运行 `orca-team memory --audit-all` 且未指定 --prefix 时，自动读取本地 team.yaml 的 prefix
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
  if (cmd === "audit") {
    return cmdAudit(py, rawArgs.slice(1));
  }
  if (cmd === "memory") {
    return cmdMemory(py, rawArgs.slice(1));
  }

  // `orca-team ./my-app` 当作 `orca-team init ./my-app`
  return await cmdInit(py, rawArgs);
}

main()
  .then((code) => process.exit(code ?? 0))
  .catch((err) => {
    console.error(c.red(err?.stack || err?.message || String(err)));
    process.exit(1);
  });
