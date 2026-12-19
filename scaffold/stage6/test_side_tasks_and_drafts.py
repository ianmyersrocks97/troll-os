"""Tests for Focus 12 Lane 5: W10 Side-Task Isolation, Rank 24 Offline Mail Grouper, Rank 16 Calm Milestones."""
from __future__ import annotations

import ast
import copy
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scaffold.stage6 import UnsafePathError, side_tasks_and_drafts as std_mod
from scaffold.stage6.side_tasks_and_drafts import (
    ACCOUNTS_ENABLED,
    DATA_CLASS_MAX,
    DEFAULT_DB_NAME,
    DRAFT_NOTE,
    HANDSFREE_LEVEL,
    MAIL_OFFLINE_DEFAULT,
    MAX_MAIL_MESSAGES,
    MAX_MAIL_MESSAGE_BYTES,
    MILESTONE_DOMAINS,
    SideTaskAndDraftStore,
    group_offline_messages,
    safe_calc_expr,
    validate_calm_text,
)
from scaffold.v4_forge import a2ui_covers


def _make_junction_or_symlink(link_path: Path, target_dir: Path) -> bool:
    try:
        os.symlink(str(target_dir), str(link_path), target_is_directory=True)
        return True
    except OSError:
        if sys.platform == "win32":
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
                capture_output=True,
                check=False,
            )
            return res.returncode == 0
        return False


# ============================================================================================
# Metadata, Static Safety & Offline Invariants
# ============================================================================================


class TestStaticAndMetadataInvariants:
    def test_module_metadata_and_zero_forbidden_imports_or_eval(self) -> None:
        assert HANDSFREE_LEVEL == "H3"
        assert DATA_CLASS_MAX == "P0"
        assert MAIL_OFFLINE_DEFAULT is True
        assert ACCOUNTS_ENABLED is False

        src_path = Path(std_mod.__file__)
        tree = ast.parse(src_path.read_text(encoding="utf-8"))

        forbidden_modules = {
            "socket", "smtplib", "imaplib", "poplib", "ftplib",
            "http", "urllib", "requests", "httpx", "aiohttp",
        }
        forbidden_calls = {"eval", "exec", "compile"}

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_modules, f"forbidden import: {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_modules, f"forbidden import-from: {node.module}"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in forbidden_calls, f"forbidden call: {node.func.id}"


# ============================================================================================
# Part 1: W10 Isolated Side-Task Runner
# ============================================================================================


class TestW10SideTaskIsolation:
    def test_all_five_read_only_queries_and_foreground_untouched(self, tmp_path: Path) -> None:
        store = SideTaskAndDraftStore(tmp_path)
        assert store.path == tmp_path / DEFAULT_DB_NAME

        with sqlite3.connect(str(store.path)) as conn:
            assert str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"

        fg = {
            "active_task_id": "task-primary-9",
            "active_selection": {"file": "notes.md", "range": [10, 42]},
            "leases": [{"job_id": "job-1", "worker_id": "w1", "attempt": 1}],
        }
        fg_orig = copy.deepcopy(fg)

        # 1. word_count
        r_wc = store.run_side_task(
            "word_count",
            "Hello calm world\n\nSecond line here.",
            foreground_state=fg,
            now_ts=1000.0,
        )
        assert r_wc["ok"] is True
        assert r_wc["foreground_untouched"] is True
        assert r_wc["foreground_digest_before"] == r_wc["foreground_digest_after"]
        assert r_wc["persisted"] is True
        assert r_wc["result"] == {"words": 6, "lines": 3, "non_empty_lines": 2, "chars": 35}

        # 2. extract_dates
        r_dt = store.run_side_task(
            "extract_dates",
            "Kickoff 2026-04-15, review 05/01/2026, showcase May 20, 2026, repeat 2026-04-15.",
            foreground_state=fg,
            now_ts=1001.0,
        )
        assert r_dt["result"]["dates"] == ["2026-04-15", "05/01/2026", "May 20, 2026"]
        assert r_dt["result"]["count"] == 3
        assert r_dt["foreground_untouched"] is True

        # 3. summarize_lines
        r_sum = store.run_side_task(
            "summarize_lines",
            {"text": "\nLine A\n\nLine B\nLine C\nLine D\n", "max_lines": 2},
            foreground_state=fg,
            now_ts=1002.0,
        )
        assert r_sum["result"] == {
            "summary_lines": ["Line A", "Line B"],
            "total_lines": 6,
            "non_empty_lines": 4,
            "truncated": True,
        }

        # 4. check_checklist (markdown + structured items)
        r_chk_md = store.run_side_task(
            "check_checklist",
            "- [x] Pack lunch\n- [ ] Stretch\n* [X] Water plants\n",
            foreground_state=fg,
            now_ts=1003.0,
        )
        assert r_chk_md["result"] == {
            "total": 3,
            "completed": 2,
            "pending": 1,
            "completed_items": ["Pack lunch", "Water plants"],
            "pending_items": ["Stretch"],
            "all_done": False,
        }

        r_chk_items = store.run_side_task(
            "check_checklist",
            {"items": [{"text": "Step 1", "done": True}, {"text": "Step 2", "done": True}]},
            foreground_state=fg,
            now_ts=1004.0,
        )
        assert r_chk_items["result"]["all_done"] is True
        assert r_chk_items["result"]["completed"] == 2

        # 5. calc_expr (safe AST math)
        r_calc = store.run_side_task(
            "calc_expr",
            "round((2 + 3 * 4) / 2 + sqrt(16), 2)",
            foreground_state=fg,
            now_ts=1005.0,
        )
        assert r_calc["result"]["value"] == 11.0
        assert r_calc["foreground_untouched"] is True

        # Foreground state must be byte-for-byte unchanged
        assert fg == fg_orig

        # Persistence verified across reopen
        reopened = SideTaskAndDraftStore(tmp_path)
        st = reopened.status()
        assert st["ok"] is True
        assert len(st["side_tasks"]) == 6
        assert all(row["foreground_untouched"] is True for row in st["side_tasks"])

    def test_safe_calc_expr_blocks_injection_and_dos(self) -> None:
        assert safe_calc_expr("-3 + 5 * (2 ** 3)") == 37
        assert safe_calc_expr("min(10, max(3, abs(-7)))") == 7
        assert safe_calc_expr("round(pi, 4)") == 3.1416
        assert safe_calc_expr("round(12345.6789, 2)") == 12345.68
        assert safe_calc_expr("round(12345, -2)") == 12300
        assert safe_calc_expr("round(3.7)") == 4

        dangerous_inputs = [
            "__import__('os').system('echo pwn')",
            "().__class__.__bases__[0].__subclasses__()",
            "eval('1+1')",
            "exec('x=1')",
            "open('secret.txt')",
            "(lambda x: x)(1)",
            "[x for x in range(10)]",
            "True + 1",
            "'abc' + 'def'",
            "1 / 0",
            "10 // 0",
            "10 % 0",
            "0 ** -1",
            "2 ** 100000",
            "1000000 ** 1000",
            "round(1.23, ndigits=1)",
            # Blocking #1: round() CPU DoS / unbounded ndigits / huge value / bad types
            "round(1, -(10**8))",
            "round(1, 10**8)",
            "round(1, 16)",
            "round(1, -16)",
            "round(1.5, 2.0)",
            "round(1.5, True)",
            "round(1, 2, 3)",
            "round(10**16, 2)",
            "round(-(10**16))",
            "1 + " * 200 + "1",
        ]
        t0 = time.monotonic()
        for bad in dangerous_inputs:
            with pytest.raises(ValueError):
                safe_calc_expr(bad)
        assert (time.monotonic() - t0) < 2.0

    def test_stop_latched_and_guest_mode_zero_sqlite_writes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        store = SideTaskAndDraftStore(tmp_path / DEFAULT_DB_NAME)
        fg = {"active_task": "writing"}

        # stop_latched=True raises PermissionError
        with pytest.raises(PermissionError, match="stop_latched"):
            store.run_side_task("word_count", "hello", foreground_state=fg, stop_latched=True)

        assert len(store.status()["side_tasks"]) == 0

        # guest_mode=True runs strictly in memory WITHOUT calling _conn() or touching SQLite!
        def _forbid_conn() -> sqlite3.Connection:
            raise AssertionError("guest_mode side task must NOT open SQLite")

        monkeypatch.setattr(store, "_conn", _forbid_conn)
        guest_res = store.run_side_task(
            "calc_expr",
            "6 * 7",
            foreground_state=fg,
            guest_mode=True,
            now_ts=2000.0,
        )
        assert guest_res["ok"] is True
        assert guest_res["result"]["value"] == 42
        assert guest_res["foreground_untouched"] is True
        assert guest_res["guest_mode"] is True
        assert guest_res["persisted"] is False

        # Re-open fresh handle to confirm zero rows were written
        fresh = SideTaskAndDraftStore(tmp_path / DEFAULT_DB_NAME)
        assert fresh.status()["side_tasks"] == []

    def test_path_safety_rejects_links_traversal_unc_and_ads(self, tmp_path: Path) -> None:
        for bad in (
            str(tmp_path / ".." / "escape.sqlite"),
            r"\\server\share\stage6_sidetasks.sqlite",
            str(tmp_path / "db.sqlite:ads"),
        ):
            with pytest.raises(UnsafePathError):
                SideTaskAndDraftStore(bad)

        real_dir = tmp_path / "real_dir"
        real_dir.mkdir()
        link_dir = tmp_path / "link_dir"
        if not _make_junction_or_symlink(link_dir, real_dir):
            pytest.skip("OS does not permit symlink or directory junction creation")
        with pytest.raises(UnsafePathError):
            SideTaskAndDraftStore(link_dir / DEFAULT_DB_NAME)


# ============================================================================================
# Part 2: Rank 24 Offline Local Mail / Message Thread Grouper & Follow-Up Drafts
# ============================================================================================


class TestRank24OfflineMailThreadGrouper:
    def test_offline_eml_and_dict_grouping_action_items_and_r2_drafts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _deny_net(*args, **kwargs):
            raise AssertionError("network socket access forbidden in offline mail grouper")

        monkeypatch.setattr(socket, "create_connection", _deny_net)
        monkeypatch.setattr(socket.socket, "connect", _deny_net)

        eml_1 = (
            "Message-ID: <m1@local.example>\r\n"
            "From: Alice <alice@example.org>\r\n"
            "Subject: Garden Shed Plans\r\n"
            "Date: Mon, 13 Apr 2026 09:00:00 +0000\r\n"
            "\r\n"
            "Hi team,\r\n"
            "TODO: measure the cedar planks.\r\n"
            "Can you confirm the roof pitch?\r\n"
        )
        eml_2 = (
            "Message-ID: <m2@local.example>\r\n"
            "In-Reply-To: <m1@local.example>\r\n"
            "References: <m1@local.example>\r\n"
            "From: Bob <bob@example.org>\r\n"
            "Subject: Re: Fwd: Garden Shed Plans\r\n"
            "Date: Mon, 13 Apr 2026 11:30:00 +0000\r\n"
            "MIME-Version: 1.0\r\n"
            "Content-Type: multipart/alternative; boundary=\"bnd1\"\r\n"
            "\r\n"
            "--bnd1\r\n"
            "Content-Type: text/plain; charset=\"utf-8\"\r\n"
            "\r\n"
            "> Can you confirm the roof pitch?\r\n"
            "ACTION: order stainless screws.\r\n"
            "Please send the lumber quote by 2026-04-20.\r\n"
            "--bnd1\r\n"
            "Content-Type: text/html; charset=\"utf-8\"\r\n"
            "\r\n"
            "<p>HTML copy</p>\r\n"
            "--bnd1--\r\n"
        )
        # Third message changes subject slightly but links via In-Reply-To -> same thread!
        msg_3 = {
            "message_id": "<m3@local.example>",
            "in_reply_to": "<m2@local.example>",
            "subject": "Shed Hardware Update",
            "sender": "Alice <alice@example.org>",
            "date": "2026-04-13T14:00:00",
            "body": "Sounds good! Should we pick up paint too?",
        }
        # Separate thread grouped by normalized subject (Re: stripped)
        msg_4 = {
            "message_id": "<b1@local.example>",
            "in_reply_to": None,
            "subject": "Piano Recital Schedule",
            "sender": "Carol <carol@example.org>",
            "date": "2026-04-14T08:00:00",
            "body": "Recital starts at 5pm on Saturday.",
        }
        msg_5 = {
            "message_id": "<b2@local.example>",
            "in_reply_to": None,
            "subject": "Re: Piano Recital Schedule",
            "sender": "Dan <dan@example.org>",
            "date": "2026-04-14T09:00:00",
            "body": "Thanks! Please send the parking map.",
        }

        res = group_offline_messages([eml_1, eml_2, msg_3, msg_4, msg_5])
        assert res["ok"] is True
        assert res["mail_offline_default"] is True
        assert res["accounts_enabled"] is False
        assert res["send_blocked"] is True
        assert res["note"] == DRAFT_NOTE
        assert res["message_count"] == 5
        assert res["thread_count"] == 2

        shed_thread = res["threads"][0]
        assert shed_thread["subject"] == "Garden Shed Plans"
        assert shed_thread["message_count"] == 3
        action_texts = [a["text"] for a in shed_thread["action_items"]]
        assert "TODO: measure the cedar planks." in action_texts
        assert "Can you confirm the roof pitch?" in action_texts
        assert "ACTION: order stainless screws." in action_texts
        assert "Please send the lumber quote by 2026-04-20." in action_texts
        assert "Sounds good! Should we pick up paint too?" in action_texts
        # Quoted reply line was not duplicated
        assert len(action_texts) == 5

        draft0 = shed_thread["draft_reply"]
        assert draft0["send_blocked"] is True
        assert draft0["accounts_enabled"] is False
        assert draft0["mail_offline_default"] is True
        assert draft0["note"] == DRAFT_NOTE
        assert draft0["subject"] == "Re: Garden Shed Plans"
        assert "TODO: measure the cedar planks." in draft0["body"]

        recital_thread = res["threads"][1]
        assert recital_thread["subject"] == "Piano Recital Schedule"
        assert recital_thread["message_count"] == 2
        assert recital_thread["draft_reply"]["send_blocked"] is True
        assert "Please send the parking map." in recital_thread["draft_reply"]["body"]

    def test_offline_mail_bounds_and_malformed_input_rejection(self) -> None:
        # Empty list works cleanly
        empty = group_offline_messages([])
        assert empty["ok"] is True
        assert empty["thread_count"] == 0
        assert empty["mail_offline_default"] is True
        assert empty["accounts_enabled"] is False

        # Non-list input rejected
        for bad_batch in ("raw string", {"subject": "x"}, None, 42):
            with pytest.raises(ValueError):
                group_offline_messages(bad_batch)  # type: ignore[arg-type]

        # Malformed entries rejected
        for bad_item in (
            123,
            "",
            "   \r\n  ",
            {},
            {"subject": 999, "body": "hi"},
            {"subject": "hi", "body": ["not", "str"]},
            {"subject": "hi", "body": "ok", "references": [123]},
        ):
            with pytest.raises(ValueError):
                group_offline_messages([bad_item])  # type: ignore[list-item]

        # Exceeding MAX_MAIL_MESSAGES (200) rejected
        too_many = [{"subject": f"Note {i}", "body": "hello"} for i in range(MAX_MAIL_MESSAGES + 1)]
        with pytest.raises(ValueError, match="MAX_MAIL_MESSAGES"):
            group_offline_messages(too_many)

        # Exceeding MAX_MAIL_MESSAGE_BYTES (64 KiB) rejected for both .eml and dict
        big_body = "A" * (MAX_MAIL_MESSAGE_BYTES + 100)
        with pytest.raises(ValueError, match="exceeds maximum size"):
            group_offline_messages([f"Subject: Big\r\n\r\n{big_body}"])
        with pytest.raises(ValueError, match="exceeds maximum size"):
            group_offline_messages([{"subject": "Big", "body": big_body}])

    def test_offline_mail_malformed_headers_and_order_independent_thread_ids(self) -> None:
        # Blocking #2 & B2-r: Malformed RFC-5322 headers (including malformed group From:)
        # MUST raise clean ValueError (never IndexError/AttributeError/500)
        for malformed_eml in (
            'From: "\r\n\r\nhello',
            "Message-ID: <<<>>>\r\n\r\nhello",
            'From: "unterminated\r\nMessage-ID: <<<>>>\r\n\r\nbody',
            "From: a:;b",
            "From: g: a@b;x",
            "From: a:;b\r\n\r\nhello",
            "From: g: a@b;x\r\n\r\nhello",
        ):
            with pytest.raises(ValueError):
                group_offline_messages([malformed_eml])

        # Blocking #2: Naive year-9999 and pre-1970 Date headers MUST NOT crash with OSError/OverflowError
        y9999_eml = "Subject: Far Future\r\nDate: Fri, 31 Dec 9999 23:59:59\r\n\r\nStill calm."
        res_9999 = group_offline_messages([y9999_eml])
        assert res_9999["ok"] is True
        assert res_9999["thread_count"] == 1

        res_edge_dates = group_offline_messages([
            {"subject": "Old Date", "date": "Thu, 01 Jan 1960 00:00:00", "body": "Archive note."},
            {"subject": "ISO Future", "date": "9999-12-31T23:59:59", "body": "Future note."},
        ])
        assert res_edge_dates["ok"] is True
        assert res_edge_dates["thread_count"] == 2

        # Nit #1: Undated thread IDs MUST be deterministic and independent of input message order
        m_a = {"message_id": "<u1@local>", "subject": "Study Group", "sender": "Alice", "body": "Note A"}
        m_b = {"message_id": "<u2@local>", "subject": "Re: Study Group", "sender": "Bob", "body": "Note B"}
        r_ab = group_offline_messages([m_a, m_b])
        r_ba = group_offline_messages([m_b, m_a])
        assert r_ab["thread_count"] == 1
        assert r_ba["thread_count"] == 1
        assert r_ab["threads"][0]["thread_id"] == r_ba["threads"][0]["thread_id"]

        # Also order-independent when undated messages lack explicit message_id
        n_a = {"subject": "Weekend Walk", "sender": "Alice", "body": "Meet at 9"}
        n_b = {"subject": "Re: Weekend Walk", "sender": "Bob", "body": "Sounds good"}
        rn_ab = group_offline_messages([n_a, n_b])
        rn_ba = group_offline_messages([n_b, n_a])
        assert rn_ab["threads"][0]["thread_id"] == rn_ba["threads"][0]["thread_id"]


# ============================================================================================
# Part 3: Rank 16 Calm Shared Personal Milestones & Skill Trees (M42 + X51 + B21)
# ============================================================================================


class TestRank16CalmMilestones:
    def test_calm_milestones_skill_tree_across_domains_and_status(self, tmp_path: Path) -> None:
        store = SideTaskAndDraftStore(tmp_path)

        # Add root + child milestones across all allowed domains (including benign words like "Explore")
        roots = {}
        for idx, domain in enumerate(MILESTONE_DOMAINS):
            m = store.add_milestone(
                domain,
                f"Explore {domain} fundamentals",
                note="Export local study notes at a calm pace.",
                state="in_progress",
                shared_with="Household",
                actor="user",
                now_ts=1000.0 + idx,
            )
            assert m["ok"] is True
            assert m["domain"] == domain
            roots[domain] = m["milestone_id"]

        child = store.add_milestone(
            "music",
            "Play Chopin Prelude No. 4 slowly",
            note="Focus on relaxed phrasing.",
            parent_id=roots["music"],
            state="planned",
            actor="user",
            now_ts=1020.0,
        )
        assert child["parent_id"] == roots["music"]

        # Update child to completed
        done = store.update_milestone(
            child["milestone_id"],
            state="completed",
            note="Played cleanly from memory.",
            actor="user",
            now_ts=1030.0,
        )
        assert done["state"] == "completed"
        assert done["completed_at"] == 1030.0

        # Skill tree builds calm parent -> children hierarchy
        tree = store.get_skill_tree("music")
        assert tree["ok"] is True
        music_tree = tree["domains"]["music"]
        assert music_tree["total_count"] == 2
        assert music_tree["completed_count"] == 1
        assert len(music_tree["roots"]) == 1
        assert music_tree["roots"][0]["milestone_id"] == roots["music"]
        assert len(music_tree["roots"][0]["children"]) == 1
        assert music_tree["roots"][0]["children"][0]["milestone_id"] == child["milestone_id"]

        # status() shape and calm scan compliance
        st = store.status()
        assert set(st.keys()) == {
            "ok",
            "side_tasks",
            "milestones",
            "mail_offline_default",
            "accounts_enabled",
        }
        assert st["ok"] is True
        assert st["mail_offline_default"] is True
        assert st["accounts_enabled"] is False
        assert len(st["milestones"]) == 7
        # Entire status payload passes a2ui_covers.scan (zero streaks/badges/timers/FOMO)
        a2ui_covers.scan(st)

    def test_m3_actor_guest_mode_and_stop_latch_refused_with_zero_writes(
        self, tmp_path: Path
    ) -> None:
        store = SideTaskAndDraftStore(tmp_path)

        # M3: actor != "user" refused
        with pytest.raises(PermissionError):
            store.add_milestone("code", "Write AST parser", actor="agent")

        # guest_mode=True refused with zero writes
        with pytest.raises(PermissionError, match="guest_mode"):
            store.add_milestone("code", "Write AST parser", actor="user", guest_mode=True)

        # stop_latched=True refused with zero writes
        with pytest.raises(PermissionError, match="stop_latched"):
            store.add_milestone("code", "Write AST parser", actor="user", stop_latched=True)

        assert store.status()["milestones"] == []

        # Create one real milestone and confirm update also enforces M3 / guest / stop_latched
        created = store.add_milestone("craft", "Build cedar shelf", actor="user", now_ts=500.0)
        mid = created["milestone_id"]

        with pytest.raises(PermissionError):
            store.update_milestone(mid, state="completed", actor="assistant")
        with pytest.raises(PermissionError):
            store.update_milestone(mid, state="completed", actor="user", guest_mode=True)
        with pytest.raises(PermissionError):
            store.update_milestone(mid, state="completed", actor="user", stop_latched=True)

        assert store.list_milestones("craft")[0]["state"] == "planned"

    def test_x51_anti_fomo_homoglyph_and_a2ui_scan_rejections(self, tmp_path: Path) -> None:
        store = SideTaskAndDraftStore(tmp_path)

        # Direct anti-FOMO / anti-gamification terms, zero-width, NFKC fullwidth,
        # Cyrillic/Greek homoglyphs, separator obfuscation, and executable markup/links
        forbidden_samples = [
            "Keep your 7-day streak alive",
            "Unlock the gold badge",
            "Earn 100 XP today",
            "Gain 50xp bonus",
            "Climb the family leaderboard",
            "Hurry before midnight",
            "Limited time practice goal",
            "Don't miss this session",
            "Don\u2019t miss out",
            "FOMO challenge",
            "3-day countdown to finish",
            "s\u200btreak keeper",
            "x\u200bp points",
            "f\u200bomo alert",
            "\uff53\uff54\uff52\uff45\uff41\uff4b",  # fullwidth "streak"
            "\U0001d431\U0001d429 reward",          # mathematical bold "xp"
            "\u0455tr\u0435\u0430k",                # Cyrillic homoglyph "streak"
            "\u0445\u0440 gain",                    # Cyrillic homoglyph "xp"
            "l\u0435\u0430d\u0435rb\u043e\u0430rd", # Cyrillic homoglyph "leaderboard"
            "s-t-r-e-a-k goal",
            "b.a.d.g.e collector",
            "<script>alert(1)</script>",
            "Visit https://example.com/promo",
        ]

        for bad in forbidden_samples:
            with pytest.raises(ValueError):
                validate_calm_text(bad, field_name="title")
            with pytest.raises(ValueError):
                store.add_milestone("learning", bad, actor="user")
            with pytest.raises(ValueError):
                store.add_milestone("learning", "Calm title", note=bad, actor="user")

        # Invalid domain and cross-domain parent also rejected
        with pytest.raises(ValueError):
            store.add_milestone("gaming_streak", "Play piano", actor="user")

        m_code = store.add_milestone("code", "Learn Rust ownership", actor="user")
        with pytest.raises(ValueError, match="belongs to domain"):
            store.add_milestone("music", "Practice scales", parent_id=m_code["milestone_id"], actor="user")

        # Only the one valid milestone was persisted
        assert len(store.status()["milestones"]) == 1

    def test_x51_calm_copy_deleet_spaced_letters_shaming_scarcity_and_legit_notes(
        self, tmp_path: Path
    ) -> None:
        store = SideTaskAndDraftStore(tmp_path)

        # Important #6: engagement/shaming/gamification/scarcity, de-leet, spaced letters, Cf format chars
        bypass_probes = [
            "streaking daily",
            "level up your skills",
            "earn points every day",
            "50 points earned today",
            "win a gold trophy",
            "new achievement unlocked",
            "shame on skipping today",
            "don't be lazy",
            "you failed your daily target",
            "you are falling behind",
            "only 3 left in stock",
            "hurry up and finish",
            "don't miss out",
            "offer will expire soon",
            "expiring soon today",
            "act now before midnight",
            "feel the guilt",
            "incur a penalty",
            "punish yourself for skipping",
            "you missed your check-in",
            # De-leet probes
            "5tr34k keeper",
            "$tr3@k1ng goal",
            "unlock b@dg3",
            "l3v3l up fast",
            "3arn p01n75 now",
            "p01n75 3arn3d",
            "7r0phy hunter",
            "4ch13v3m3n7 unlocked",
            "5h4m3 alert",
            "l4zy habits",
            "y0u f41l3d today",
            "f4ll1ng b3h1nd",
            "gu1l7 trip",
            "p3n4l7y box",
            "pun15h skipping",
            "m1553d y0ur goal",
            "3xp1r3 500n",
            "3xp1r1ng 500n",
            "4c7 n0w",
            # Spaced single-letter probes
            "keep your s t r e a k alive",
            "earn a b a d g e",
            "collect x p today",
            "avoid f o m o",
            "climb the l e a d e r b o a r d",
            "no s h a m e here",
            "stop being l a z y",
            "zero g u i l t",
            "gold t r o p h y",
            "5 t r 3 4 k mode",
            "a c t  n o w",
            # Unicode Cf format characters (e.g. WORD JOINER \u2060, ARABIC LETTER MARK \u061c)
            "str\u2060eak goal",
            "sh\u061came check",
        ]
        for bad in bypass_probes:
            with pytest.raises(ValueError):
                validate_calm_text(bad, field_name="note")

        # Legitimate calm milestone titles & notes MUST pass cleanly
        legit_samples = [
            ("Completed local verification pass", "Shipped Focus 12 build cleanly"),
            ("Explore code fundamentals", "Export local study notes at a calm pace."),
            ("Practiced acoustic guitar", "Read chapter 4 and took quiet notes."),
        ]
        for title, note in legit_samples:
            assert validate_calm_text(title, field_name="title") == title
            assert validate_calm_text(note, field_name="note") == note
            created = store.add_milestone("code", title, note=note, actor="user")
            assert created["ok"] is True
