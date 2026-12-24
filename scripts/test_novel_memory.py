#!/usr/bin/env python3
"""Integration tests for novel_memory.py using only the standard library."""

from __future__ import annotations
import io
import contextlib
from unittest import mock

import json
import tempfile
import unittest
from pathlib import Path

import novel_memory


class NovelMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name) / "novel"
        novel_memory.init_project(self.root)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_sample_chapter(self) -> None:
        chapter = "雨落渡口。\n周庚说：“这半块铜符你收好，别让他知道。”\n"
        novel_memory.chapter_path(self.root, 1).write_text(chapter, encoding="utf-8")

    def sample_event(self, quote: str) -> dict:
        return {
            "id": "EV-000001-01",
            "status": "canon_text",
            "fact": "周庚把铜符交给林遥",
            "time_start": None,
            "time_end": None,
            "location_id": "LOC-渡口",
            "participants": ["CH-0001"],
            "causes": [],
            "consequences": [],
            "source": {
                "chapter": 1,
                "path": "manuscript/chapters/000001.md",
                "paragraphs": [2],
                "quote": quote,
            },
            "tags": ["铜符"],
        }

    def make_valid_project(self, count: int = 2) -> list[dict]:
        """Build internally consistent chapters 1..count, cards, events, character."""
        all_events = []
        for ch in range(1, count + 1):
            text = f"# 第{ch}章　测试标题\n\n本章第{ch}行正文。\n\n关键引文{ch}号在此。\n"
            novel_memory.chapter_path(self.root, ch).write_text(text, encoding="utf-8")
            ev = {
                "id": f"EV-{ch:06d}-01",
                "status": "canon_text",
                "fact": f"第{ch}章发生关键引文{ch}事件",
                "time_start": None,
                "time_end": None,
                "location_id": "LOC-场",
                "participants": ["CH-0001"],
                "causes": [],
                "consequences": [],
                "source": {
                    "chapter": ch,
                    "path": f"manuscript/chapters/{ch:06d}.md",
                    "paragraphs": [3, 3],
                    "quote": f"关键引文{ch}号在此。",
                },
                "tags": ["测试"],
            }
            card = {
                "chapter": ch,
                "title": f"测试标题{ch}",
                "status": "canon_text",
                "summary": f"第{ch}章摘要",
                "pov": "CH-0001",
                "participants": ["CH-0001"],
                "events": [ev],
                "state_changes": [],
                "knowledge_changes": [],
                "foreshadowing_changes": [],
                "open_questions": [],
            }
            novel_memory.write_json(self.root / "memory" / "chapter_cards" / f"{ch:06d}.json", card)
            all_events.append(ev)
        (self.root / "memory" / "events.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in all_events), encoding="utf-8"
        )
        ch_last = count
        char = {
            "id": "CH-0001",
            "name": "楚不见",
            "aliases": ["不见"],
            "status": "canon_text",
            "current_state": {"location": "场内"},
            "state_history": [{"chapter": ch_last, "value": "ok", "source_event_ids": [f"EV-{ch_last:06d}-01"]}],
            "last_appearance": ch_last,
            "source_refs": [{"type": "canon_text", "chapter": ch_last, "path": f"manuscript/chapters/{ch_last:06d}.md"}],
        }
        novel_memory.write_json(self.root / "memory" / "characters" / "CH-0001.json", char)
        return all_events

    def read_events_lines(self) -> list[dict]:
        p = self.root / "memory" / "events.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    def write_events_lines(self, events: list[dict]) -> None:
        (self.root / "memory" / "events.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8"
        )

    # ---------------- original regression tests ----------------

    def test_init_is_non_destructive(self) -> None:
        config_path = self.root / "memory" / "project.json"
        original = config_path.read_text(encoding="utf-8")
        novel_memory.init_project(self.root)
        self.assertEqual(original, config_path.read_text(encoding="utf-8"))
        self.assertTrue((self.root / "memory" / "templates" / "chapter_card.json").is_file())

    def test_validate_and_build_context(self) -> None:
        self.write_sample_chapter()
        event = self.sample_event("这半块铜符你收好，别让他知道。")
        card = {
            "chapter": 1,
            "title": "渡口",
            "status": "canon_text",
            "summary": "周庚在渡口交出铜符。",
            "pov": ["CH-0001"],
            "participants": ["CH-0001"],
            "events": [event],
            "state_changes": [],
            "knowledge_changes": [],
            "foreshadowing_changes": [],
            "open_questions": [],
        }
        novel_memory.write_json(self.root / "memory" / "chapter_cards" / "000001.json", card)
        (self.root / "memory" / "events.jsonl").write_text(
            json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        character = {
            "id": "CH-0001",
            "name": "林遥",
            "aliases": ["阿遥"],
            "status": "canon_text",
            "current_state": {},
            "source_refs": ["EV-000001-01"],
        }
        novel_memory.write_json(self.root / "memory" / "characters" / "CH-0001.json", character)
        loop = {
            "id": "FS-0001",
            "type": "mystery",
            "status": "open",
            "fact_status": "canon_text",
            "surface_meaning": "铜符的来历不明",
            "related_entities": ["CH-0001"],
            "setup_event_ids": ["EV-000001-01"],
            "due_start": 1,
            "due_end": 3,
        }
        (self.root / "memory" / "foreshadowing.jsonl").write_text(
            json.dumps(loop, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors)
        context = novel_memory.build_context(self.root, 2, ["CH-0001"], ["铜符"])
        self.assertIn("EV-000001-01", context)
        self.assertIn("CH-0001", context)
        self.assertIn("FS-0001", context)
        self.assertIn("雨落渡口", context)

    def test_validate_rejects_unsupported_quote(self) -> None:
        self.write_sample_chapter()
        event = self.sample_event("一句正文里不存在的话")
        card = {
            "chapter": 1,
            "summary": "测试章节",
            "participants": [],
            "events": [event],
        }
        novel_memory.write_json(self.root / "memory" / "chapter_cards" / "000001.json", card)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("引文未在" in error for error in errors))

    # ---------------- new strict validation tests ----------------

    def test_strict_valid_baseline_passes(self) -> None:
        self.make_valid_project(2)
        errors, warnings = novel_memory.validate_project(self.root)
        self.assertEqual([], errors)
        self.assertEqual([], warnings)

    def test_rejects_card_global_event_divergence(self) -> None:
        events = self.make_valid_project(1)
        card_p = self.root / "memory" / "chapter_cards" / "000001.json"
        card = json.loads(card_p.read_text(encoding="utf-8"))
        card["events"][0]["fact"] = "被改成另一件事"
        novel_memory.write_json(card_p, card)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("不一致" in e for e in errors), errors)

        # Also test card event entirely missing from events.jsonl
        self.write_events_lines([])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("未同步写入 events.jsonl" in e for e in errors), errors)

    def test_rejects_global_event_missing_from_card(self) -> None:
        events = self.make_valid_project(1)
        extra = dict(events[0])
        extra["id"] = "EV-000001-99"
        self.write_events_lines(events + [extra])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("未写入该章章节卡" in e for e in errors), errors)

    def test_rejects_quote_outside_stated_paragraph_range(self) -> None:
        events = self.make_valid_project(1)
        bad_src = dict(events[0]["source"])
        bad_src["paragraphs"] = [2, 2]  # quote is on non-empty line 3
        events[0]["source"] = bad_src
        self.write_events_lines(events)
        card_p = self.root / "memory" / "chapter_cards" / "000001.json"
        card = json.loads(card_p.read_text(encoding="utf-8"))
        card["events"][0]["source"] = bad_src
        novel_memory.write_json(card_p, card)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("不在 source.paragraphs" in e for e in errors), errors)

    def test_rejects_broken_foreign_keys(self) -> None:
        self.make_valid_project(1)
        card_p = self.root / "memory" / "chapter_cards" / "000001.json"
        card = json.loads(card_p.read_text(encoding="utf-8"))
        card["knowledge_changes"] = [{"character_id": "CH-0001", "about_event_id": "EV-999999-99", "belief": "knows"}]
        novel_memory.write_json(card_p, card)
        loops = [{
            "id": "FS-0001", "status": "open", "development_event_ids": ["EV-888888-88"],
            "setup_event_ids": [],
        }]
        (self.root / "memory" / "foreshadowing.jsonl").write_text(
            "\n".join(json.dumps(l, ensure_ascii=False) for l in loops) + "\n", encoding="utf-8"
        )
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("EV-999999-99" in e for e in errors), errors)
        self.assertTrue(any("EV-888888-88" in e for e in errors), errors)

    def test_rejects_stale_last_appearance_and_open_loop_with_payoff(self) -> None:
        self.make_valid_project(2)
        char_p = self.root / "memory" / "characters" / "CH-0001.json"
        char = json.loads(char_p.read_text(encoding="utf-8"))
        char["last_appearance"] = 1
        novel_memory.write_json(char_p, char)
        loop = {
            "id": "FS-0001", "status": "open", "setup_event_ids": ["EV-000001-01"],
            "development_event_ids": [], "payoff_event_id": "EV-000001-01",
        }
        (self.root / "memory" / "foreshadowing.jsonl").write_text(
            json.dumps(loop, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("last_appearance=1" in e for e in errors), errors)
        self.assertTrue(any("状态冲突" in e for e in errors), errors)

    def test_snapshot_pending_loop_time_aware(self) -> None:
        self.make_valid_project(2)
        loop = {
            "id": "FS-0001", "status": "resolved", "setup_event_ids": ["EV-000001-01"],
            "development_event_ids": [], "payoff_event_id": "EV-000002-01",
        }
        (self.root / "memory" / "foreshadowing.jsonl").write_text(
            json.dumps(loop, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        # Historical snapshot at ch1: FS-0001 resolved only at ch2, so listing it pending at ch1 is correct.
        novel_memory.write_json(self.root / "memory" / "state" / "000001.json", {"chapter": 1, "pending_loops": ["FS-0001"]})
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        # Latest snapshot at ch2 must not still list FS-0001 as pending.
        novel_memory.write_json(self.root / "memory" / "state" / "000002.json", {"chapter": 2, "pending_loops": ["FS-0001"]})
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("000002.json" in e and "FS-0001" in e for e in errors), errors)

    def test_outline_status_sync_checked(self) -> None:
        self.make_valid_project(2)
        odir = self.root / "outlines"
        odir.mkdir(exist_ok=True)
        op = odir / "细纲.md"
        op.write_text(
            "| 章 | 名 | 状态 |\n|---|---|---|\n"
            "| 1 | A | `canon_text` |\n| 2 | B | `canon_text` |\n| 3 | C | `planned` |\n",
            encoding="utf-8",
        )
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        op.write_text(op.read_text(encoding="utf-8").replace("| 2 | B | `canon_text` |", "| 2 | B | `draft` |"), encoding="utf-8")
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("细纲状态未同步" in e or "状态仍为 draft" in e for e in errors), errors)

        op.write_text(op.read_text(encoding="utf-8").replace("| 3 | C | `planned` |", "| 3 | C | `canon_text` |"), encoding="utf-8")
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("正史正文文件不存在" in e for e in errors), errors)

    def test_truth_status_and_context_label(self) -> None:
        self.make_valid_project(1)
        loop = {
            "id": "FS-0001", "status": "open", "setup_event_ids": ["EV-000001-01"],
            "development_event_ids": [], "due_start": 1, "due_end": 5,
            "surface_meaning": "谜面", "true_meaning": "这是未证实的猜测",
        }
        (self.root / "memory" / "foreshadowing.jsonl").write_text(
            json.dumps(loop, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        ctx = novel_memory.build_context(self.root, 2, ["CH-0001"], ["谜面"])
        self.assertIn("拟定真相/推测", ctx)
        loop["truth_status"] = "bogus"
        (self.root / "memory" / "foreshadowing.jsonl").write_text(json.dumps(loop, ensure_ascii=False) + "\n", encoding="utf-8")
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("无效 truth_status" in e for e in errors), errors)

    # ---------------- build_context retrieval bug fixes ----------------

    def test_build_context_recency_and_compact_characters_and_pov(self) -> None:
        # 18 chapters each with an event on CH-0001; old implementation starved ch13-18 in top-50.
        self.make_valid_project(18)
        char_p = self.root / "memory" / "characters" / "CH-0001.json"
        char = json.loads(char_p.read_text(encoding="utf-8"))
        char["state_history"] = [{"chapter": i, "value": f"marker_hist_{i:02d}", "source_event_ids": []} for i in range(1, 21)]
        novel_memory.write_json(char_p, char)
        # A decoy character aliased to single char '楚' must not be pulled by string pov='楚不见' splitting.
        novel_memory.write_json(self.root / "memory" / "characters" / "CH-0099.json", {
            "id": "CH-0099", "name": "路人甲", "aliases": ["楚"], "current_state": {}, "last_appearance": 18,
        })
        # Make card 18 pov string '楚不见' (name, not ID); decoy CH-0099 alias '楚' must not be pulled.
        card18_p = self.root / "memory" / "chapter_cards" / "000018.json"
        card18 = json.loads(card18_p.read_text(encoding="utf-8"))
        card18["pov"] = "楚不见"
        novel_memory.write_json(card18_p, card18)

        ctx = novel_memory.build_context(self.root, 19, [], [])
        people_sec = ctx.split("## 相关人物")[1].split("## 相关事件")[0]
        self.assertIn("### CH-0001 楚不见", people_sec)  # matched via full name pov='楚不见' and card participants
        self.assertNotIn("### CH-0099 路人甲", people_sec)  # NOT matched via single char '楚'

        char_sec = people_sec.split("### CH-0001 楚不见")[1]
        self.assertIn("marker_hist_20", char_sec)
        self.assertNotIn("marker_hist_05", char_sec)  # compact view only keeps last 4

        ev_sec = ctx.split("## 相关事件")[1].split("## 活跃伏笔")[0]
        self.assertIn("EV-000018-01", ev_sec)
        self.assertIn("EV-000017-01", ev_sec)

    def test_build_context_auto_loads_world_and_outline_lookahead(self) -> None:
        self.make_valid_project(1)
        (self.root / "memory" / "world" / "规则.md").write_text("世界铁律暗号WXYZ", encoding="utf-8")
        odir = self.root / "outlines"
        odir.mkdir(exist_ok=True)
        rows = ["| 章 | 名 | 内容 | 状态 |", "|---|---|---|---|"]
        for n in range(1, 26):
            st = "`canon_text`" if n == 1 else "`planned`"
            rows.append(f"| {n} | 第{n}章 | 标记词ROW{n} | {st} |")
        (odir / "细纲.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
        ctx = novel_memory.build_context(self.root, 2, ["CH-0001"], [])
        self.assertIn("世界铁律暗号WXYZ", ctx)
        outline_sec = ctx.split("## 本章与后续细纲衔接")[1].split("## 分层摘要")[0]
        self.assertIn("标记词ROW1", outline_sec)   # previous row (chapter-1)
        self.assertIn("标记词ROW2", outline_sec)   # current
        self.assertIn("标记词ROW7", outline_sec)   # chapter+lookahead = 7
        self.assertNotIn("标记词ROW8", outline_sec)  # beyond lookahead
        self.assertNotIn("标记词ROW20", outline_sec)

    def test_source_excerpts_prioritize_recent_chapters(self) -> None:
        for ch in range(1, 10):
            novel_memory.chapter_path(self.root, ch).write_text(f"第{ch}章含铜符字眼\n", encoding="utf-8")
        ex = novel_memory.source_excerpts(self.root, 10, ["铜符"], 2)
        self.assertEqual(2, len(ex))
        self.assertIn("000009.md", ex[0][0])
        self.assertIn("000008.md", ex[1][0])

    # ---------------- promote transactional tests ----------------

    def test_promote_success_and_rollback(self) -> None:
        self.make_valid_project(1)
        odir = self.root / "outlines"
        odir.mkdir(exist_ok=True)
        op = odir / "细纲.md"
        op.write_text("| 章 | 名 | 状态 |\n|---|---|---|\n| 1 | A | `canon_text` |\n| 2 | B | `draft` |\n", encoding="utf-8")

        draft_file = self.root / "drafts" / "ch2.md"
        draft_file.write_text("# 第二章　测试标题\n\n新章第二行。\n\n关键引文2号在此。\n", encoding="utf-8")
        # Note: non-empty lines -> 1 title, 2 body, 3 quote => paragraphs [3,3]
        ev2 = {
            "id": "EV-000002-01", "status": "canon_text", "fact": "第2章新事件",
            "participants": ["CH-0001"],
            "source": {"chapter": 2, "path": "manuscript/chapters/000002.md", "paragraphs": [3, 3], "quote": "关键引文2号在此。"},
        }
        card2 = {
            "chapter": 2, "title": "测试标题", "summary": "第二章摘要", "participants": ["CH-0001"],
            "events": [ev2], "state_changes": [], "knowledge_changes": [], "foreshadowing_changes": [], "open_questions": [],
        }
        card_p = self.root / "drafts" / "card2.json"
        novel_memory.write_json(card_p, card2)

        # 1) Character CH-0001 still has last_appearance=1 -> must abort and rollback everything.
        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_chapter(self.root, card_p, draft_file, update_outline=True)
        self.assertIn("回滚", str(ctx.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertFalse((self.root / "memory" / "chapter_cards" / "000002.json").exists())
        self.assertEqual(1, len(self.read_events_lines()))
        self.assertIn("| 2 | B | `draft` |", op.read_text(encoding="utf-8"))

        # 2) Update character to ch2 -> succeeds atomically and flips outline row.
        char_p = self.root / "memory" / "characters" / "CH-0001.json"
        char = json.loads(char_p.read_text(encoding="utf-8"))
        char["last_appearance"] = 2
        char["source_refs"].append({"type": "canon_text", "chapter": 2, "path": "manuscript/chapters/000002.md"})
        novel_memory.write_json(char_p, char)
        msgs = novel_memory.promote_chapter(self.root, card_p, draft_file, update_outline=True)
        self.assertTrue(any("事务式入账第 2 章" in m for m in msgs))
        self.assertTrue(novel_memory.chapter_path(self.root, 2).is_file())
        self.assertEqual(2, len(self.read_events_lines()))
        self.assertIn("| 2 | B | `canon_text` |", op.read_text(encoding="utf-8"))
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

        # 3) Re-running promote on same chapter must NOT duplicate events in events.jsonl.
        novel_memory.promote_chapter(self.root, card_p, draft_file, update_outline=True)
        self.assertEqual(2, len(self.read_events_lines()))

    def test_promote_rejects_multi_chapter_file_without_touching_canon(self) -> None:
        self.make_valid_project(1)
        draft_file = self.root / "drafts" / "batch.md"
        draft_file.write_text("# 第二章　A\n\n正文甲。\n\n# 第三章　B\n\n正文乙。\n", encoding="utf-8")
        before = (self.root / "memory" / "events.jsonl").read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            novel_memory.promote_chapter(self.root, self.root / "memory" / "chapter_cards" / "000001.json", draft_file)
        self.assertEqual(before, (self.root / "memory" / "events.jsonl").read_text(encoding="utf-8"))

    def test_audit_reports_overdue_loop_and_old_context_cache(self) -> None:
        self.make_valid_project(3)
        loop = {
            "id": "FS-0001", "status": "open", "setup_event_ids": ["EV-000001-01"],
            "development_event_ids": [], "due_start": 1, "due_end": 2,
        }
        (self.root / "memory" / "foreshadowing.jsonl").write_text(json.dumps(loop, ensure_ascii=False) + "\n", encoding="utf-8")
        (self.root / "context" / "第2章_基础上下文.md").write_text("旧缓存", encoding="utf-8")
        errors, warnings, advisories = novel_memory.audit_project(self.root)
        self.assertEqual([], errors, errors)
        joined = "\n".join(advisories)
        self.assertIn("due_end=2", joined)
        self.assertIn("第2章_基础上下文.md", joined)

    # ---------------- term first-appearance & reader explanation tests ----------------

    def write_terms(self, entries: list[dict]) -> None:
        (self.root / "memory" / "terms.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8"
        )

    def read_terms(self) -> list[dict]:
        p = self.root / "memory" / "terms.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    def make_term(self, term: str = "星元", **kw) -> dict:
        base = {
            "id": kw.pop("id", "TERM-0001"),
            "term": term,
            "aliases": kw.pop("aliases", []),
            "category": "力量体系",
            "status": "active",
            "explain_required": kw.pop("explain_required", True),
            "reader_definition": kw.pop("reader_definition", "驱动星赐或星图消耗的能量，可修炼恢复。"),
            "exclude_patterns": kw.pop("exclude_patterns", []),
        }
        base.update(kw)
        return base

    def test_init_creates_terms_ledger_and_template(self) -> None:
        self.assertTrue((self.root / "memory" / "terms.jsonl").is_file())
        self.assertEqual([], self.read_terms())
        tpl = json.loads((self.root / "memory" / "templates" / "term.json").read_text(encoding="utf-8"))
        self.assertIn("reader_definition", tpl)
        self.assertIn("explanation", tpl)

    def test_term_valid_inline_explanation_passes(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text(
            "# 第一章　测试\n\n星元在掌心亮起微光。\n\n星元，是星赐者驱动星图消耗的能量。\n", encoding="utf-8"
        )
        t = self.make_term(
            first_appearance={"chapter": 1, "paragraphs": [2], "quote": "星元"},
            explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [3], "quote": "星元，是星赐者驱动星图消耗的能量。"},
        )
        self.write_terms([t])
        errors, warnings = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        self.assertEqual([], [w for w in warnings if "术语" in w or "候选词" in w])

    def test_term_unexplained_first_appearance_is_error(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text(
            "# 第一章　测试\n\n星元在掌心亮起微光。\n", encoding="utf-8"
        )
        self.write_terms([self.make_term()])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("未登记 explanation" in e for e in errors), errors)

    def test_term_cross_chapter_explanation_rejected_for_same_scene(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n星元在掌心亮起微光。\n", encoding="utf-8")
        novel_memory.chapter_path(self.root, 2).write_text(
            "# 第二章　B\n\n花晓晴解释星元是一种能量，驱动星图全靠它。\n", encoding="utf-8"
        )
        t = self.make_term(
            explanation={"mode": "same_scene", "chapter": 2, "paragraphs": [2], "quote": "星元是一种能量，驱动星图全靠它。"}
        )
        self.write_terms([t])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("与首现章第1章不一致" in e for e in errors), errors)

    def test_term_explanation_lag_window_enforced(self) -> None:
        cfg_p = self.root / "memory" / "project.json"
        cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
        cfg["term_explanation_max_lag_paragraphs"] = 3
        novel_memory.write_json(cfg_p, cfg)

        body = ["# 第一章　A", "星元在掌心亮起微光。"] + [f"无关过渡第{i}句。" for i in range(4)] + ["这里终于解释星元是能量。"]
        novel_memory.chapter_path(self.root, 1).write_text("\n\n".join(body) + "\n", encoding="utf-8")
        t = self.make_term(
            explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [7], "quote": "这里终于解释星元是能量。"}
        )
        self.write_terms([t])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("超出首现就近范围" in e for e in errors), errors)

    def test_term_short_quote_wrong_range_and_unrelated_window_rejected(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text(
            "# 第一章　A\n\n星元在掌心亮起。\n\n无关描写天气很好阳光温暖。\n", encoding="utf-8"
        )
        # 1) Quote too short (just the term).
        t1 = self.make_term(explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [2], "quote": "星元"})
        self.write_terms([t1])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("至少 8 字" in e for e in errors), errors)

        # 2) Quote outside stated range.
        t2 = self.make_term(explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [2], "quote": "无关描写天气很好阳光温暖。"})
        self.write_terms([t2])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("不在 source.paragraphs 标注的段落" in e for e in errors), errors)

        # 3) Window does not mention term at all (unrelated paragraph filling).
        t3 = self.make_term(explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [3], "quote": "无关描写天气很好阳光温暖。"})
        self.write_terms([t3])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("未出现「星元」" in e for e in errors), errors)

    def test_term_recorded_first_appearance_must_match_truth(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n星元在掌心亮起。\n", encoding="utf-8")
        novel_memory.chapter_path(self.root, 2).write_text(
            "# 第二章　B\n\n星元，是星赐者驱动星图消耗的能量。\n", encoding="utf-8"
        )
        t = self.make_term(
            first_appearance={"chapter": 2, "paragraphs": [2], "quote": "星元"},
            explanation={"mode": "same_scene", "chapter": 2, "paragraphs": [2], "quote": "星元，是星赐者驱动星图消耗的能量。"},
        )
        self.write_terms([t])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("与正史真实首现不符" in e for e in errors), errors)

    def test_term_exclude_patterns_and_aliases(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text(
            "# 第一章　A\n\n他拼命突破限制，试图打破限制。\n", encoding="utf-8"
        )
        novel_memory.chapter_path(self.root, 2).write_text(
            "# 第二章　B\n\n破限，是冲击身体极限阈值的练法。\n", encoding="utf-8"
        )
        # Without exclude_patterns, 破限 matches inside 突破限制 at ch1 and fails ch2 explanation check.
        self.write_terms([self.make_term("破限", explanation={"mode": "same_scene", "chapter": 2, "paragraphs": [2], "quote": "破限，是冲击身体极限阈值的练法。"})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("与首现章第1章不一致" in e for e in errors), errors)

        # With exclude_patterns, false positives skipped, real first at ch2 passes.
        self.write_terms([self.make_term(
            "破限",
            exclude_patterns=["突破限制", "打破限制"],
            explanation={"mode": "same_scene", "chapter": 2, "paragraphs": [2], "quote": "破限，是冲击身体极限阈值的练法。"},
        )])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

        # Alias earlier than canonical name counts as first occurrence.
        novel_memory.chapter_path(self.root, 3).write_text("# 第三章　C\n\n青衡联合评测名单贴出。\n", encoding="utf-8")
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n联合评测海报贴出。\n", encoding="utf-8")
        ta = self.make_term(
            "青衡联合评测", id="TERM-0002", aliases=["联合评测"],
            reader_definition="多校参加的联赛资格积分赛。",
            first_appearance={"chapter": 1, "paragraphs": [2], "quote": "联合评测"},
            explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [2], "quote": "联合评测海报贴出，多校同台。"},
        )
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n联合评测海报贴出，多校同台。\n", encoding="utf-8")
        self.write_terms([ta])
        reports, term_errors, _, _ = novel_memory.inspect_terms(self.root, novel_memory.load_config(self.root))
        self.assertEqual([], term_errors, term_errors)
        self.assertEqual(1, reports[0]["first"]["chapter"])
        self.assertEqual("联合评测", reports[0]["first"]["matched_word"])

    def test_term_deferred_and_delayed_payoff_rules(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n神秘的星元在石板上发光。\n", encoding="utf-8")
        # deferred without author_approved -> error
        self.write_terms([self.make_term(explanation={"mode": "deferred", "author_approved": False, "explain_by_chapter": 2})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("author_approved: true" in e for e in errors), errors)

        # approved with future deadline -> ok
        self.write_terms([self.make_term(explanation={"mode": "deferred", "author_approved": True, "explain_by_chapter": 2})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

        # deadline passes once ch3 exists -> error
        novel_memory.chapter_path(self.root, 2).write_text("# 第二章　B\n\n过渡。\n", encoding="utf-8")
        novel_memory.chapter_path(self.root, 3).write_text("# 第三章　C\n\n过渡。\n", encoding="utf-8")
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("延后解释期限" in e for e in errors), errors)

        # delayed_payoff with real later quote + approval -> ok
        novel_memory.chapter_path(self.root, 2).write_text("# 第二章　B\n\n后来大家才知道星元是一种驱动星图的能量。\n", encoding="utf-8")
        self.write_terms([self.make_term(
            explanation={
                "mode": "delayed_payoff", "author_approved": True, "chapter": 2,
                "paragraphs": [2], "quote": "星元是一种驱动星图的能量",
            }
        )])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_autofill_only_fills_first_appearance_never_explanation(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n星元在掌心亮起。\n", encoding="utf-8")
        self.write_terms([self.make_term()])
        changed, _ = novel_memory.autofill_first_appearance(self.root)
        self.assertEqual(1, changed)
        entry = self.read_terms()[0]
        self.assertEqual(1, entry["first_appearance"]["chapter"])
        self.assertIsNone(entry.get("explanation"))
        _, term_errors, _, _ = novel_memory.inspect_terms(self.root, novel_memory.load_config(self.root))
        self.assertTrue(term_errors)

    def test_unregistered_world_candidate_warning_and_strict_flag(self) -> None:
        (self.root / "memory" / "world" / "设定.md").write_text("**暗星力**是星核能源。", encoding="utf-8")
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n暗星力在掌心凝聚。\n", encoding="utf-8")
        errors, warnings = novel_memory.validate_project(self.root)
        self.assertFalse(any("暗星力" in e for e in errors), errors)
        self.assertTrue(any("暗星力" in w for w in warnings), warnings)

        cfg_p = self.root / "memory" / "project.json"
        cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
        cfg["term_candidates_as_errors"] = True
        novel_memory.write_json(cfg_p, cfg)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("暗星力" in e for e in errors), errors)

    def _prepare_ch2_for_promote(self) -> tuple[Path, Path]:
        self.make_valid_project(1)
        char_p = self.root / "memory" / "characters" / "CH-0001.json"
        char = json.loads(char_p.read_text(encoding="utf-8"))
        char["last_appearance"] = 2
        char["source_refs"].append({"type": "canon_text", "chapter": 2, "path": "manuscript/chapters/000002.md"})
        novel_memory.write_json(char_p, char)

        draft = self.root / "drafts" / "ch2.md"
        draft.write_text(
            "# 第二章　测试标题\n\n暗星力在掌心炸开。\n\n暗星力，是人族从星核里提炼的特种能量。\n\n关键引文2号在此。\n",
            encoding="utf-8",
        )
        ev2 = {
            "id": "EV-000002-01", "status": "canon_text", "fact": "楚不见打出暗星力",
            "participants": ["CH-0001"],
            "source": {"chapter": 2, "path": "manuscript/chapters/000002.md", "paragraphs": [4], "quote": "关键引文2号在此。"},
        }
        return draft, ev2

    def test_promote_new_terms_enforced_and_atomic_rollback(self) -> None:
        draft, ev2 = self._prepare_ch2_for_promote()
        card_p = self.root / "drafts" / "card2.json"

        def make_card(new_terms):
            return {
                "chapter": 2, "title": "测试标题", "summary": "第二章摘要", "participants": ["CH-0001"],
                "events": [ev2], "state_changes": [], "knowledge_changes": [], "foreshadowing_changes": [],
                "open_questions": [], "new_terms": new_terms,
            }

        # 1) Declared string new term not in terms.jsonl -> rollback
        novel_memory.write_json(card_p, make_card(["暗星力"]))
        with self.assertRaises(ValueError) as ctx1:
            novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertIn("未在 memory/terms.jsonl 登记", str(ctx1.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())

        # 2) Dict upsert with fake explanation quote -> promote validate fails and rolls back BOTH text & terms.jsonl
        before_terms = (self.root / "memory" / "terms.jsonl").read_text(encoding="utf-8")
        bad_card = make_card([{
            "term": "暗星力", "reader_definition": "星核能量",
            "explanation": {"mode": "same_scene", "chapter": 2, "paragraphs": [3], "quote": "不存在的假解释引文一句话"},
        }])
        novel_memory.write_json(card_p, bad_card)
        with self.assertRaises(ValueError) as ctx2:
            novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertIn("回滚", str(ctx2.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertEqual(before_terms, (self.root / "memory" / "terms.jsonl").read_text(encoding="utf-8"))

        # 3) Real explanation -> atomic success, ledger + canon written together.
        good_card = make_card([{
            "term": "暗星力", "reader_definition": "人族从星核提炼的特种能量",
            "explanation": {"mode": "same_scene", "chapter": 2, "paragraphs": [3], "quote": "暗星力，是人族从星核里提炼的特种能量。"},
        }])
        novel_memory.write_json(card_p, good_card)
        novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertTrue(novel_memory.chapter_path(self.root, 2).is_file())
        self.assertEqual("暗星力", self.read_terms()[0]["term"])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_check_draft_terms_windows_and_cues(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n普通训练开始。\n", encoding="utf-8")
        self.write_terms([self.make_term("星元")])
        d1 = self.root / "drafts" / "d1.md"
        d1.write_text("# 第十九章　A\n\n他催动星元向前。\n\n未登记新词甲在风里转动，跑道很长。\n", encoding="utf-8")
        out1 = novel_memory.check_draft_terms(self.root, d1, ["未登记新词甲"], 19)
        self.assertIn("【本草稿首现于正文】「星元」", out1)
        self.assertIn("【高风险】", out1)
        self.assertIn("【本草稿首现于正文】「未登记新词甲」", out1)

        d2 = self.root / "drafts" / "d2.md"
        d2.write_text("# 第十九章　A\n\n他催动星元向前。\n\n星元是一种驱动星赐的能量，耗尽就会头晕脱力。\n", encoding="utf-8")
        out2 = novel_memory.check_draft_terms(self.root, d2, [], 19)
        self.assertIn("疑似解释句式", out2)
        self.assertNotIn("【高风险】", out2)

        d3 = self.root / "drafts" / "d3.md"
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n星赐仪式结束。\n", encoding="utf-8")
        self.write_terms([self.make_term("星赐", explanation={"mode": "same_scene", "chapter": 1, "paragraphs": [2], "quote": "星赐仪式结束后人群散去"})])
        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n星赐仪式结束后人群散去。\n", encoding="utf-8")
        d3.write_text("# 第十九章　A\n\n又是星赐觉醒季。\n", encoding="utf-8")
        out3 = novel_memory.check_draft_terms(self.root, d3, [], 19)
        self.assertIn("[正史已首现] 「星赐」", out3)

    def test_world_candidate_filters_person_names_titles_and_custom_stopwords(self) -> None:
        novel_memory.write_json(self.root / "memory" / "characters" / "CH-0001.json", {
            "id": "CH-0001", "name": "楚不见", "aliases": ["楚哥"],
        })
        (self.root / "memory" / "world" / "设定.md").write_text(
            "**楚不见**与**楚哥**提到**沈医生**、**老校工**，以及**星元**和**不会**。\n", encoding="utf-8"
        )
        novel_memory.chapter_path(self.root, 1).write_text(
            "# 第一章　A\n\n楚不见、楚哥、沈医生、老校工都说星元不会少。\n", encoding="utf-8"
        )
        cands = novel_memory.extract_world_term_candidates(self.root, ["老校工"])
        self.assertIn("星元", cands)
        for bad in ("楚不见", "楚哥", "沈医生", "老校工", "不会"):
            self.assertNotIn(bad, cands)

    def test_build_context_and_terms_cli(self) -> None:
        import contextlib
        import io
        from unittest import mock

        novel_memory.chapter_path(self.root, 1).write_text("# 第一章　A\n\n普通训练。\n", encoding="utf-8")
        self.write_terms([self.make_term("星元", intro_plan_chapter=2)])
        ctx = novel_memory.build_context(self.root, 2, [], ["星元"])
        self.assertIn("术语与名词首现解释", ctx)
        self.assertIn("驱动星赐或星图消耗的能量", ctx)

        # CLI exits 1 for unintroduced? No, unintroduced is not error -> 0. Once in canon unexplained -> 1.
        buf = io.StringIO()
        with mock.patch("sys.argv", ["novel_memory.py", "terms", str(self.root), "--json"]), contextlib.redirect_stdout(buf):
            rc = novel_memory.main()
        self.assertEqual(0, rc)
        data = json.loads(buf.getvalue())
        self.assertEqual("unintroduced", data["terms"][0]["status_label"])

        novel_memory.chapter_path(self.root, 2).write_text("# 第二章　B\n\n星元消耗很大。\n", encoding="utf-8")
        with mock.patch("sys.argv", ["novel_memory.py", "terms", str(self.root)]), contextlib.redirect_stdout(io.StringIO()):
            rc2 = novel_memory.main()
        self.assertEqual(1, rc2)


    # ---------------- context budget & cost-control tests ----------------

    def _make_big_context_project(self) -> None:
        self.make_valid_project(8)
        # Rich chapter 8 with early marker far from ending.
        lines = ["# 第八章　早期标记START_OF_CH8"] + [f"第{i}段普通战斗描写，刀光剑影连绵不绝。" for i in range(120)] + ["结尾标记TAIL_OF_CH8"] + ["最后一行收束。"]
        novel_memory.chapter_path(self.root, 8).write_text("\n\n".join(lines) + "\n", encoding="utf-8")
        # Large world file with relevant and irrelevant sections.
        world_text = (
            "# 世界设定\n\n## 无关历法源流\n" + ("历史长河源远流长。" * 120) + "\n\n## 联赛资格硬规则\n"
            + ("联赛资格积分不可校内赛互认，联赛资格违规则取消。" * 20) + "\n\n## 次要补遗\n"
            + ("杂项细节。" * 100) + "\n"
        )
        (self.root / "memory" / "world" / "zz_赛事规则.md").write_text(world_text, encoding="utf-8")
        (self.root / "memory" / "world" / "aa_杂项.md").write_text(
            "# 杂项\n\n## 杂项细则\n" + ("无关紧要描写。" * 200) + "\n", encoding="utf-8"
        )
        # Character with huge history & knowledge lists and current_state.
        char_p = self.root / "memory" / "characters" / "CH-0001.json"
        ch = json.loads(char_p.read_text(encoding="utf-8"))
        ch["current_state"] = {"location": "位置标记LOC_XYZ", "injury": "右肩伤"}
        ch["state_history"] = [{"chapter": i, "value": f"历史细节值-{i}-" + "甲" * 60, "source_event_ids": []} for i in range(1, 21)]
        ch["knowledge"] = [{"about_event_id": f"EV-000001-01", "fact": f"认知长句-{i}-" + "乙" * 70} for i in range(12)]
        novel_memory.write_json(char_p, ch)
        # Many more characters so people section is big.
        for i in range(2, 10):
            cid = f"CH-{i:04d}"
            novel_memory.write_json(self.root / "memory" / "characters" / f"{cid}.json", {
                "id": cid, "name": f"配角{i}号", "status": "canon_text",
                "current_state": {"location": f"位置{i}号", "injury": "无伤" + "注" * 30},
                "relationships": [{"target": "CH-0001", "relation": "同学" + "甲" * 60} for _ in range(5)],
                "state_history": [{"chapter": 8, "value": "历史" + "丙" * 80, "source_event_ids": []} for _ in range(8)],
                "last_appearance": 8,
            })
        # 40 events in chapter 8 involving CH-0001.
        evs = self.read_events_lines()
        ev8 = [e for e in evs if e["id"] == "EV-000008-01"][0]
        # card 8 events extend and keep card-global sync valid.
        card8_p = self.root / "memory" / "chapter_cards" / "000008.json"
        card8 = json.loads(card8_p.read_text(encoding="utf-8"))
        new_evs = []
        for k in range(40):
            e = dict(ev8)
            e["id"] = f"EV-000008-{k + 10:02d}"
            e["fact"] = f"联赛资格争夺中的第{k}次交锋记录，涉及关键动作细节与位置变化。" + "详" * 40
            e["participants"] = ["CH-0001"]
            new_evs.append(e)
        card8["events"] = card8["events"] + new_evs
        card8["participants"] = ["CH-0001"] + [f"CH-{i:04d}" for i in range(2, 10)]
        novel_memory.write_json(card8_p, card8)
        evs.extend(new_evs)
        self.write_events_lines(evs)

    def test_context_budget_hard_cap_and_json_never_mangled(self) -> None:
        self._make_big_context_project()
        ctx = novel_memory.build_context(self.root, 9, ["CH-0001"], ["联赛资格"], budget=14000)
        self.assertLessEqual(len(ctx), 14000, f"context len {len(ctx)} exceeded budget 14000")
        # JSON blocks/lines that start with { or "- {" must parse cleanly (never cut mid-JSON).
        for line in ctx.splitlines():
            s = line.strip()
            candidate = s[2:] if s.startswith("- {") else (s if s.startswith("{") else None)
            if candidate is not None:
                json.loads(candidate)
        # Protected core survives even tight budget: target outline (if any), current_state marker, pointer guidance.
        self.assertIn("current_state", ctx)
        self.assertIn("位置标记LOC_XYZ", ctx)

    def test_context_full_and_granular_flags_restore_raw_data(self) -> None:
        self._make_big_context_project()
        lean = novel_memory.build_context(self.root, 9, ["CH-0001"], ["联赛资格"])
        full = novel_memory.build_context(self.root, 9, ["CH-0001"], ["联赛资格"], full=True)
        self.assertGreater(len(full), len(lean) * 2)
        # Lean uses previous tail, so START_OF_CH8 far at chapter head is excluded while TAIL_OF_CH8 included.
        self.assertNotIn("START_OF_CH8", lean)
        self.assertIn("TAIL_OF_CH8", lean)
        # Full restores chapter head + irrelevant world section + indented full event JSON.
        self.assertIn("START_OF_CH8", full)
        self.assertIn("杂项细节。杂项细节", full)
        self.assertIn("详" * 40, full)

        only_recent = novel_memory.build_context(self.root, 9, [], [], full_recent=True, budget=0)
        self.assertIn("START_OF_CH8", only_recent)
        self.assertNotIn("杂项细节。杂项细节", only_recent)  # world body stays lean (title in index only)
        only_world = novel_memory.build_context(self.root, 9, [], [], full_world=True, budget=0)
        self.assertIn("杂项细节。杂项细节", only_world)
        self.assertNotIn("START_OF_CH8", only_world)
        only_ev = novel_memory.build_context(self.root, 9, [], [], full_events=True, budget=0, max_events=5)
        self.assertIn('{\n  "id":', only_ev)

    def test_context_world_global_score_beats_alphabetical_order(self) -> None:
        self.make_valid_project(2)
        (self.root / "memory" / "world" / "zz_联赛规则.md").write_text(
            "# 规则\n\n## 联赛资格专章\n" + ("联赛资格与联合评测积分规则详解。" * 15) + "\n", encoding="utf-8"
        )
        (self.root / "memory" / "world" / "aa_前置长文.md").write_text(
            "# 前置\n\n## 无关宏观背景\n" + ("宏大历史叙事与背景介绍。" * 80) + "\n", encoding="utf-8"
        )
        cfg = novel_memory.load_config(self.root)
        cfg["max_world_total_chars"] = 900
        cfg["world_section_budget_chars"] = 600
        novel_memory.write_json(self.root / "memory" / "project.json", cfg)
        ctx = novel_memory.build_context(self.root, 2, [], ["联合评测"])
        wsec = ctx.split("## 世界规则")[1].split("## 术语与名词首现解释")[0]
        self.assertIn("zz_联赛规则.md", wsec.split("其余世界设定")[0])  # relevant file expanded despite zz_ alphabetical last
        self.assertNotIn("宏大历史叙事与背景介绍", wsec)

    def test_context_cli_budget_flags_and_stats(self) -> None:
        import contextlib
        import io
        from unittest import mock

        self._make_big_context_project()
        out_p = self.root / "context" / "out_ctx.md"
        buf = io.StringIO()
        argv = [
            "novel_memory.py", "build-context", str(self.root),
            "--chapter", "9", "--character", "CH-0001", "--keyword", "联赛资格",
            "--budget", "13000", "--max-events", "10", "--max-loops", "5",
            "--output", str(out_p), "--force", "--stats",
        ]
        with mock.patch("sys.argv", argv), contextlib.redirect_stdout(buf):
            rc = novel_memory.main()
        self.assertEqual(0, rc)
        text = out_p.read_text(encoding="utf-8")
        self.assertLessEqual(len(text), 13000)
        self.assertIn("估算约", buf.getvalue())
        self.assertIn("字符 |", buf.getvalue())

    def test_init_default_config_has_budget_settings(self) -> None:
        cfg = json.loads((self.root / "memory" / "project.json").read_text(encoding="utf-8"))
        self.assertIn("max_context_chars", cfg)
        self.assertGreater(cfg["max_context_chars"], 0)
        self.assertIn("recent_tail_chars", cfg)


class CoinedTermGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "novel"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _prepare_coined_ch2(self, body_paras: list[str], extra_new_terms=None) -> tuple[Path, Path]:
        novel_memory.init_project(self.root)
        ms1 = self.root / "manuscript" / "chapters" / "000001.md"
        ms1.write_text("# 第一章　起点\n\n他喝下一口清水，推开门走到街上。\n", encoding="utf-8")
        novel_memory.write_json(self.root / "memory" / "chapter_cards" / "000001.json", {
            "chapter": 1, "title": "起点", "summary": "起点", "status": "canon_text",
            "participants": [], "events": [], "state_changes": [], "knowledge_changes": [],
            "foreshadowing_changes": [], "open_questions": [],
        })
        char_dir = self.root / "memory" / "characters"
        novel_memory.write_json(char_dir / "CH-0001.json", {
            "id": "CH-0001", "name": "楚不见", "aliases": [], "status": "alive",
            "profile": {}, "first_appearance": 1, "last_appearance": 2,
            "current_state": {}, "state_history": [], "relationships": [],
            "knowledge": [], "unresolved_ties": [],
            "source_refs": [{"type": "canon_text", "chapter": 1, "path": "manuscript/chapters/000001.md"}],
        })
        draft = self.root / "drafts" / "ch2.md"
        body = ["# 第二章　试药"] + body_paras + ["关键引文2号在此。"]
        draft.write_text("\n\n".join(body) + "\n", encoding="utf-8")
        # non-empty lines: 1 title, 2 first para, 3 second para, 4 quote para
        ev2 = {
            "id": "EV-000002-01", "status": "canon_text", "fact": "楚不见测试新物",
            "participants": ["CH-0001"],
            "source": {"chapter": 2, "path": "manuscript/chapters/000002.md", "paragraphs": [len(body)], "quote": "关键引文2号在此。"},
        }
        card = {
            "chapter": 2, "title": "试药", "summary": "第二章摘要", "status": "canon_text",
            "participants": ["CH-0001"], "events": [ev2], "state_changes": [],
            "knowledge_changes": [], "foreshadowing_changes": [], "open_questions": [],
            "new_terms": extra_new_terms or [],
        }
        card_p = self.root / "drafts" / "card2.json"
        novel_memory.write_json(card_p, card)
        return draft, card_p

    def test_promote_blocks_unregistered_coined_noun_and_rolls_back(self) -> None:
        draft, card_p = self._prepare_coined_ch2([
            "他从兜里摸出一瓶淬体液，仰头灌了下去。",
            "他咂了咂嘴，觉得味道还行。",
        ])
        (self.root / "memory" / "world" / "武学.md").write_text("淬体境与淬体剂是基础修炼概念。", encoding="utf-8")
        events_before = (self.root / "memory" / "events.jsonl").read_text(encoding="utf-8")
        terms_before = (self.root / "memory" / "terms.jsonl").read_text(encoding="utf-8")

        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_chapter(self.root, card_p, draft)
        msg = str(ctx.exception)
        self.assertIn("淬体液", msg)
        self.assertIn("已回滚", msg)
        self.assertIn("淬体剂", msg)  # similar existing term hint from world doc
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertFalse((self.root / "memory" / "chapter_cards" / "000002.json").exists())
        self.assertEqual(events_before, (self.root / "memory" / "events.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(terms_before, (self.root / "memory" / "terms.jsonl").read_text(encoding="utf-8"))

    def test_promote_coined_gate_escape_paths(self) -> None:
        # Path 1: ignore list with author confirmation
        draft, card_p = self._prepare_coined_ch2(["他喝下一瓶淬体液解渴。"])
        pj = self.root / "memory" / "project.json"
        cfg = json.loads(pj.read_text(encoding="utf-8"))
        cfg["term_discovery_ignore"] = ["淬体液"]
        pj.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertTrue(novel_memory.chapter_path(self.root, 2).exists())

    def test_promote_coined_gate_allow_flag_and_warn_mode(self) -> None:
        draft, card_p = self._prepare_coined_ch2(["他喝下一瓶淬体液解渴。"])
        novel_memory.promote_chapter(self.root, card_p, draft, allow_coined_terms=["淬体液"])
        self.assertTrue(novel_memory.chapter_path(self.root, 2).exists())

        # Fresh ch3 with warn mode
        char_p = self.root / "memory" / "characters" / "CH-0001.json"
        ch = json.loads(char_p.read_text(encoding="utf-8"))
        ch["last_appearance"] = 3
        novel_memory.write_json(char_p, ch)
        c2 = json.loads((self.root / "memory" / "chapter_cards" / "000002.json").read_text(encoding="utf-8"))
        c2["chapter"] = 3
        c2["events"][0]["id"] = "EV-000003-01"
        c2["events"][0]["source"]["chapter"] = 3
        c2["events"][0]["source"]["path"] = "manuscript/chapters/000003.md"
        c3_card = self.root / "drafts" / "card3.json"
        novel_memory.write_json(c3_card, c2)
        d3 = self.root / "drafts" / "ch3.md"
        d3.write_text("# 第三章　再试\n\n他又灌了一盒聚灵膏。\n\n关键引文2号在此。\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            novel_memory.promote_chapter(self.root, c3_card, d3)
        cfg = json.loads((self.root / "memory" / "project.json").read_text(encoding="utf-8"))
        cfg["coined_term_gate"] = "warn"
        (self.root / "memory" / "project.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        novel_memory.promote_chapter(self.root, c3_card, d3)
        self.assertTrue(novel_memory.chapter_path(self.root, 3).exists())

    def test_promote_coined_via_card_new_terms_with_real_explanation(self) -> None:
        draft, card_p = self._prepare_coined_ch2(
            ["他喝下一瓶淬体液，只觉一股暖流散开。", "淬体液专门用来辅助淬体。"],
            extra_new_terms=[{
                "term": "淬体液", "reader_definition": "一种帮助淬体修炼的低级药剂",
                "explanation": {"mode": "same_scene", "chapter": 2, "paragraphs": [3], "quote": "淬体液专门用来辅助淬体。"},
            }],
        )
        novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertTrue(novel_memory.chapter_path(self.root, 2).exists())
        self.assertIn("淬体液", (self.root / "memory" / "terms.jsonl").read_text(encoding="utf-8"))

    def test_draft_cli_auto_detects_coined_without_term_flag(self) -> None:
        self._prepare_coined_ch2(["他喝了一口清水。"])
        draft = self.root / "drafts" / "d19.md"
        draft.write_text("# 第十九章　新物\n\n他摸出一瓶淬体液，又听说这把兵器名叫破空梭。\n", encoding="utf-8")
        def run_cli(*args):
            buf = io.StringIO()
            with mock.patch("sys.argv", ["novel_memory.py", *args]), contextlib.redirect_stdout(buf):
                rc = novel_memory.main()
            return type("R", (), {"returncode": rc, "stdout": buf.getvalue(), "stderr": ""})()

        r1 = run_cli("terms", str(self.root), "--draft", str(draft))
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertIn("淬体液", r1.stdout)
        self.assertIn("破空梭", r1.stdout)
        self.assertIn("自动检出疑似未登记私造新名词", r1.stdout)
        r2 = run_cli("terms", str(self.root), "--draft", str(draft), "--strict-draft")
        self.assertEqual(r2.returncode, 1, r2.stdout)

    def test_validate_full_canon_coined_points_to_first_intro_chapter(self) -> None:
        self._prepare_coined_ch2(["他喝了一口清水。"])
        novel_memory.promote_chapter(self.root, self.root / "drafts" / "card2.json", self.root / "drafts" / "ch2.md")
        # ch2 and ch3 both mention 玄冰晶, neither in setting/terms -> must flag chapter 2 as introducer
        (self.root / "manuscript" / "chapters" / "000002.md").write_text("# 第二章　晶\n\n她掌心凝出玄冰晶。\n", encoding="utf-8")
        (self.root / "manuscript" / "chapters" / "000003.md").write_text("# 第三章　晶\n\n玄冰晶又亮了一下。\n", encoding="utf-8")
        _, warns = novel_memory.validate_project(self.root)
        coined_warns = [w for w in warns if "玄冰晶" in w and "首现引入于第2章" in w]
        self.assertTrue(coined_warns, warns)
        self.assertFalse(any("玄冰晶" in w and "首现引入于第3章" in w for w in warns))

        cfg = json.loads((self.root / "memory" / "project.json").read_text(encoding="utf-8"))
        cfg["coined_term_gate"] = "error_everywhere"
        (self.root / "memory" / "project.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        errs, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any("玄冰晶" in e and "首现引入于第2章" in e for e in errs), errs)

    def test_extractor_suffix_config_and_generic_precision(self) -> None:
        cands = novel_memory.extract_coined_candidates("干粉灭火器喷出白雾，他说听口令，地面碎石乱蹦。")
        self.assertEqual(cands, [])
        # custom suffix for extra weapon category
        cands2 = novel_memory.extract_coined_candidates("他掷出破空梭。", {"coined_term_extra_suffixes": ["梭"]})
        self.assertIn("破空梭", [c["word"] for c in cands2])


class BatchAndDraftCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name) / "novel"
        novel_memory.init_project(self.root)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def make_valid_project(self, count: int = 2) -> list[dict]:
        all_events = []
        for ch in range(1, count + 1):
            text = f"# 第{ch}章　测试标题\n\n第{ch}章正文行。\n\n关键引文{ch}号在此。\n"
            novel_memory.chapter_path(self.root, ch).write_text(text, encoding="utf-8")
            ev = {
                "id": f"EV-{ch:06d}-01", "status": "canon_text", "fact": f"第{ch}章发生关键引文{ch}事件",
                "time_start": None, "time_end": None, "location_id": "LOC-场",
                "participants": ["CH-0001"], "causes": [], "consequences": [],
                "source": {"chapter": ch, "path": f"manuscript/chapters/{ch:06d}.md", "paragraphs": [3, 3], "quote": f"关键引文{ch}号在此。"},
                "tags": ["测试"],
            }
            card = {
                "chapter": ch, "title": f"测试标题{ch}", "status": "canon_text", "summary": f"第{ch}章摘要",
                "pov": "CH-0001", "participants": ["CH-0001"], "events": [ev],
                "state_changes": [], "knowledge_changes": [], "foreshadowing_changes": [], "open_questions": [],
            }
            novel_memory.write_json(self.root / "memory" / "chapter_cards" / f"{ch:06d}.json", card)
            all_events.append(ev)
        (self.root / "memory" / "events.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in all_events), encoding="utf-8"
        )
        novel_memory.write_json(self.root / "memory" / "characters" / "CH-0001.json", {
            "id": "CH-0001", "name": "楚不见", "aliases": [], "status": "canon_text",
            "current_state": {"location": "场内"}, "state_history": [], "last_appearance": count,
            "source_refs": [],
        })
        return all_events

    # ---------------- batch context & unified check-draft tests ----------------

    def _clean_body_paragraphs(self, tag: str = "", n: int = 40) -> list[str]:
        paras = []
        for i in range(n):
            if i % 2 == 0:
                paras.append(f"训练场里众人稳步往前推进，脚下却很扎实，灯光照着白线。林青抬头看了一眼前方开口道：“大家跟上别掉队，先把呼吸稳住再往前走。”")
            else:
                paras.append(f"四周响起整齐的脚步声，场内掌声和欢呼不断。贺岩把外套搭在栏杆上笑着说：“配合比昨天顺多了，再来一轮我也不嫌累。”")
        paras.append("最后一页记录已经写好，剩下的准备工夫却来不及了，他明白前面的路只能靠自己，必须拿下下一场胜利！")
        return paras

    def _clean_draft_file(self, ch: int, cn_title: str, filename: str) -> Path:
        body = self._clean_body_paragraphs(n=40)
        text = f"# {cn_title}\n\n" + "\n\n".join(body) + "\n"
        p = self.root / "drafts" / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_cn_to_int_and_parse_chapter_spec(self) -> None:
        self.assertEqual(novel_memory.cn_to_int("十九"), 19)
        self.assertEqual(novel_memory.cn_to_int("二十一"), 21)
        self.assertEqual(novel_memory.cn_to_int("一百零五"), 105)
        self.assertEqual(novel_memory.cn_to_int("12"), 12)
        self.assertIsNone(novel_memory.cn_to_int("甲"))
        self.assertEqual(novel_memory.parse_chapter_spec("19-21"), [19, 20, 21])
        self.assertEqual(novel_memory.parse_chapter_spec("20,22"), [20, 22])
        with self.assertRaises(ValueError):
            novel_memory.parse_chapter_spec("21-19")

    def test_parse_draft_chapters_multi_and_files(self) -> None:
        p1 = self._clean_draft_file(19, "第十九章　旧星港", "a.md")
        p2 = self._clean_draft_file(20, "第二十章　新赛场", "b.md")
        multi = self.root / "drafts" / "multi.md"
        multi.write_text("> 草稿头部说明不应计入段号\n\n临时说明行\n\n" + p1.read_text(encoding="utf-8") + "\n" + p2.read_text(encoding="utf-8"), encoding="utf-8")
        chs = novel_memory.parse_draft_chapters([multi])
        self.assertEqual([c["chapter"] for c in chs], [19, 20])
        self.assertTrue(chs[0]["lines"][0].startswith("# 第十九章"))
        self.assertEqual(chs[0]["lines"][1].split("第")[0], chs[0]["lines"][1].split("第")[0])
        chs2 = novel_memory.parse_draft_chapters([p2, p1])
        self.assertEqual([c["chapter"] for c in chs2], [19, 20])

    def test_build_context_batch_auto_characters_and_rows(self) -> None:
        self.make_valid_project(3)
        for ch in (19, 20, 21):
            novel_memory.chapter_path(self.root, ch).write_text(f"# 第{ch}章　正文\n\n正文内容{ch}。\n", encoding="utf-8")
            # remove fake canon 19-21 later: instead put outlines for 19-21 without manuscript files
            novel_memory.chapter_path(self.root, ch).unlink()
        novel_memory.chapter_path(self.root, 18).write_text("# 第十八章　前情\n\n上一章结尾留在跑道边。\n", encoding="utf-8")
        # write minimal card 18
        novel_memory.write_json(self.root / "memory" / "chapter_cards" / "000018.json", {"chapter": 18, "pov": "CH-0001", "participants": ["CH-0001"]})
        # outline rows mentioning 沈某 in chapter 20 row
        novel_memory.write_json(self.root / "memory" / "characters" / "CH-0099.json", {
            "id": "CH-0099", "name": "沈某", "aliases": [], "status": "canon_text",
            "current_state": {"location": "调查组"}, "last_appearance": 3,
        })
        op = self.root / "outlines" / "第一卷.md"
        op.parent.mkdir(parents=True, exist_ok=True)
        rows = [
            "# 细纲", "", "| 章 | 暂定章名 | 时间刻度 | 核心事件与兑现 | 伏笔操作 | 章末钩子 | 状态 |", "|---:|---|---|---|---|---|---|",
            "| 18 | 前情 | 9月29日 | 前情 | 无 | 信号 | `canon_text` |",
            "| 19 | 调查 | 9月30日 | 楚不见配合联合调查 | 推 FS-0004 | 公告 | `planned` |",
            "| 20 | 联赛 | 10月5日 | 沈某主持联赛抽签仪式 | 推 FS-0009 | 硬签 | `planned` |",
            "| 21 | 对决 | 10月6日 | 楚不见对战裴照夜 | 推 FS-0006 | 门槛 | `planned` |",
            "| 22 | 极境 | 10月中旬 | 后续细纲行甲 | 无 | 指标 | `planned` |",
            "| 23 | 冲境 | 10月中旬 | 后续细纲行乙 | 无 | 测试 | `planned` |",
            "| 24 | 过线 | 10月中旬 | 后续细纲行丙 | 无 | 红牌 | `planned` |",
            "| 25 | 先行 | 10月中旬 | 后续细纲行丁 | 无 | 交换 | `planned` |",
            "| 26 | 签表 | 10月下旬 | 后续细纲行戊 | 无 | 名单 | `planned` |",
        ]
        op.write_text("\n".join(rows) + "\n", encoding="utf-8")
        pack = novel_memory.build_context(self.root, 19, [], [], batch_end=21, budget=25000)
        self.assertTrue(pack.startswith("# 第19—21章批量基础上下文"))
        self.assertIn("沈某主持联赛抽签仪式", pack)
        self.assertIn("后续细纲行戊", pack)  # lookahead beyond batch end
        # Character mentioned only in ch20 outline auto-added to characters section
        people_sec = pack.split("\n## 相关人物")[1].split("\n## 相关事件")[0]
        self.assertIn("沈某", people_sec)
        self.assertLessEqual(len(pack), 25000 + 1500)
        single = novel_memory.build_context(self.root, 19, [], [])
        self.assertTrue(single.startswith("# 第000019章基础上下文"))

    def test_check_draft_clean_pass_and_files(self) -> None:
        f1 = self._clean_draft_file(19, "第十九章　调查风波", "第19章.md")
        f2 = self._clean_draft_file(20, "第二十章　联合评测", "第20章.md")
        qc_out = self.root / "context" / "auto_qc.md"
        sug_out = self.root / "context" / "sugg.json"
        summary, report = novel_memory.run_check_draft(
            self.root, [f1, f2], write_qc_report=qc_out, suggestions_out=sug_out
        )
        self.assertTrue(summary["ok"], msg=report)
        for r in summary["chapter_results"]:
            self.assertEqual(r["metrics"]["qc_score"], 100)
            self.assertEqual(r["metrics"]["flavor_score"], 100.0)
            self.assertGreaterEqual(r["metrics"]["hook_score"], 9.5)
        self.assertTrue(qc_out.is_file() and "| 章 |" in qc_out.read_text(encoding="utf-8"))
        self.assertTrue(sug_out.is_file())
        self.assertLess(len(report), 2500)

    def test_check_draft_redline_and_coined_detection(self) -> None:
        cfg_p = self.root / "memory" / "project.json"
        cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
        cfg["banned_phrases"] = ["星轨表"]
        cfg["ban_latin_in_body"] = True
        cfg_p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        f1 = self._clean_draft_file(19, "第十九章　红线测试", "bad19.md")
        t = f1.read_text(encoding="utf-8")
        t += "\n他说：“这一句对话的长度明显超过了三十二个汉字的限制，就是要触发脚本的超长对话拦截规则。”\n"
        t += "\n本章他掏出了一瓶名叫淬体液的私造药，又看了一眼星轨表上的A记号。\n"
        f1.write_text(t, encoding="utf-8")
        summary, report = novel_memory.run_check_draft(self.root, [f1])
        self.assertFalse(summary["ok"])
        joined = "\n".join(summary["hard_issues"])
        self.assertIn("星轨表", joined)
        self.assertIn("拉丁字母", joined)
        self.assertIn("淬体液", joined)
        self.assertIn("元话语", joined)

    def test_new_terms_auto_suggestions_pass_real_inspect(self) -> None:
        # Canon ch1 contains 跨星门 (substring false-positive source)
        novel_memory.chapter_path(self.root, 1).write_text(
            "# 第一章　星门史\n\n人族第一座跨星门贯通那一年启用了历法。\n", encoding="utf-8"
        )
        # Draft multi-chapter file: ch2 heading contains 星门, explanation later; ch3 introduces 联评制度, ch4 reuses it
        b2 = self._clean_body_paragraphs("第二", 6)
        ch2_text = "# 第二章　谁动了星门\n\n" + "\n\n".join(b2[:3]) + "\n\n货走的是星门货运中转港。星门就是跨星球运人运货的大型通道闸口。\n\n" + "\n\n".join(b2[3:])
        b3 = self._clean_body_paragraphs("第三", 8)
        b3.insert(4, "这种比赛方式叫作联评制度，多校选手放在一起打积分循环来决定正赛名额。")
        ch3_text = "# 第三章　开赛\n\n" + "\n\n".join(b3)
        b4 = self._clean_body_paragraphs("第四", 10)
        b4.insert(2, "联评制度第二天继续沿用，所有队伍都已经熟悉了规则。")
        ch4_text = "# 第四章　循环\n\n" + "\n\n".join(b4)
        multi = self.root / "drafts" / "ch2-4.md"
        multi.write_text(ch2_text + "\n\n" + ch3_text + "\n\n" + ch4_text + "\n", encoding="utf-8")

        summary, report = novel_memory.run_check_draft(
            self.root, [multi], extra_new_terms=["星门", "联评制度"], min_chars=100
        )
        self.assertTrue(summary["ok"], msg=report)
        r2, r3, r4 = summary["chapter_results"]
        names2 = [x["term"] for x in r2["new_terms"]]
        names3 = [x["term"] for x in r3["new_terms"]]
        names4 = [x["term"] for x in r4["new_terms"]]
        self.assertIn("星门", names2)
        self.assertIn("联评制度", names3)
        self.assertNotIn("联评制度", names4)  # sequential batch: already introduced in draft ch3

        # Materialize chapters 2..4 and merge suggestions into terms.jsonl, run real validator
        for r in (r2, r3, r4):
            chs = {c["chapter"]: c for c in novel_memory.parse_draft_chapters([multi])}
            chd = chs[r["chapter"]]
            novel_memory.chapter_path(self.root, chd["chapter"]).write_text("\n\n".join(chd["lines"]) + "\n", encoding="utf-8")
        tp = self.root / "memory" / "terms.jsonl"
        entries = [json.loads(l) for l in tp.read_text(encoding="utf-8").splitlines() if l.strip()] if tp.exists() else []
        all_sugg = r2["new_terms"] + r3["new_terms"]
        for i, nt in enumerate(all_sugg, 1):
            nt["reader_definition"] = f"关于{nt['term']}的通俗一句话解释。"
            entries.append(dict({"id": f"TERM-{900+i}", "aliases": [], "status": "active", "explain_required": True, "first_appearance": None, "notes": ""}, **nt))
        tp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")
        _, term_errors, _, _ = novel_memory.inspect_terms(self.root, novel_memory.load_config(self.root))
        self.assertEqual(term_errors, [])

    def test_check_draft_cli_strict_exit_code(self) -> None:
        f1 = self._clean_draft_file(5, "第五章　短章", "ch5.md")
        f1.write_text("# 第五章　短章\n\n太短了。\n", encoding="utf-8")
        argv = ["novel_memory.py", "check-draft", str(self.root), "--draft", str(f1), "--strict"]
        with mock.patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
            code = novel_memory.main()
        self.assertEqual(code, 1)
        argv2 = ["novel_memory.py", "build-context", str(self.root), "--chapters", "2-4"]
        with mock.patch("sys.argv", argv2), contextlib.redirect_stdout(io.StringIO()):
            code2 = novel_memory.main()
        self.assertEqual(code2, 0)


class RenToneBanTests(unittest.TestCase):
    def test_ren_ai_tone_banned_and_normal_usage_kept(self) -> None:
        cfg = {}
        bad = ["# 第十九章　测试", "贺山海说：“裴照夜自己也没认！”", "“行，我认了。”", "他认栽了。"]
        issues = novel_memory.draft_redline_issues(bad, cfg, 32)
        self.assertTrue(any("认" in i and "表态腔" in i for i in issues), issues)
        ok = ["# 第十九章　测试", "宫九域道：“上午输给你，我认。”", "模型认出了信号，他也认得那个字，做事很认真。"]
        self.assertEqual(novel_memory.draft_redline_issues(ok, cfg, 32), [])


if __name__ == "__main__":
    unittest.main()
