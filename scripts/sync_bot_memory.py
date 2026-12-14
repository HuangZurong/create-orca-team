#!/usr/bin/env python3
"""
Orca Bot 记忆卫生工具（安全封装官方 `orca bot memory forget`）。

为什么需要本工具？
  Orca 会在 %APPDATA%\\orca\\bot-memory-history\\*.json 保留记忆历史，若外部直接手删
  ~/.orca/bots/<folder>/MEMORY.md 中的行，Orca 后台同步会自动把删掉的行“复活”回来。
  唯一永久清理方式是调用官方 CLI：`orca bot memory forget --bot "<name>" --fact "<fact>" --json`。

用法：
  # 1. 只读体检所有匹配前缀的 Bot 记忆体积与重复行
  python scripts/sync_bot_memory.py --audit-all --prefix "【FS】"

  # 2. 按正则预览并永久清理某 Bot 的过时记忆
  python scripts/sync_bot_memory.py --bot "【FS】Manager" --match "旧地址|过期规则" --dry-run
  python scripts/sync_bot_memory.py --bot "【FS】Manager" --match "旧地址|过期规则"

  # 3. 检测并去重某 Bot 的重复记忆条目
  python scripts/sync_bot_memory.py --bot "【FS】Manager" --dedupe --dry-run
  python scripts/sync_bot_memory.py --bot "【FS】Manager" --dedupe
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path


def find_orca_exe() -> str | None:
    found = shutil.which("orca")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cand = Path(local_app) / "Programs" / "orca" / "resources" / "bin" / "orca.exe"
        if cand.exists():
            return str(cand)
    return None


def ro_connect(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        return None
    return sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)


def discover_bots() -> list[dict[str, str]]:
    """Discover local Orca bots and map each to its ~/.orca/bots/<folder> directory."""
    appdata_env = os.environ.get("APPDATA")
    bots_root = Path.home() / ".orca" / "bots"
    results: list[dict[str, str]] = []

    if appdata_env:
        db_path = Path(appdata_env) / "orca" / "profiles" / "local-default" / "profile-state.db"
        con = ro_connect(db_path)
        if con:
            try:
                fws_map: dict[str, str] = {}
                row_fw = con.execute(
                    "SELECT payload FROM profile_state_documents WHERE domain='folderWorkspaces'"
                ).fetchone()
                if row_fw and row_fw[0]:
                    for fw in json.loads(row_fw[0]):
                        fid = fw.get("id")
                        fpath = fw.get("path") or fw.get("folderPath")
                        if fid and fpath:
                            fws_map[str(fid)] = str(fpath)

                seen_ids: set[str] = set()
                for (payload,) in con.execute(
                    "SELECT payload FROM profile_state_documents WHERE domain IN ('bots', 'botsNewerAgents')"
                ).fetchall():
                    if not payload:
                        continue
                    for b in json.loads(payload):
                        if not isinstance(b, dict):
                            continue
                        bid = str(b.get("id") or "")
                        if bid and bid in seen_ids:
                            continue
                        if bid:
                            seen_ids.add(bid)
                        name = str(b.get("name") or "").strip()
                        if not name:
                            continue
                        dir_path = ""
                        fws_id = str(b.get("folderWorkspaceId") or "")
                        if fws_id and fws_id in fws_map:
                            dir_path = fws_map[fws_id]
                        elif b.get("workspacePath"):
                            dir_path = str(b["workspacePath"])
                        elif b.get("folder") and (bots_root / str(b["folder"])).exists():
                            dir_path = str(bots_root / str(b["folder"]))
                        elif b.get("slug") and (bots_root / str(b["slug"])).exists():
                            dir_path = str(bots_root / str(b["slug"]))
                        results.append({"name": name, "dir": dir_path})
            finally:
                con.close()

    if not results and bots_root.exists():
        for d in sorted(bots_root.iterdir()):
            if d.is_dir() and ((d / "MEMORY.md").exists() or (d / "SOUL.md").exists()):
                results.append({"name": d.name, "dir": str(d)})
    return results


def parse_memory_facts(memory_path: Path) -> list[str]:
    if not memory_path.exists():
        return []
    facts: list[str] = []
    for raw in memory_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if line.startswith("- ") or line.startswith("* "):
            text = line[2:].strip()
            if text:
                facts.append(text)
    return facts


def normalize_fact_key(fact: str) -> str:
    s = re.sub(r"\s+", " ", fact.strip().lower())
    s = re.sub(r"[`*_~]+", "", s)
    return s


def classify_duplicates(facts: list[str]) -> tuple[list[str], list[str]]:
    """
    区分两类重复：
    - variant_dups：规范化后重复但原文不同（如 `规则A` vs `**规则A**`），可直接 forget 变体副本，不伤原文。
    - exact_dups：字面一字不差重复，直接 forget 会连同保留项一并删除，默认仅告警不自动删（加 --include-exact 才删）。
    """
    seen_norm: dict[str, str] = {}
    variant_dups: list[str] = []
    exact_dups: list[str] = []
    for fact in facts:
        key = normalize_fact_key(fact)
        if key in seen_norm:
            if seen_norm[key] == fact:
                if fact not in exact_dups:
                    exact_dups.append(fact)
            else:
                variant_dups.append(fact)
        else:
            seen_norm[key] = fact
    return variant_dups, exact_dups


def find_duplicates(facts: list[str]) -> list[str]:
    variant_dups, exact_dups = classify_duplicates(facts)
    return variant_dups + exact_dups


def run_audit(prefix: str | None) -> int:
    bots = discover_bots()
    if prefix:
        bots = [b for b in bots if prefix in b["name"]]
    if not bots:
        print(f"未找到匹配的本地 Orca Bot（prefix={prefix!r}）。")
        return 0

    print(f"# Orca Bot 记忆卫生只读体检（匹配 {len(bots)} 个 Bot）")
    total_dups = 0
    for b in sorted(bots, key=lambda x: x["name"]):
        bdir = Path(b["dir"]) if b["dir"] else None
        soul_sz = (bdir / "SOUL.md").stat().st_size if (bdir and (bdir / "SOUL.md").exists()) else 0
        mem_path = (bdir / "MEMORY.md") if bdir else None
        mem_sz = mem_path.stat().st_size if (mem_path and mem_path.exists()) else 0
        facts = parse_memory_facts(mem_path) if mem_path else []
        dups = find_duplicates(facts)
        total_dups += len(dups)
        warn = " ⚠️[需清理重复]" if dups else (" ⚠️[偏大>12KB]" if mem_sz > 12288 else "")
        print(
            f"- **{b['name']}**: SOUL={soul_sz}B | MEMORY={mem_sz}B ({len(facts)} 条, 重复 {len(dups)} 条){warn}"
        )
        for d in dups[:3]:
            print(f"    - 重复示例：{d[:80]}")
    print(f"\n汇总：检测重复条目共 **{total_dups}** 条。")
    return 0


def resolve_memory_path(bot_name: str, explicit_file: str | None) -> Path:
    if explicit_file:
        p = Path(explicit_file).resolve()
        if not p.exists():
            raise FileNotFoundError(f"指定的 MEMORY.md 不存在: {p}")
        return p
    for b in discover_bots():
        if b["name"] == bot_name and b["dir"]:
            cand = Path(b["dir"]) / "MEMORY.md"
            if cand.exists():
                return cand
    raise FileNotFoundError(
        f"无法自动定位 Bot `{bot_name}` 的 MEMORY.md，请通过 --memory-file 显式传入路径"
    )


def forget_facts(bot_name: str, targets: list[str], dry_run: bool) -> int:
    if not targets:
        print(f"[{bot_name}] 未命中需要清理的记忆条目。")
        return 0
    print(f"[{bot_name}] 命中 {len(targets)} 条待遗忘记忆" + (" [DRY-RUN]" if dry_run else "") + "：")
    for idx, fact in enumerate(targets, 1):
        print(f"  {idx}. {fact[:100]}")
    if dry_run:
        return 0

    orca_exe = find_orca_exe()
    if not orca_exe:
        print("ERROR: 未检测到 orca CLI，无法执行官方 memory forget。", file=sys.stderr)
        return 2

    ok = 0
    for fact in targets:
        proc = subprocess.run(
            [orca_exe, "bot", "memory", "forget", "--bot", bot_name, "--fact", fact, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if proc.returncode == 0:
            ok += 1
        else:
            err = (proc.stderr or proc.stdout or "").strip()[:160]
            print(f"  [FAIL] {fact[:60]} -> {err}", file=sys.stderr)
    print(f"[{bot_name}] 完成：成功遗忘 {ok}/{len(targets)} 条。")
    return 0 if ok == len(targets) else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Orca Bot 记忆卫生工具（封装官方 orca bot memory forget）")
    parser.add_argument("--audit-all", action="store_true", help="只读扫描所有匹配 Bot 的 SOUL/MEMORY 体积与重复项")
    parser.add_argument("--prefix", help="配合 --audit-all 使用，按 Bot 名称前缀过滤（如 【FS】）")
    parser.add_argument("--bot", help="目标 Bot 名称（需与 Orca 内一致）")
    parser.add_argument("--memory-file", help="显式指定 MEMORY.md 路径（自动定位失败时使用）")
    parser.add_argument("--match", help="按正则表达式匹配需要遗忘的记忆行")
    parser.add_argument("--dedupe", action="store_true", help="检测并遗忘 MEMORY.md 中的格式变体重复条目")
    parser.add_argument(
        "--include-exact",
        action="store_true",
        help="配合 --dedupe 使用：允许一并遗忘完全字面重复的条目（注意：forget 会删光所有相同行，需随后补回 1 条）",
    )
    parser.add_argument("--dry-run", action="store_true", help="只预览命中条目，不调用 orca forget")
    args = parser.parse_args(argv)

    if args.audit_all:
        return run_audit(args.prefix)

    if not args.bot:
        parser.error("请使用 --audit-all，或指定 --bot 并配合 --match / --dedupe")
    if not args.match and not args.dedupe:
        parser.error("指定 --bot 时必须同时提供 --match <正则> 或 --dedupe")

    mem_path = resolve_memory_path(args.bot, args.memory_file)
    facts = parse_memory_facts(mem_path)
    targets: list[str] = []
    if args.dedupe:
        variant_dups, exact_dups = classify_duplicates(facts)
        targets.extend(variant_dups)
        if exact_dups:
            if args.include_exact:
                targets.extend(exact_dups)
            else:
                print(
                    f"[{args.bot}] ⚠️ 检测到 {len(exact_dups)} 组完全字面重复 [EXACT-DUP]，"
                    "为防 `orca bot memory forget` 误删全部副本已默认跳过（如需全忘再补 1 条，请加 --include-exact）："
                )
                for ex in exact_dups:
                    print(f"    - [EXACT-DUP] {ex[:90]}")
    if args.match:
        rx = re.compile(args.match, re.IGNORECASE)
        for fact in facts:
            if rx.search(fact) and fact not in targets:
                targets.append(fact)

    return forget_facts(args.bot, targets, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
