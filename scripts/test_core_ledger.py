from __future__ import annotations
from nm_test_support import *

class CoreLedgerTests(NmCoreFixtures, unittest.TestCase):

    def test_init_is_non_destructive(self) -> None:
        config_path = self.root / 'memory' / 'project.json'
        original = config_path.read_text(encoding='utf-8')
        novel_memory.init_project(self.root)
        self.assertEqual(original, config_path.read_text(encoding='utf-8'))
        self.assertTrue((self.root / 'memory' / 'templates' / 'chapter_card.json').is_file())

    def test_validate_and_build_context(self) -> None:
        self.write_sample_chapter()
        event = self.sample_event('这半块铜符你收好，别让他知道。')
        card = {'chapter': 1, 'title': '渡口', 'status': 'canon_text', 'summary': '周庚在渡口交出铜符。', 'pov': ['CH-0001'], 'participants': ['CH-0001'], 'events': [event], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []}
        novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / '000001.json', card)
        (self.root / 'memory' / 'events.jsonl').write_text(json.dumps(event, ensure_ascii=False) + '\n', encoding='utf-8')
        character = {'id': 'CH-0001', 'name': '林遥', 'aliases': ['阿遥'], 'status': 'canon_text', 'current_state': {}, 'source_refs': ['EV-000001-01']}
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0001.json', character)
        loop = {'id': 'FS-0001', 'type': 'mystery', 'status': 'open', 'fact_status': 'canon_text', 'surface_meaning': '铜符的来历不明', 'related_entities': ['CH-0001'], 'setup_event_ids': ['EV-000001-01'], 'due_start': 1, 'due_end': 3}
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors)
        context = novel_memory.build_context(self.root, 2, ['CH-0001'], ['铜符'])
        self.assertIn('EV-000001-01', context)
        self.assertIn('CH-0001', context)
        self.assertIn('FS-0001', context)
        self.assertIn('雨落渡口', context)

    def test_validate_rejects_unsupported_quote(self) -> None:
        self.write_sample_chapter()
        event = self.sample_event('一句正文里不存在的话')
        card = {'chapter': 1, 'summary': '测试章节', 'participants': [], 'events': [event]}
        novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / '000001.json', card)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('引文未在' in error for error in errors)))

    def test_strict_valid_baseline_passes(self) -> None:
        self.make_valid_project(2)
        errors, warnings = novel_memory.validate_project(self.root)
        self.assertEqual([], errors)
        self.assertEqual([], warnings)

    def test_rejects_card_global_event_divergence(self) -> None:
        events = self.make_valid_project(1)
        card_p = self.root / 'memory' / 'chapter_cards' / '000001.json'
        card = json.loads(card_p.read_text(encoding='utf-8'))
        card['events'][0]['fact'] = '被改成另一件事'
        novel_memory.write_json(card_p, card)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('不一致' in e for e in errors)), errors)
        self.write_events_lines([])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('未同步写入 events.jsonl' in e for e in errors)), errors)

    def test_rejects_global_event_missing_from_card(self) -> None:
        events = self.make_valid_project(1)
        extra = dict(events[0])
        extra['id'] = 'EV-000001-99'
        self.write_events_lines(events + [extra])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('未写入该章章节卡' in e for e in errors)), errors)

    def test_rejects_quote_outside_stated_paragraph_range(self) -> None:
        events = self.make_valid_project(1)
        bad_src = dict(events[0]['source'])
        bad_src['paragraphs'] = [2, 2]
        events[0]['source'] = bad_src
        self.write_events_lines(events)
        card_p = self.root / 'memory' / 'chapter_cards' / '000001.json'
        card = json.loads(card_p.read_text(encoding='utf-8'))
        card['events'][0]['source'] = bad_src
        novel_memory.write_json(card_p, card)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('不在 source.paragraphs' in e for e in errors)), errors)

    def test_rejects_broken_foreign_keys(self) -> None:
        self.make_valid_project(1)
        card_p = self.root / 'memory' / 'chapter_cards' / '000001.json'
        card = json.loads(card_p.read_text(encoding='utf-8'))
        card['knowledge_changes'] = [{'character_id': 'CH-0001', 'about_event_id': 'EV-999999-99', 'belief': 'knows'}]
        novel_memory.write_json(card_p, card)
        loops = [{'id': 'FS-0001', 'status': 'open', 'development_event_ids': ['EV-888888-88'], 'setup_event_ids': []}]
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text('\n'.join((json.dumps(l, ensure_ascii=False) for l in loops)) + '\n', encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('EV-999999-99' in e for e in errors)), errors)
        self.assertTrue(any(('EV-888888-88' in e for e in errors)), errors)

    def test_rejects_stale_last_appearance_and_open_loop_with_payoff(self) -> None:
        self.make_valid_project(2)
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        char = json.loads(char_p.read_text(encoding='utf-8'))
        char['last_appearance'] = 1
        novel_memory.write_json(char_p, char)
        loop = {'id': 'FS-0001', 'status': 'open', 'setup_event_ids': ['EV-000001-01'], 'development_event_ids': [], 'payoff_event_id': 'EV-000001-01'}
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('last_appearance=1' in e for e in errors)), errors)
        self.assertTrue(any(('状态冲突' in e for e in errors)), errors)

    def test_snapshot_pending_loop_time_aware(self) -> None:
        self.make_valid_project(2)
        loop = {'id': 'FS-0001', 'status': 'resolved', 'setup_event_ids': ['EV-000001-01'], 'development_event_ids': [], 'payoff_event_id': 'EV-000002-01'}
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        novel_memory.write_json(self.root / 'memory' / 'state' / '000001.json', {'chapter': 1, 'pending_loops': ['FS-0001']})
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        novel_memory.write_json(self.root / 'memory' / 'state' / '000002.json', {'chapter': 2, 'pending_loops': ['FS-0001']})
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('000002.json' in e and 'FS-0001' in e for e in errors)), errors)

    def test_outline_status_sync_checked(self) -> None:
        self.make_valid_project(2)
        odir = self.root / 'outlines'
        odir.mkdir(exist_ok=True)
        op = odir / '细纲.md'
        op.write_text('| 章 | 名 | 状态 |\n|---|---|---|\n| 1 | A | `canon_text` |\n| 2 | B | `canon_text` |\n| 3 | C | `planned` |\n', encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        op.write_text(op.read_text(encoding='utf-8').replace('| 2 | B | `canon_text` |', '| 2 | B | `draft` |'), encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('细纲状态未同步' in e or '状态仍为 draft' in e for e in errors)), errors)
        op.write_text(op.read_text(encoding='utf-8').replace('| 3 | C | `planned` |', '| 3 | C | `canon_text` |'), encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('正史正文文件不存在' in e for e in errors)), errors)

    def test_truth_status_and_context_label(self) -> None:
        self.make_valid_project(1)
        loop = {'id': 'FS-0001', 'status': 'open', 'setup_event_ids': ['EV-000001-01'], 'development_event_ids': [], 'due_start': 1, 'due_end': 5, 'surface_meaning': '谜面', 'true_meaning': '这是未证实的猜测'}
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        ctx = novel_memory.build_context(self.root, 2, ['CH-0001'], ['谜面'])
        self.assertIn('拟定真相/推测', ctx)
        loop['truth_status'] = 'bogus'
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('无效 truth_status' in e for e in errors)), errors)

    def test_build_context_recency_and_compact_characters_and_pov(self) -> None:
        self.make_valid_project(18)
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        char = json.loads(char_p.read_text(encoding='utf-8'))
        char['state_history'] = [{'chapter': i, 'value': f'marker_hist_{i:02d}', 'source_event_ids': []} for i in range(1, 21)]
        novel_memory.write_json(char_p, char)
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0099.json', {'id': 'CH-0099', 'name': '路人甲', 'aliases': ['楚'], 'current_state': {}, 'last_appearance': 18})
        card18_p = self.root / 'memory' / 'chapter_cards' / '000018.json'
        card18 = json.loads(card18_p.read_text(encoding='utf-8'))
        card18['pov'] = '楚不见'
        novel_memory.write_json(card18_p, card18)
        ctx = novel_memory.build_context(self.root, 19, [], [])
        people_sec = ctx.split('## 相关人物')[1].split('## 相关事件')[0]
        self.assertIn('### CH-0001 楚不见', people_sec)
        self.assertNotIn('### CH-0099 路人甲', people_sec)
        char_sec = people_sec.split('### CH-0001 楚不见')[1]
        self.assertIn('marker_hist_20', char_sec)
        self.assertNotIn('marker_hist_05', char_sec)
        ev_sec = ctx.split('## 相关事件')[1].split('## 活跃伏笔')[0]
        self.assertIn('EV-000018-01', ev_sec)
        self.assertIn('EV-000017-01', ev_sec)
