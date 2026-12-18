#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import py_compile
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TEMPLATE_ROOT = Path(__file__).resolve().parents[1]
RENDER_SCRIPT = TEMPLATE_ROOT / "scripts" / "render_team.py"
SYNC_MEMORY_SCRIPT = TEMPLATE_ROOT / "scripts" / "sync_bot_memory.py"
PRESETS = [
    ("lite", TEMPLATE_ROOT / "presets" / "lite.yaml", ["mp-manager", "mp-pm", "mp-cr", "mp-qa"]),
    ("standard", TEMPLATE_ROOT / "presets" / "standard.yaml", ["ma-manager", "ma-pm", "ma-at", "ma-cr", "ma-qa", "ma-ops"]),
    ("flagship", TEMPLATE_ROOT / "presets" / "flagship.yaml", ["fs-manager", "fs-pm", "fs-at", "fs-ui", "fs-cr", "fs-qa", "fs-ops", "fs-server", "fs-ai"]),
]


def run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def load_module_from_path(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestOrcaTeamTemplate(unittest.TestCase):
    def test_check_flag_validates_all_presets_and_rejects_bad_configs(self) -> None:
        for name, preset_path, _ in PRESETS:
            with self.subTest(preset=name):
                res = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--check")
                self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
                self.assertIn("[CHECK OK]", res.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            bad_cfg = {
                "project": {"name": "Bad", "slug": "bad", "prefix": "【BD】", "repo_path": "D:/tmp/bad"},
                "staff_bots": [
                    {"key": "manager", "folder": "bd-mgr", "name": "NoPrefixManager", "enabled": True},
                ],
                "lines": [],
            }
            p = Path(tmp) / "bad.json"
            p.write_text(json.dumps(bad_cfg), encoding="utf-8")
            res = run_py(RENDER_SCRIPT, "--config", str(p), "--check")
            self.assertNotEqual(res.returncode, 0, "must reject bot missing project prefix")

            dup_wt_cfg = {
                "project": {"name": "Bad2", "slug": "bad2", "prefix": "【B2】", "repo_path": "D:/tmp/bad2"},
                "staff_bots": [
                    {"key": "manager", "folder": "b2-mgr", "name": "【B2】Manager", "enabled": True},
                ],
                "lines": [
                    {"id": "a", "worktree": "D:/tmp/same"},
                    {"id": "b", "worktree": "D:/tmp/same/"},
                ],
            }
            p2 = Path(tmp) / "dup_wt.json"
            p2.write_text(json.dumps(dup_wt_cfg), encoding="utf-8")
            res2 = run_py(RENDER_SCRIPT, "--config", str(p2), "--check")
            self.assertNotEqual(res2.returncode, 0, "must reject two lines sharing one worktree")

    def test_dry_run_writes_zero_files_for_all_presets(self) -> None:
        for name, preset_path, _ in PRESETS:
            with self.subTest(preset=name):
                with tempfile.TemporaryDirectory() as tmp:
                    out_dir = Path(tmp) / name
                    res = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir), "--dry-run")
                    self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
                    self.assertFalse(out_dir.exists(), "dry-run must not create target directory or files")
                    self.assertIn("[DRY-RUN]", res.stdout)

    def test_render_all_presets_governance_alignment_and_audit_script(self) -> None:
        placeholder_rx = re.compile(r"__[A-Z0-9_]{3,}__")
        for name, preset_path, expected_folders in PRESETS:
            with self.subTest(preset=name):
                with tempfile.TemporaryDirectory() as tmp:
                    out_dir = Path(tmp) / name
                    res = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir))
                    self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

                    expected_docs = [
                        "docs/orchestration/README.md",
                        "docs/orchestration/MANAGER.md",
                        "docs/orchestration/STAFF-BOTS.md",
                        "docs/orchestration/LINE-BOTS.md",
                        "docs/orchestration/BACKLOG.md",
                        "docs/orchestration/REGRESSION-SUITE.md",
                        "docs/orchestration/PROJECT-CONTEXT.md",
                        "docs/orchestration/BOOTSTRAP-ORCA.md",
                        "docs/orchestration/reports/.gitkeep",
                        "docs/orchestration/reports/evidence/.gitkeep",
                        "docs/开发计划/顺手微优化池.md",
                        "docs/orchestration/scripts/orca-trace-audit.py",
                    ]
                    for rel in expected_docs:
                        p = out_dir / rel
                        self.assertTrue(p.exists(), f"missing rendered file: {rel}")

                    # Governance SSOT alignment checks (3A single-writer + 4A QA-before-CR + UI_IMPACT)
                    readme_txt = (out_dir / "docs/orchestration/README.md").read_text(encoding="utf-8")
                    staff_txt = (out_dir / "docs/orchestration/STAFF-BOTS.md").read_text(encoding="utf-8")
                    backlog_txt = (out_dir / "docs/orchestration/BACKLOG.md").read_text(encoding="utf-8")
                    bootstrap_txt = (out_dir / "docs/orchestration/BOOTSTRAP-ORCA.md").read_text(encoding="utf-8")
                    self.assertIn("先验货再终审", readme_txt)
                    self.assertIn("UI_IMPACT: none | yes", staff_txt)
                    self.assertIn("3A 单写者铁律", backlog_txt)
                    # PowerShell prompt must use single-quoted literal with no backtick expansion hazards
                    self.assertIn("--prompt '", bootstrap_txt)
                    for line in bootstrap_txt.splitlines():
                        if line.startswith("orca automations create"):
                            self.assertNotIn("`", line, f"backtick found in PowerShell command: {line}")

                    for folder in expected_folders:
                        self.assertTrue((out_dir / "docs/orchestration/bot-profiles" / folder / "SOUL.md").exists())
                        self.assertTrue((out_dir / "docs/orchestration/bot-profiles" / folder / "MEMORY.md").exists())
                        self.assertTrue((out_dir / "docs/orchestration/bot-profiles" / folder / "avatar.png").exists())

                    audit_py = out_dir / "docs/orchestration/scripts/orca-trace-audit.py"
                    audit_src = audit_py.read_text(encoding="utf-8")
                    self.assertEqual(placeholder_rx.findall(audit_src), [], "leftover placeholders in rendered audit script")

                    py_compile.compile(str(audit_py), doraise=True)

                    # Quick-wins precheck exits 1 when pool is empty
                    qw_empty = run_py(audit_py, "--quickwins-precheck")
                    self.assertEqual(qw_empty.returncode, 1, msg=qw_empty.stdout + qw_empty.stderr)

                    # Add QW-001 row and verify quickwins-precheck exits 0
                    pool_file = out_dir / "docs/开发计划/顺手微优化池.md"
                    pool_txt = pool_file.read_text(encoding="utf-8")
                    pool_txt = pool_txt.replace(
                        "| *(暂无，有新微优化时按 `QW-001` 顺延追加)* | - | - | - | - | - | - |",
                        "| `QW-001` | 2026-12-13 | 按钮文案更清晰 | 首页 | P2 | 本周五前 | 待排期 |",
                    )
                    pool_file.write_text(pool_txt, encoding="utf-8")
                    qw_nonempty = run_py(audit_py, "--quickwins-precheck")
                    self.assertEqual(qw_nonempty.returncode, 0, msg=qw_nonempty.stdout + qw_nonempty.stderr)
                    self.assertIn("QW-001", qw_nonempty.stdout)

    def test_multi_project_isolation_worktree_matcher_and_zero_bleed(self) -> None:
        preset_path = TEMPLATE_ROOT / "presets" / "flagship.yaml"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "flagship-desktop"
            res = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir))
            self.assertEqual(res.returncode, 0, msg=res.stderr)

            audit_py = out_dir / "docs/orchestration/scripts/orca-trace-audit.py"
            mod = load_module_from_path("rendered_flagship_audit", audit_py)

            # Generic directory names like 'app' or 'agent' must NEVER pollute PROJECT_REPO_KEYWORDS
            self.assertNotIn("app", mod.PROJECT_REPO_KEYWORDS)
            self.assertNotIn("agent", mod.PROJECT_REPO_KEYWORDS)

            # Positive matches (including Orca's <uuid>::<abs_path> format)
            self.assertTrue(mod.is_project_worktree(f"54c96010::{out_dir.as_posix()}"))
            self.assertTrue(mod.is_project_worktree("54c96010::C:/Users/you/orca/workspaces/flagship-desktop/feat-1"))
            self.assertTrue(mod.is_project_worktree("54c96010::C:/Users/you/worktrees/flagship/app"))
            self.assertTrue(mod.is_project_worktree("17068654::D:/workspace/code/flagship-server"))
            self.assertTrue(mod.is_project_worktree("3dfe166d::D:/workspace/code/flagship-ai"))

            # Negative matches (other projects with generic names like app/agent must NOT match)
            self.assertFalse(mod.is_project_worktree("d8b3d68f::C:/Users/you/orca/workspaces/intelligent-analysis/bug-77"))
            self.assertFalse(mod.is_project_worktree("99999999::C:/Users/you/orca/workspaces/other-proj/app"))
            self.assertFalse(mod.is_project_worktree("88888888::C:/Users/you/AppData/Local/other/agent"))
            self.assertFalse(mod.is_project_worktree("77777777::D:/workspace/code/unrelated-app"))

            # Running --precheck --dry-run on a brand-new prefix with 0 bots on this machine MUST NOT bleed other projects
            pre = run_py(audit_py, "--precheck", "--dry-run")
            self.assertEqual(pre.returncode, 1, msg=f"uncreated project bled alerts from other projects: {pre.stdout}")

    def test_rerender_preserves_mutable_ledgers_unless_forced(self) -> None:
        preset_path = TEMPLATE_ROOT / "presets" / "lite.yaml"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "proj"
            r1 = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir))
            self.assertEqual(r1.returncode, 0, msg=r1.stderr)

            backlog = out_dir / "docs/orchestration/BACKLOG.md"
            pool = out_dir / "docs/开发计划/顺手微优化池.md"
            ctx = out_dir / "docs/orchestration/PROJECT-CONTEXT.md"
            backlog.write_text(backlog.read_text(encoding="utf-8") + "\n<!-- USER_CUSTOM_BACKLOG -->\n", encoding="utf-8")
            pool.write_text(pool.read_text(encoding="utf-8") + "\n<!-- USER_CUSTOM_POOL -->\n", encoding="utf-8")
            ctx.write_text(ctx.read_text(encoding="utf-8") + "\n<!-- USER_CUSTOM_CTX -->\n", encoding="utf-8")

            r2 = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir))
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            self.assertIn("USER_CUSTOM_BACKLOG", backlog.read_text(encoding="utf-8"))
            self.assertIn("USER_CUSTOM_POOL", pool.read_text(encoding="utf-8"))
            self.assertIn("USER_CUSTOM_CTX", ctx.read_text(encoding="utf-8"))

            r3 = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir), "--force")
            self.assertEqual(r3.returncode, 0, msg=r3.stderr)
            self.assertNotIn("USER_CUSTOM_BACKLOG", backlog.read_text(encoding="utf-8"))
            self.assertNotIn("USER_CUSTOM_POOL", pool.read_text(encoding="utf-8"))
            self.assertNotIn("USER_CUSTOM_CTX", ctx.read_text(encoding="utf-8"))

    def test_sync_bot_memory_variant_vs_exact_dup_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem = Path(tmp) / "MEMORY.md"
            mem.write_text(
                "# Test MEMORY\n\n"
                "- 唯一规则 A\n"
                "- **唯一规则 A**\n"
                "- 完全字面重复行\n"
                "- 完全字面重复行\n"
                "- 旧服务器地址 10.0.0.1 已废弃\n",
                encoding="utf-8",
            )
            # Default --dedupe must forget only the format variant and skip [EXACT-DUP] to prevent wiping both copies
            r_dedupe = run_py(
                SYNC_MEMORY_SCRIPT, "--bot", "【TEST】Manager", "--memory-file", str(mem), "--dedupe", "--dry-run"
            )
            self.assertEqual(r_dedupe.returncode, 0, msg=r_dedupe.stderr + r_dedupe.stdout)
            self.assertIn("[EXACT-DUP]", r_dedupe.stdout)
            self.assertIn("命中 1 条待遗忘记忆", r_dedupe.stdout)

            # With --include-exact it includes both variant and exact duplicate
            r_inc = run_py(
                SYNC_MEMORY_SCRIPT,
                "--bot", "【TEST】Manager",
                "--memory-file", str(mem),
                "--dedupe", "--include-exact", "--dry-run",
            )
            self.assertEqual(r_inc.returncode, 0, msg=r_inc.stderr + r_inc.stdout)
            self.assertIn("命中 2 条待遗忘记忆", r_inc.stdout)

            r_match = run_py(
                SYNC_MEMORY_SCRIPT, "--bot", "【TEST】Manager", "--memory-file", str(mem), "--match", "10\\.0\\.0\\.1", "--dry-run"
            )
            self.assertEqual(r_match.returncode, 0, msg=r_match.stderr + r_match.stdout)
            self.assertIn("旧服务器地址", r_match.stdout)

    def test_orca_team_cli_end_to_end(self) -> None:
        cli = TEMPLATE_ROOT / "bin" / "orca-team.mjs"
        with tempfile.TemporaryDirectory() as tmp:
            proj_dir = Path(tmp) / "OrderHub"
            proj_dir.mkdir()
            (proj_dir / "package.json").write_text(
                json.dumps({"name": "order-hub", "scripts": {"test": "vitest run", "build": "vite build"}}),
                encoding="utf-8",
            )

            # 1. orca-team init -y generates team.yaml + full orchestration suite
            r_init = subprocess.run(
                ["node", str(cli), "init", str(proj_dir), "-y", "--preset", "standard", "--prefix", "【OH】"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertEqual(r_init.returncode, 0, msg=r_init.stderr + r_init.stdout)
            team_yaml = proj_dir / "team.yaml"
            self.assertTrue(team_yaml.exists())
            yaml_txt = team_yaml.read_text(encoding="utf-8")
            self.assertIn("【OH】Manager", yaml_txt)
            self.assertIn("npm test", yaml_txt)
            self.assertTrue((proj_dir / "docs/orchestration/README.md").exists())
            self.assertTrue((proj_dir / "docs/orchestration/bot-profiles/oh-manager/SOUL.md").exists())

            # 2. Re-running init -y without --force refuses to overwrite existing team.yaml
            r_dup = subprocess.run(
                ["node", str(cli), "init", str(proj_dir), "-y"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertNotEqual(r_dup.returncode, 0)

            # 3. orca-team check & sync --dry-run & audit --quickwins-precheck
            r_chk = subprocess.run(
                ["node", str(cli), "check", str(proj_dir)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertEqual(r_chk.returncode, 0, msg=r_chk.stderr + r_chk.stdout)
            self.assertIn("[CHECK OK]", r_chk.stdout)

            r_sync = subprocess.run(
                ["node", str(cli), "sync", str(proj_dir), "--dry-run", "--setup-worktrees"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertEqual(r_sync.returncode, 0, msg=r_sync.stderr + r_sync.stdout)
            self.assertIn("[PRESERVE]", r_sync.stdout)
            self.assertIn("幂等初始化 Orca 开发线 Worktrees", r_sync.stdout)

            r_doc = subprocess.run(
                ["node", str(cli), "doctor", str(proj_dir)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertEqual(r_doc.returncode, 0, msg=r_doc.stderr + r_doc.stdout)
            self.assertIn("orca-team doctor", r_doc.stdout)
            self.assertIn("体检结论", r_doc.stdout)

            r_audit = subprocess.run(
                ["node", str(cli), "audit", str(proj_dir), "--quickwins-precheck"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertEqual(r_audit.returncode, 1, msg=r_audit.stderr + r_audit.stdout)

    def test_step_by_step_interactive_wizard_with_backtrack_and_custom_items(self) -> None:
        cli = TEMPLATE_ROOT / "bin" / "orca-team.mjs"
        with tempfile.TemporaryDirectory() as tmp:
            proj_dir = Path(tmp) / "ShopFlow"
            proj_dir.mkdir()
            # Pipe answers step-by-step through Steps 1..6, jump back to Step 1, then confirm render
            answers = "\n".join([
                # Step 1: name, brand, slug, prefix, mainBranch
                "ShopFlow", "商流助手", "shopflow", "【SF】", "main",
                # Step 2: preset=2 (standard), staff multiselect=manager,pm,at,cr,qa (drop ops)
                "2", "manager,pm,at,cr,qa",
                # Step 3: mode=2 (custom lines), line 1 (name, id, scope, wl, gates, more=y), line 2 (..., more=n)
                "2",
                "前端线", "fe", "前端页面与组件", "web/**", "pnpm test", "y",
                "后端线", "be", "服务端接口", "api/**", "go test ./...", "n",
                # Step 4: mode=2 (add 1 custom external repo), key, name, repo_path, branch, scope, gates, more=n
                "2",
                "gateway", "Gateway", f"{Path(tmp).as_posix()}/shopflow-gateway", "master", "网关鉴权与路由", "pytest", "n",
                # Step 5: qa=1 (web_or_cli), model, effort=1 (high), quietHours, forbiddenPaths, forbiddenCopy
                "1", "gemini-4-neon", "1", "23:00-08:00", ".env, secrets/**", "内部代号",
                # Step 6: choose 3 (edit Step 1!) -> tweak name/brand/slug/prefix/branch -> choose 1 (render) -> worktrees=n -> automations=n
                "3",
                "ShopFlowPro", "商流专业版", "shopflow", "【SF】", "main",
                "1",
                "n",
                "n",
            ]) + "\n"

            res = subprocess.run(
                ["node", str(cli), "init", str(proj_dir)],
                input=answers,
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
            self.assertIn("Step 1/6", res.stdout)
            self.assertIn("Step 6/6", res.stdout)

            yaml_txt = (proj_dir / "team.yaml").read_text(encoding="utf-8")
            self.assertIn("name: ShopFlowPro", yaml_txt)
            self.assertIn("【SF】AT", yaml_txt)
            self.assertNotIn("【SF】Ops", yaml_txt)
            self.assertIn("【SF】Gateway", yaml_txt)
            self.assertIn("23:00-08:00", yaml_txt)
            self.assertIn("内部代号", yaml_txt)

            # Verify rendered profiles match trimmed staff + custom external repo
            profiles = proj_dir / "docs/orchestration/bot-profiles"
            self.assertTrue((profiles / "sf-manager/SOUL.md").exists())
            self.assertTrue((profiles / "sf-at/SOUL.md").exists())
            self.assertFalse((profiles / "sf-ops/SOUL.md").exists())
            self.assertTrue((profiles / "sf-gateway/SOUL.md").exists())

            line_doc = (proj_dir / "docs/orchestration/LINE-BOTS.md").read_text(encoding="utf-8")
            self.assertIn("前端线", line_doc)
            self.assertIn("后端线", line_doc)
            self.assertIn("【SF】Gateway", line_doc)

    def test_research_role_renders_boundaries_dirs_and_avatar(self) -> None:
        import yaml

        cfg = yaml.safe_load((TEMPLATE_ROOT / "presets" / "lite.yaml").read_text(encoding="utf-8"))
        cfg["staff_bots"].append(
            {"key": "research", "folder": "mp-research", "name": "【MP】Research", "enabled": True}
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "team.json"
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            out_dir = Path(tmp) / "proj"
            res = run_py(RENDER_SCRIPT, "--config", str(cfg_path), "--target", str(out_dir))
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)

            staff_txt = (out_dir / "docs/orchestration/STAFF-BOTS.md").read_text(encoding="utf-8")
            self.assertIn("调研分析师", staff_txt)
            self.assertIn("无来源不下结论", staff_txt)
            self.assertIn("不可信数据", staff_txt)
            self.assertIn("竞品调研 / 技术选型调研", (out_dir / "docs/orchestration/MANAGER.md").read_text(encoding="utf-8"))
            self.assertTrue((out_dir / "docs/research/competitors/.gitkeep").exists())
            self.assertTrue((out_dir / "docs/research/tech/.gitkeep").exists())
            prof = out_dir / "docs/orchestration/bot-profiles/mp-research"
            self.assertTrue((prof / "SOUL.md").exists())
            self.assertTrue((prof / "avatar.png").exists())
            self.assertIn("不替 PM / AT / 人类做产品或架构决策", (prof / "SOUL.md").read_text(encoding="utf-8"))

        # Presets without research must NOT create docs/research
        with tempfile.TemporaryDirectory() as tmp2:
            out2 = Path(tmp2) / "proj"
            r2 = run_py(RENDER_SCRIPT, "--config", str(TEMPLATE_ROOT / "presets" / "lite.yaml"), "--target", str(out2))
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            self.assertFalse((out2 / "docs/research").exists())

    def test_no_private_project_leakage_in_template_repo(self) -> None:
        forbidden_tokens = [
            "cpolar.cn",
            "192.168.10.68",
            "WIN-A0RFJV2MGJK",
            "开店啦",
            "Commergent",
            "【CG】",
            "workspace\\code\\pai",
            "workspace/code/pai",
            "hzr.HZR",
        ]
        for path in TEMPLATE_ROOT.rglob("*"):
            if not path.is_file():
                continue
            if ".git" in path.parts or "__pycache__" in path.parts or path.resolve() == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for tok in forbidden_tokens:
                self.assertNotIn(tok, text, f"Found private token {tok!r} in {path}")


if __name__ == "__main__":
    unittest.main()
