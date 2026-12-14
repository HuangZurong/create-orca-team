#!/usr/bin/env python3
"""
Orca 多 Agent 团队全链路与 Manager 可控性只读体检脚本（项目隔离通用版）。
由 create-orca-team 自动生成，纯只读访问 %APPDATA%\\orca\\ 下的本地 SQLite（?mode=ro），零依赖、零副作用。

用法：
  python docs/orchestration/scripts/orca-trace-audit.py                     # 近 24h 链路体检 + 全量悬案
  python docs/orchestration/scripts/orca-trace-audit.py --hours 72          # 近 72h
  python docs/orchestration/scripts/orca-trace-audit.py --all               # 全量历史
  python docs/orchestration/scripts/orca-trace-audit.py --precheck          # 5 分钟零 Token 进度看门狗预检
  python docs/orchestration/scripts/orca-trace-audit.py --quickwins-precheck # 每日小需求盘点零 Token 预检
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

# === 项目隔离配置（由 render_team.py 渲染注入） ===
PROJECT_NAME = "__PROJECT_NAME__"
PROJECT_SLUG = "__PROJECT_SLUG__"
PROJECT_PREFIX = "__PROJECT_PREFIX__"
MANAGER_BOT_NAME = "__MANAGER_BOT_NAME__"
EXPECTED_WORKER_AGENT = "__WORKER_AGENT__"
EXPECTED_WORKER_MODEL = "__WORKER_MODEL__"
EXPECTED_WORKER_EFFORT = "__WORKER_EFFORT__"
QUIET_START_HM = (__QUIET_START_H__, __QUIET_START_M__)
QUIET_END_HM = (__QUIET_END_H__, __QUIET_END_M__)
QUICKWINS_REL_PATH = "__QUICKWINS_REL_PATH__"
PROJECT_REPO_KEYWORDS = __PROJECT_REPO_KEYWORDS__
PROJECT_EXACT_PATHS = __PROJECT_EXACT_PATHS__


def ro_connect(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists():
        return None
    return sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)


def parse_ts(val) -> dt.datetime | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        sec = val / 1000.0 if val > 1e11 else float(val)
        return dt.datetime.fromtimestamp(sec, tz=dt.timezone.utc)
    s = str(val).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed
    except Exception:
        return None


def age_str(ts: dt.datetime | None, now: dt.datetime) -> str:
    if ts is None:
        return "-"
    delta = max(0, int((now - ts).total_seconds()))
    if delta < 60:
        return f"{delta}s"
    if delta < 3600:
        return f"{delta // 60}m"
    if delta < 86400:
        return f"{delta // 3600}h{(delta % 3600) // 60}m"
    return f"{delta // 86400}d{(delta % 86400) // 3600}h"


def is_project_worktree(wt: str | None) -> bool:
    if not wt:
        return False
    raw = str(wt).strip()
    if "::" in raw:
        raw = raw.split("::", 1)[1]
    norm = raw.replace("\\", "/").rstrip("/").lower()
    if not norm:
        return False
    for ep in PROJECT_EXACT_PATHS:
        ep_norm = ep.replace("\\", "/").rstrip("/").lower()
        if ep_norm and (norm == ep_norm or norm.startswith(ep_norm + "/")):
            return True
    segs = [s for s in norm.split("/") if s]
    kw_set = {k.lower() for k in PROJECT_REPO_KEYWORDS if k}
    return any(seg in kw_set for seg in segs)


def load_bot_maps(appdata: Path) -> tuple[dict[str, str], dict[str, str], set[str]]:
    """Return (bot_id -> name, folder_workspace_id -> name, project_bot_ids)."""
    bot_names: dict[str, str] = {}
    ws_to_bot: dict[str, str] = {}
    proj_bot_ids: set[str] = set()
    con = ro_connect(appdata / "profiles" / "local-default" / "profile-state.db")
    if not con:
        return bot_names, ws_to_bot, proj_bot_ids
    try:
        for (payload,) in con.execute(
            "SELECT payload FROM profile_state_documents WHERE domain IN ('bots', 'botsNewerAgents')"
        ).fetchall():
            if not payload:
                continue
            for b in json.loads(payload):
                if not isinstance(b, dict):
                    continue
                bid = b.get("id")
                name = b.get("name") or str(bid)[:8]
                if bid:
                    bot_names[bid] = name
                    if PROJECT_PREFIX in name:
                        proj_bot_ids.add(bid)
                fws = b.get("folderWorkspaceId")
                if fws:
                    ws_to_bot[f"folder:{fws}"] = name
                    ws_to_bot[fws] = name
    finally:
        con.close()
    return bot_names, ws_to_bot, proj_bot_ids


def load_session_maps(appdata: Path, ws_to_bot: dict[str, str]) -> tuple[dict[str, dt.datetime], set[str]]:
    """Return (session_id -> latest activity UTC, project_session_ids)."""
    activity: dict[str, dt.datetime] = {}
    proj_sessions: set[str] = set()
    con_s = ro_connect(appdata / "agent-session-domain.db")
    if not con_s:
        return activity, proj_sessions
    try:
        try:
            for sid, max_ts in con_s.execute(
                "SELECT session_id, MAX(last_activity_at) FROM journal_provider_activity GROUP BY session_id"
            ).fetchall():
                ts = parse_ts(max_ts)
                if sid and ts:
                    activity[sid] = ts
        except Exception:
            pass
        try:
            for sid, rec_s in con_s.execute(
                "SELECT session_id, record_json FROM agent_session_records"
            ).fetchall():
                try:
                    rec = json.loads(rec_s)
                except Exception:
                    continue
                ws = (rec.get("location") or {}).get("workspaceId") or ""
                bname = ws_to_bot.get(ws, "")
                if (bname and PROJECT_PREFIX in bname) or is_project_worktree(ws):
                    proj_sessions.add(sid)
                upd = parse_ts(rec.get("updatedAt"))
                if sid and upd and (sid not in activity or upd > activity[sid]):
                    activity[sid] = upd
        except Exception:
            pass
    finally:
        con_s.close()
    return activity, proj_sessions


def extract_session_id(handle_or_pane: str | None) -> str | None:
    if not handle_or_pane:
        return None
    s = str(handle_or_pane)
    if "structured-agent-session-" in s:
        return s.split("structured-agent-session-", 1)[1].split(":", 1)[0]
    if s.startswith("orca_session_id:"):
        return s.split("orca_session_id:", 1)[1].strip()
    return None


def is_quiet_hours_local() -> bool:
    t = dt.datetime.now()
    hm = t.hour * 60 + t.minute
    start_m = QUIET_START_HM[0] * 60 + QUIET_START_HM[1]
    end_m = QUIET_END_HM[0] * 60 + QUIET_END_HM[1]
    if start_m > end_m:
        return hm >= start_m or hm < end_m
    return start_m <= hm < end_m


def run_quickwins_precheck() -> int:
    """Exit 0 ONLY when project Quick-Wins pool has >=1 real pending item."""
    repo_root = Path(__file__).resolve().parents[3]
    pool_path = repo_root / QUICKWINS_REL_PATH
    if not pool_path.exists():
        return 1
    in_pending = False
    pending_rows = []
    for raw in pool_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if line.startswith("## 一、"):
            in_pending = True
            continue
        if line.startswith("## 二、"):
            break
        if not in_pending or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or cells[0] in ("编号", "---", "-") or set(cells[0]) <= {"-", ":"} or cells[0].startswith("*(暂无"):
            continue
        pending_rows.append(cells[0])
    if not pending_rows:
        return 1
    print(f"[{PROJECT_NAME}] Quick-Wins 待安排 {len(pending_rows)} 条：{', '.join(pending_rows[:10])}")
    return 0


def run_precheck(appdata: Path, now: dt.datetime, cooldown_min: int = 30, dry_run: bool = False) -> int:
    """Project-isolated zero-token watchdog gate."""
    state_path = Path(tempfile.gettempdir()) / f"orca-watchdog-{PROJECT_SLUG}-state.json"
    alert_path = Path(tempfile.gettempdir()) / f"orca-watchdog-{PROJECT_SLUG}-latest.md"

    prev_state: dict[str, float] = {}
    if state_path.exists():
        try:
            prev_state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            prev_state = {}

    now_ts = now.timestamp()
    quiet_hours = is_quiet_hours_local()
    bot_names, ws_to_bot, proj_bot_ids = load_bot_maps(appdata)
    sess_activity, proj_sessions = load_session_maps(appdata, ws_to_bot)
    candidates: list[tuple[str, int, str]] = []

    # 1. Project-scoped Bot Items only
    con_items = ro_connect(appdata / "bot-items.sqlite")
    if con_items:
        try:
            for num, owner_id, st, title, upd in con_items.execute(
                "SELECT number, owner_bot_id, status, title, updated_at FROM items WHERE status IN ('working', 'needs_you')"
            ).fetchall():
                if owner_id not in proj_bot_ids:
                    continue
                ts = parse_ts(upd)
                if not ts:
                    continue
                age_min = (now - ts).total_seconds() / 60.0
                owner = bot_names.get(owner_id, str(owner_id)[:8])
                if st == "working" and age_min >= 20:
                    candidates.append((
                        f"item_work:{num}",
                        cooldown_min * 60,
                        f"- [进行中停滞 {age_str(ts, now)}] `Item #{num}` ({owner})：{str(title)[:55]}",
                    ))
                elif st == "needs_you" and not quiet_hours and age_min <= 720:
                    if owner != MANAGER_BOT_NAME and age_min >= 15:
                        candidates.append((
                            f"item_rogue_boss:{num}:{upd}",
                            cooldown_min * 60,
                            f"- [非Manager待拍板 {age_str(ts, now)}·须立即接管上浮] `Item #{num}` ({owner})：{str(title)[:50]}",
                        ))
                    elif owner == MANAGER_BOT_NAME and age_min >= 45:
                        candidates.append((
                            f"item_boss:{num}:{upd}",
                            24 * 3600,
                            f"- [待老板拍板 {age_str(ts, now)}] `Item #{num}` ({owner})：{str(title)[:55]}",
                        ))
        finally:
            con_items.close()

    # 2. Project-scoped orchestration checks
    con_o = ro_connect(appdata / "orchestration.db")
    if con_o:
        try:
            for did, st, stg, wt, c_at, u_at, pkey in con_o.execute(
                """
                SELECT d.dispatch_id, d.state, d.stage, d.worktree_id, d.created_at, d.updated_at, r.pane_key
                FROM worker_dispatches d
                LEFT JOIN worker_terminal_resources r
                  ON r.origin_dispatch_id = d.dispatch_id OR r.owner_dispatch_id = d.dispatch_id
                WHERE d.state IN ('ready', 'running', 'starting')
                """
            ).fetchall():
                if not is_project_worktree(wt):
                    continue
                sid = extract_session_id(pkey)
                real_ts = sess_activity.get(sid) if sid else None
                eff_ts = real_ts or parse_ts(u_at) or parse_ts(c_at)
                if eff_ts and (now - eff_ts).total_seconds() >= 15 * 60:
                    wt_name = (wt or "").split("/")[-1]
                    candidates.append((
                        f"disp_stall:{did}",
                        cooldown_min * 60,
                        f"- [Worker 真停滞 {age_str(eff_ts, now)} 无活动] `{did}` [{st}/{stg}] @ `{wt_name}`",
                    ))

            for did, st, stg, wt, u_at, err in con_o.execute(
                """
                SELECT dispatch_id, state, stage, worktree_id, updated_at, last_error
                FROM worker_dispatches
                WHERE state IN ('failed', 'stopped')
                ORDER BY updated_at DESC LIMIT 12
                """
            ).fetchall():
                if not is_project_worktree(wt):
                    continue
                ts = parse_ts(u_at)
                if ts and (now - ts).total_seconds() <= 60 * 60:
                    wt_name = (wt or "").split("/")[-1]
                    err_s = f" ({str(err)[:45]})" if err else ""
                    candidates.append((
                        f"disp_err:{did}:{st}",
                        cooldown_min * 60,
                        f"- [Worker 异常 {age_str(ts, now)}前] `{did}` [{st}/{stg}] @ `{wt_name}`{err_s}",
                    ))

            for mid, mtype, from_h, to_h, subj, c_at in con_o.execute(
                """
                SELECT o.message_id, m.type, m.from_handle, m.to_handle, m.subject, m.created_at
                FROM open_bot_requests o
                LEFT JOIN messages m ON o.message_id = m.id
                """
            ).fetchall():
                fsid = extract_session_id(from_h)
                tsid = extract_session_id(to_h)
                if fsid not in proj_sessions and tsid not in proj_sessions:
                    continue
                ts = parse_ts(c_at)
                if ts:
                    age_s = (now - ts).total_seconds()
                    if 20 * 60 <= age_s <= 12 * 3600:
                        target_act = sess_activity.get(tsid) if tsid else None
                        if target_act and (now - target_act).total_seconds() < 15 * 60:
                            continue
                        candidates.append((
                            f"open_req:{mid}",
                            max(cooldown_min * 2, 60) * 60,
                            f"- [请求超期无活动 {age_str(ts, now)}] `{mid}` [{mtype}]：{str(subj)[:55]}",
                        ))
        finally:
            con_o.close()

    fresh = [(k, line) for k, cd, line in candidates if now_ts - prev_state.get(k, 0.0) >= cd]
    if not fresh:
        return 1

    new_state = {k: v for k, v in prev_state.items() if now_ts - v < 86400}
    for k, _ in fresh:
        new_state[k] = now_ts

    local_now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    report = "\n".join([
        f"【{PROJECT_NAME} 5分钟进度看门狗 · {local_now}】发现 {len(fresh)} 项需核查/推进：",
        *[line for _, line in fresh[:8]],
    ])
    print(report)
    if not dry_run:
        try:
            state_path.write_text(json.dumps(new_state, ensure_ascii=False, indent=2), encoding="utf-8")
            alert_path.write_text(report + "\n", encoding="utf-8")
        except Exception:
            pass
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description=f"{PROJECT_NAME} Orca 链路与可控性只读体检")
    parser.add_argument("--hours", type=int, default=24, help="统计时间窗口（小时），默认 24")
    parser.add_argument("--all", action="store_true", help="统计全部历史")
    parser.add_argument("--long-chars", type=int, default=600, help="长消息告警阈值，默认 600")
    parser.add_argument("--precheck", action="store_true", help="5 分钟看门狗预检模式")
    parser.add_argument("--quickwins-precheck", action="store_true", help="每日小需求盘点预检模式")
    parser.add_argument("--dry-run", action="store_true", help="预检预览不写状态")
    parser.add_argument("--cooldown-min", type=int, default=30, help="告警冷却分钟数，默认 30")
    args = parser.parse_args()

    if args.quickwins_precheck:
        return run_quickwins_precheck()

    appdata_env = os.environ.get("APPDATA")
    if not appdata_env:
        print("ERROR: APPDATA 环境变量缺失", file=sys.stderr)
        return 1
    appdata = Path(appdata_env) / "orca"
    if not appdata.exists():
        print(f"ERROR: 未找到 Orca 数据目录: {appdata}", file=sys.stderr)
        return 1

    now = dt.datetime.now(tz=dt.timezone.utc)
    if args.precheck:
        return run_precheck(appdata, now, cooldown_min=args.cooldown_min, dry_run=args.dry_run)

    cutoff = None if args.all else (now - dt.timedelta(hours=args.hours))
    scope_label = "全量历史" if args.all else f"近 {args.hours} 小时"
    bot_names, ws_to_bot, proj_bot_ids = load_bot_maps(appdata)
    _, proj_sessions = load_session_maps(appdata, ws_to_bot)

    print(f"# {PROJECT_NAME}（{PROJECT_PREFIX}）Orca 团队链路与可控性体检（{scope_label}）")
    print(f"- 生成时间：{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    print("\n## 一、Manager 可控性审计（本项目悬案清空表）")
    con_items = ro_connect(appdata / "bot-items.sqlite")
    if con_items:
        try:
            all_rows = con_items.execute(
                "SELECT number, owner_bot_id, status, title, updated_at FROM items"
            ).fetchall()
            proj_rows = [r for r in all_rows if r[1] in proj_bot_ids]
            st_cnt = collections.Counter(r[2] for r in proj_rows)
            open_rows = [r for r in proj_rows if r[2] not in ("done", "canceled", "cancelled")]
            if not proj_bot_ids:
                print(f"- （提示：本机 Orca 尚未发现带前缀 `{PROJECT_PREFIX}` 的 Bot，本项目 Items 为 0）")
            print(f"- **本项目 Bot Items**：{dict(st_cnt)}（未闭环 **{len(open_rows)}** 件）")
            for num, oid, st, title, upd in sorted(open_rows, key=lambda x: str(x[4] or ""), reverse=True):
                owner = bot_names.get(oid, str(oid)[:8])
                flag = " [⚠️非Manager待拍板]" if (st == "needs_you" and owner != MANAGER_BOT_NAME) else ""
                print(f"  - `Item #{num}` [{st}]{flag} ({owner}, 停滞 {age_str(parse_ts(upd), now)})：{title}")
        finally:
            con_items.close()

    con_o = ro_connect(appdata / "orchestration.db")
    if con_o:
        try:
            print(f"\n## 二、动态 Worker 折损率与模型锁审计（{scope_label}）")
            drows = [
                r for r in con_o.execute(
                    "SELECT dispatch_id, state, stage, worktree_id, start_options, last_error, created_at FROM worker_dispatches ORDER BY created_at DESC"
                ).fetchall()
                if is_project_worktree(r[3]) and (cutoff is None or (parse_ts(r[6]) and parse_ts(r[6]) >= cutoff))
            ]
            st_cnt = collections.Counter((r[1], r[2]) for r in drows)
            non_comp = 0
            for r in drows:
                eff = ((json.loads(r[4]) if r[4] else {}).get("launch") or {}).get("effective") or {}
                if (eff.get("agent"), eff.get("model"), eff.get("effort")) != (
                    EXPECTED_WORKER_AGENT, EXPECTED_WORKER_MODEL, EXPECTED_WORKER_EFFORT
                ):
                    non_comp += 1
            running_d = sum(v for (st, _), v in st_cnt.items() if st in ("ready", "running", "starting"))
            ok_d = sum(v for (st, _), v in st_cnt.items() if st == "succeeded")
            settled = len(drows) - running_d
            loss = (100.0 * (settled - ok_d) / settled) if settled else 0.0
            print(f"- **派单**：{len(drows)}（在跑 {running_d}）| **已终结**：{settled} | **成功**：{ok_d} | **折损率**：**{loss:.1f}%**")
            print(f"- **未显式锁 `{EXPECTED_WORKER_AGENT}/{EXPECTED_WORKER_MODEL}/{EXPECTED_WORKER_EFFORT}`**：**{non_comp}** / {len(drows)}")

            print(f"\n## 三、通信效率与长消息审计（{scope_label}）")
            mrows = [
                m for m in con_o.execute(
                    "SELECT type, from_handle, to_handle, subject, LENGTH(body), created_at, read FROM messages ORDER BY created_at DESC"
                ).fetchall()
                if (cutoff is None or (parse_ts(m[5]) and parse_ts(m[5]) >= cutoff))
                and (
                    extract_session_id(m[1]) in proj_sessions
                    or extract_session_id(m[2]) in proj_sessions
                )
            ]
            long_m = sorted([m for m in mrows if (m[4] or 0) > args.long_chars], key=lambda x: x[4] or 0, reverse=True)
            unread_m = [m for m in mrows if m[6] == 0]
            esc_m = [m for m in mrows if m[0] == "escalation"]
            print(f"- **窗口消息**：{len(mrows)} | **超 {args.long_chars} 字**：**{len(long_m)}** | **未读**：**{len(unread_m)}** | **升级告警**：**{len(esc_m)}**")
            for m in long_m[:5]:
                print(f"  - **{m[4]} 字** [{m[0]}] {str(m[3])[:55]}")
        finally:
            con_o.close()

    print(f"\n## 四、单 Bot 多会话分裂告警（{scope_label}）")
    con_s = ro_connect(appdata / "agent-session-domain.db")
    if con_s:
        try:
            bot_sess: dict[str, list[str]] = collections.defaultdict(list)
            for sid, rec_s in con_s.execute("SELECT session_id, record_json FROM agent_session_records").fetchall():
                if sid.startswith("bot-group"):
                    continue
                try:
                    rec = json.loads(rec_s)
                except Exception:
                    continue
                bname = ws_to_bot.get((rec.get("location") or {}).get("workspaceId") or "", "")
                if not bname or PROJECT_PREFIX not in bname:
                    continue
                upd = parse_ts(rec.get("updatedAt"))
                if cutoff is None or (upd and upd >= cutoff):
                    bot_sess[bname].append(f"{sid[:8]}({rec.get('provider')})")
            splits = {k: v for k, v in bot_sess.items() if len(v) > 2}
            if splits:
                for bn, sl in sorted(splits.items()):
                    print(f"  - ⚠️ **{bn}** 分裂为 **{len(sl)}** 窗口：{', '.join(sl)}")
            else:
                print(f"  - 良好：所有 `{PROJECT_PREFIX}*` Bot 均无多窗口分裂（≤2 会话）。")
        finally:
            con_s.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
