#!/usr/bin/env python3
"""Integration tests for novel_memory.py using only the standard library."""

from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
