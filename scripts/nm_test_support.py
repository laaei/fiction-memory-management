from __future__ import annotations
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import novel_memory

class NmTmpBase:

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.temp_dir = self.tmp
        self.root = Path(self.tmp.name) / 'novel'

    def tearDown(self) -> None:
        self.tmp.cleanup()

class NmInitBase(NmTmpBase):

    def setUp(self) -> None:
        super().setUp()
        novel_memory.init_project(self.root)

class NmCoreFixtures(NmInitBase):

    def write_sample_chapter(self) -> None:
        chapter = '雨落渡口。\n周庚说：“这半块铜符你收好，别让他知道。”\n'
        novel_memory.chapter_path(self.root, 1).write_text(chapter, encoding='utf-8')

    def sample_event(self, quote: str) -> dict:
        return {'id': 'EV-000001-01', 'status': 'canon_text', 'fact': '周庚把铜符交给林遥', 'time_start': None, 'time_end': None, 'location_id': 'LOC-渡口', 'participants': ['CH-0001'], 'causes': [], 'consequences': [], 'source': {'chapter': 1, 'path': 'manuscript/chapters/000001.md', 'paragraphs': [2], 'quote': quote}, 'tags': ['铜符']}

    def make_valid_project(self, count: int=2) -> list[dict]:
        """Build internally consistent chapters 1..count, cards, events, character."""
        all_events = []
        for ch in range(1, count + 1):
            text = f'# 第{ch}章\u3000测试标题\n\n本章第{ch}行正文。\n\n关键引文{ch}号在此。\n'
            novel_memory.chapter_path(self.root, ch).write_text(text, encoding='utf-8')
            ev = {'id': f'EV-{ch:06d}-01', 'status': 'canon_text', 'fact': f'第{ch}章发生关键引文{ch}事件', 'time_start': None, 'time_end': None, 'location_id': 'LOC-场', 'participants': ['CH-0001'], 'causes': [], 'consequences': [], 'source': {'chapter': ch, 'path': f'manuscript/chapters/{ch:06d}.md', 'paragraphs': [3, 3], 'quote': f'关键引文{ch}号在此。'}, 'tags': ['测试']}
            card = {'chapter': ch, 'title': f'测试标题{ch}', 'status': 'canon_text', 'summary': f'第{ch}章摘要', 'pov': 'CH-0001', 'participants': ['CH-0001'], 'events': [ev], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []}
            novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / f'{ch:06d}.json', card)
            all_events.append(ev)
        (self.root / 'memory' / 'events.jsonl').write_text(''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in all_events)), encoding='utf-8')
        ch_last = count
        char = {'id': 'CH-0001', 'name': '楚不见', 'aliases': ['不见'], 'status': 'canon_text', 'current_state': {'location': '场内'}, 'state_history': [{'chapter': ch_last, 'value': 'ok', 'source_event_ids': [f'EV-{ch_last:06d}-01']}], 'last_appearance': ch_last, 'source_refs': [{'type': 'canon_text', 'chapter': ch_last, 'path': f'manuscript/chapters/{ch_last:06d}.md'}]}
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0001.json', char)
        return all_events

    def read_events_lines(self) -> list[dict]:
        p = self.root / 'memory' / 'events.jsonl'
        return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

    def write_events_lines(self, events: list[dict]) -> None:
        (self.root / 'memory' / 'events.jsonl').write_text(''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in events)), encoding='utf-8')

    def write_terms(self, entries: list[dict]) -> None:
        (self.root / 'memory' / 'terms.jsonl').write_text(''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in entries)), encoding='utf-8')

    def read_terms(self) -> list[dict]:
        p = self.root / 'memory' / 'terms.jsonl'
        return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

    def make_term(self, term: str='星元', **kw) -> dict:
        base = {'id': kw.pop('id', 'TERM-0001'), 'term': term, 'aliases': kw.pop('aliases', []), 'category': '力量体系', 'status': 'active', 'explain_required': kw.pop('explain_required', True), 'reader_definition': kw.pop('reader_definition', '驱动星赐或星图消耗的能量，可修炼恢复。'), 'exclude_patterns': kw.pop('exclude_patterns', [])}
        base.update(kw)
        return base

    def _prepare_ch2_for_promote(self) -> tuple[Path, Path]:
        self.make_valid_project(1)
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        char = json.loads(char_p.read_text(encoding='utf-8'))
        char['last_appearance'] = 2
        char['source_refs'].append({'type': 'canon_text', 'chapter': 2, 'path': 'manuscript/chapters/000002.md'})
        novel_memory.write_json(char_p, char)
        draft = self.root / 'drafts' / 'ch2.md'
        draft.write_text('# 第二章\u3000测试标题\n\n暗星力在掌心炸开。\n\n暗星力，是人族从星核里提炼的特种能量。\n\n关键引文2号在此。\n', encoding='utf-8')
        ev2 = {'id': 'EV-000002-01', 'status': 'canon_text', 'fact': '楚不见打出暗星力', 'participants': ['CH-0001'], 'source': {'chapter': 2, 'path': 'manuscript/chapters/000002.md', 'paragraphs': [4], 'quote': '关键引文2号在此。'}}
        return (draft, ev2)

    def _make_big_context_project(self) -> None:
        self.make_valid_project(8)
        lines = ['# 第八章\u3000早期标记START_OF_CH8'] + [f'第{i}段普通战斗描写，刀光剑影连绵不绝。' for i in range(120)] + ['结尾标记TAIL_OF_CH8'] + ['最后一行收束。']
        novel_memory.chapter_path(self.root, 8).write_text('\n\n'.join(lines) + '\n', encoding='utf-8')
        world_text = '# 世界设定\n\n## 无关历法源流\n' + '历史长河源远流长。' * 120 + '\n\n## 联赛资格硬规则\n' + '联赛资格积分不可校内赛互认，联赛资格违规则取消。' * 20 + '\n\n## 次要补遗\n' + '杂项细节。' * 100 + '\n'
        (self.root / 'memory' / 'world' / 'zz_赛事规则.md').write_text(world_text, encoding='utf-8')
        (self.root / 'memory' / 'world' / 'aa_杂项.md').write_text('# 杂项\n\n## 杂项细则\n' + '无关紧要描写。' * 200 + '\n', encoding='utf-8')
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        ch = json.loads(char_p.read_text(encoding='utf-8'))
        ch['current_state'] = {'location': '位置标记LOC_XYZ', 'injury': '右肩伤'}
        ch['state_history'] = [{'chapter': i, 'value': f'历史细节值-{i}-' + '甲' * 60, 'source_event_ids': []} for i in range(1, 21)]
        ch['knowledge'] = [{'about_event_id': f'EV-000001-01', 'fact': f'认知长句-{i}-' + '乙' * 70} for i in range(12)]
        novel_memory.write_json(char_p, ch)
        for i in range(2, 10):
            cid = f'CH-{i:04d}'
            novel_memory.write_json(self.root / 'memory' / 'characters' / f'{cid}.json', {'id': cid, 'name': f'配角{i}号', 'status': 'canon_text', 'current_state': {'location': f'位置{i}号', 'injury': '无伤' + '注' * 30}, 'relationships': [{'target': 'CH-0001', 'relation': '同学' + '甲' * 60} for _ in range(5)], 'state_history': [{'chapter': 8, 'value': '历史' + '丙' * 80, 'source_event_ids': []} for _ in range(8)], 'last_appearance': 8})
        evs = self.read_events_lines()
        ev8 = [e for e in evs if e['id'] == 'EV-000008-01'][0]
        card8_p = self.root / 'memory' / 'chapter_cards' / '000008.json'
        card8 = json.loads(card8_p.read_text(encoding='utf-8'))
        new_evs = []
        for k in range(40):
            e = dict(ev8)
            e['id'] = f'EV-000008-{k + 10:02d}'
            e['fact'] = f'联赛资格争夺中的第{k}次交锋记录，涉及关键动作细节与位置变化。' + '详' * 40
            e['participants'] = ['CH-0001']
            new_evs.append(e)
        card8['events'] = card8['events'] + new_evs
        card8['participants'] = ['CH-0001'] + [f'CH-{i:04d}' for i in range(2, 10)]
        novel_memory.write_json(card8_p, card8)
        evs.extend(new_evs)
        self.write_events_lines(evs)

