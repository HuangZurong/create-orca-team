#!/usr/bin/env python3
from __future__ import annotations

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


class TestOrcaTeamTemplate(unittest.TestCase):
    def test_dry_run_writes_zero_files_for_all_presets(self) -> None:
        for name, preset_path, _ in PRESETS:
            with self.subTest(preset=name):
                with tempfile.TemporaryDirectory() as tmp:
                    out_dir = Path(tmp) / name
                    res = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir), "--dry-run")
                    self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
                    self.assertFalse(out_dir.exists(), "dry-run must not create target directory or files")
                    self.assertIn("[DRY-RUN]", res.stdout)

    def test_render_all_presets_and_verify_audit_script(self) -> None:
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
                        "docs/orchestration/BOOTSTRAP-ORCA.md",
                        "docs/开发计划/顺手微优化池.md",
                        "docs/orchestration/scripts/orca-trace-audit.py",
                    ]
                    for rel in expected_docs:
                        p = out_dir / rel
                        self.assertTrue(p.exists(), f"missing rendered file: {rel}")

                    for folder in expected_folders:
                        self.assertTrue((out_dir / "docs/orchestration/bot-profiles" / folder / "SOUL.md").exists())
                        self.assertTrue((out_dir / "docs/orchestration/bot-profiles" / folder / "MEMORY.md").exists())

                    audit_py = out_dir / "docs/orchestration/scripts/orca-trace-audit.py"
                    audit_src = audit_py.read_text(encoding="utf-8")
                    self.assertEqual(placeholder_rx.findall(audit_src), [], "leftover placeholders in rendered audit script")

                    # Syntax compile check
                    py_compile.compile(str(audit_py), doraise=True)

                    # Quick-wins precheck should exit 1 when pool is empty
                    qw_empty = run_py(audit_py, "--quickwins-precheck")
                    self.assertEqual(qw_empty.returncode, 1, msg=qw_empty.stdout + qw_empty.stderr)

                    # Add a real QW-001 item and verify quickwins-precheck exits 0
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

    def test_rerender_preserves_mutable_ledgers_unless_forced(self) -> None:
        preset_path = TEMPLATE_ROOT / "presets" / "lite.yaml"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "proj"
            r1 = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir))
            self.assertEqual(r1.returncode, 0, msg=r1.stderr)

            backlog = out_dir / "docs/orchestration/BACKLOG.md"
            pool = out_dir / "docs/开发计划/顺手微优化池.md"
            backlog.write_text(backlog.read_text(encoding="utf-8") + "\n<!-- USER_CUSTOM_BACKLOG -->\n", encoding="utf-8")
            pool.write_text(pool.read_text(encoding="utf-8") + "\n<!-- USER_CUSTOM_POOL -->\n", encoding="utf-8")

            r2 = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir))
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            self.assertIn("USER_CUSTOM_BACKLOG", backlog.read_text(encoding="utf-8"))
            self.assertIn("USER_CUSTOM_POOL", pool.read_text(encoding="utf-8"))

            r3 = run_py(RENDER_SCRIPT, "--config", str(preset_path), "--target", str(out_dir), "--force")
            self.assertEqual(r3.returncode, 0, msg=r3.stderr)
            self.assertNotIn("USER_CUSTOM_BACKLOG", backlog.read_text(encoding="utf-8"))
            self.assertNotIn("USER_CUSTOM_POOL", pool.read_text(encoding="utf-8"))

    def test_sync_bot_memory_dedupe_and_match_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem = Path(tmp) / "MEMORY.md"
            mem.write_text(
                "# Test MEMORY\n\n"
                "- 唯一规则 A\n"
                "- **唯一规则 A**\n"
                "- 旧服务器地址 10.0.0.1 已废弃\n",
                encoding="utf-8",
            )
            r_dedupe = run_py(
                SYNC_MEMORY_SCRIPT, "--bot", "【TEST】Manager", "--memory-file", str(mem), "--dedupe", "--dry-run"
            )
            self.assertEqual(r_dedupe.returncode, 0, msg=r_dedupe.stderr + r_dedupe.stdout)
            self.assertIn("命中 1 条待遗忘记忆", r_dedupe.stdout)

            r_match = run_py(
                SYNC_MEMORY_SCRIPT, "--bot", "【TEST】Manager", "--memory-file", str(mem), "--match", "10\\.0\\.0\\.1", "--dry-run"
            )
            self.assertEqual(r_match.returncode, 0, msg=r_match.stderr + r_match.stdout)
            self.assertIn("旧服务器地址", r_match.stdout)

    def test_no_private_project_leakage_in_template_repo(self) -> None:
        # Ensure template repo contains zero private credentials, hostnames, or project-specific identifiers
        forbidden_tokens = [
            "cpolar.cn",
            "192.168.10.68",
            "WIN-A0RFJV2MGJK",
            "开店啦",
            "Commergent-Server",
            "【CG】",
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
