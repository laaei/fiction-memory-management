from __future__ import annotations
from nm_test_support import *

class LifecycleTests(NmCoreFixtures, unittest.TestCase):

    def _promote_ch2(self, card_extra: dict, ev_extra: dict | None=None):
        draft = self.root / 'drafts' / 'ch2.md'
        draft.parent.mkdir(exist_ok=True)
        draft.write_text('# 第二章\u3000测试\n\n新章第二行。\n\n关键引文2号在此。\n', encoding='utf-8')
        ev2 = {'id': 'EV-000002-01', 'status': 'canon_text', 'fact': '第2章新事件铜符转移', 'participants': ['CH-0001'],
               'source': {'chapter': 2, 'path': 'manuscript/chapters/000002.md', 'paragraphs': [3, 3], 'quote': '关键引文2号在此。'}}
        if ev_extra:
            ev2.update(ev_extra)
        card = {'chapter': 2, 'title': '测试', 'summary': '第二章摘要：铜符易主。', 'participants': ['CH-0001'], 'events': [ev2],
                'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []}
        card.update(card_extra)
        card_p = self.root / 'drafts' / 'card2.json'
        novel_memory.write_json(card_p, card)
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        ch = json.loads(char_p.read_text(encoding='utf-8'))
        ch['last_appearance'] = 2
        novel_memory.write_json(char_p, ch)
        return card_p, draft

    def test_event_lifecycle_field_validation(self) -> None:
        self.make_valid_project(1)
        evs = self.read_events_lines()
        evs[0]['durability'] = 'forever'
        evs[0]['currency'] = 'stale'
        self.write_events_lines(evs)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any('durability' in e for e in errors), errors)
        self.assertTrue(any('currency' in e for e in errors), errors)

    def test_promote_supersedes_marks_old_and_keeps_ids(self) -> None:
        self.make_valid_project(1)
        before_card1 = (self.root / 'memory' / 'chapter_cards' / '000001.json').read_text(encoding='utf-8')
        card_p, draft = self._promote_ch2({'supersedes': []}, ev_extra={'supersedes': ['EV-000001-01']})
        novel_memory.promote_chapter(self.root, card_p, draft)
        after = {e['id']: e for e in self.read_events_lines()}
        self.assertIn('EV-000001-01', after)
        self.assertEqual('superseded', after['EV-000001-01']['currency'])
        self.assertEqual(['EV-000002-01'], after['EV-000001-01']['superseded_by'])
        self.assertEqual('第1章发生关键引文1事件', after['EV-000001-01']['fact'])
        self.assertEqual(before_card1, (self.root / 'memory' / 'chapter_cards' / '000001.json').read_text(encoding='utf-8'))
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def _promote_ch2(self, card_extra: dict, ev_extra: dict | None=None):
        draft = self.root / 'drafts' / 'ch2.md'
        draft.parent.mkdir(exist_ok=True)
        draft.write_text('# 第二章\u3000测试\n\n新章第二行。\n\n关键引文2号在此。\n', encoding='utf-8')
        ev2 = {'id': 'EV-000002-01', 'status': 'canon_text', 'fact': '第2章新事件铜符转移', 'participants': ['CH-0001'],
               'source': {'chapter': 2, 'path': 'manuscript/chapters/000002.md', 'paragraphs': [3, 3], 'quote': '关键引文2号在此。'}}
        if ev_extra:
            ev2.update(ev_extra)
        card = {'chapter': 2, 'title': '测试', 'summary': '第二章摘要：铜符易主。', 'participants': ['CH-0001'], 'events': [ev2],
                'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []}
        card.update(card_extra)
        card_p = self.root / 'drafts' / 'card2.json'
        novel_memory.write_json(card_p, card)
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        ch = json.loads(char_p.read_text(encoding='utf-8'))
        ch['last_appearance'] = 2
        novel_memory.write_json(char_p, ch)
        return card_p, draft

    def test_promote_writes_lifecycle_defaults_and_keeps_explicit(self) -> None:
        self.make_valid_project(1)
        card_p, draft = self._promote_ch2({'supersedes': []}, ev_extra={'durability': 'episodic'})
        novel_memory.promote_chapter(self.root, card_p, draft)
        evs = {e['id']: e for e in self.read_events_lines()}
        self.assertEqual('episodic', evs['EV-000002-01']['durability'])
        self.assertEqual('current', evs['EV-000002-01']['currency'])
        self.assertEqual([], evs['EV-000002-01']['supersedes'])
        card2 = json.loads((self.root / 'memory' / 'chapter_cards' / '000002.json').read_text(encoding='utf-8'))
        self.assertEqual('episodic', card2['events'][0]['durability'])
        self.assertEqual('current', card2['events'][0]['currency'])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_promote_supersedes_marks_old_and_keeps_ids(self) -> None:
        self.make_valid_project(1)
        before_card1 = (self.root / 'memory' / 'chapter_cards' / '000001.json').read_text(encoding='utf-8')
        card_p, draft = self._promote_ch2({'supersedes': []}, ev_extra={'supersedes': ['EV-000001-01']})
        novel_memory.promote_chapter(self.root, card_p, draft)
        after = {e['id']: e for e in self.read_events_lines()}
        self.assertIn('EV-000001-01', after)
        self.assertEqual('superseded', after['EV-000001-01']['currency'])
        self.assertEqual(['EV-000002-01'], after['EV-000001-01']['superseded_by'])
        self.assertEqual('第1章发生关键引文1事件', after['EV-000001-01']['fact'])
        self.assertEqual('persistent', after['EV-000001-01']['durability'])
        self.assertEqual([], after['EV-000001-01']['supersedes'])
        self.assertEqual('persistent', after['EV-000002-01']['durability'])
        self.assertEqual('current', after['EV-000002-01']['currency'])
        self.assertEqual(['EV-000001-01'], after['EV-000002-01']['supersedes'])
        self.assertEqual(before_card1, (self.root / 'memory' / 'chapter_cards' / '000001.json').read_text(encoding='utf-8'))
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_backfill_lifecycle_is_default_and_idempotent(self) -> None:
        from novel_mem.lifecycle_report import backfill_lifecycle
        events = self.make_valid_project(3)
        (self.root / 'memory' / 'events.jsonl').write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in events), encoding='utf-8')
        msgs = backfill_lifecycle(self.root, annotate={'EV-000002-01': {'durability': 'episodic'}, 'EV-000003-01': {'currency': 'closed'}})
        self.assertTrue(any('3 条补写' in m for m in msgs), msgs)
        after = {e['id']: e for e in self.read_events_lines()}
        self.assertEqual('episodic', after['EV-000002-01']['durability'])
        self.assertEqual('closed', after['EV-000003-01']['currency'])
        self.assertEqual('persistent', after['EV-000001-01']['durability'])
        self.assertEqual([], after['EV-000001-01']['supersedes'])
        self.assertEqual('第1章发生关键引文1事件', after['EV-000001-01']['fact'])
        card2 = json.loads((self.root / 'memory' / 'chapter_cards' / '000002.json').read_text(encoding='utf-8'))
        self.assertEqual('episodic', card2['events'][0]['durability'])
        self.assertEqual([], card2['events'][0]['supersedes'])
        msgs2 = backfill_lifecycle(self.root)
        self.assertTrue(any('0 条补写' in m for m in msgs2), msgs2)
        before = (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8')
        backfill_lifecycle(self.root)
        self.assertEqual(before, (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8'))
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_backfill_lifecycle_supersedes_and_errors(self) -> None:
        from novel_mem.lifecycle_report import backfill_lifecycle
        events = self.make_valid_project(3)
        (self.root / 'memory' / 'events.jsonl').write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in events), encoding='utf-8')
        backfill_lifecycle(self.root, annotate={'EV-000003-01': {'supersedes': ['EV-000001-01']}})
        after = {e['id']: e for e in self.read_events_lines()}
        self.assertEqual('superseded', after['EV-000001-01']['currency'])
        self.assertEqual(['EV-000003-01'], after['EV-000001-01']['superseded_by'])
        self.assertEqual(['EV-000001-01'], after['EV-000003-01']['supersedes'])
        self.assertEqual('persistent', after['EV-000003-01']['durability'])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        with self.assertRaises(ValueError):
            backfill_lifecycle(self.root, annotate={'EV-999999-99': {'durability': 'episodic'}}, dry_run=True)

    def test_audit_advisories_flag_missing_lifecycle(self) -> None:
        events = self.make_valid_project(2)
        (self.root / 'memory' / 'events.jsonl').write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in events), encoding='utf-8')
        _, _, advisories = novel_memory.audit_project(self.root)
        self.assertFalse(any('整章缺 durability' in a for a in advisories), advisories)
        evs = self.read_events_lines()
        evs[0]['currency'] = 'closed'
        self.write_events_lines(evs)
        _, _, advisories = novel_memory.audit_project(self.root)
        self.assertTrue(any('currency=closed/superseded' in a for a in advisories), advisories)

    def test_cli_maintain_backfill_flags(self) -> None:
        self.make_valid_project(2)
        evs = self.read_events_lines()
        (self.root / 'memory' / 'events.jsonl').write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in evs), encoding='utf-8')
        annotate_p = self.root / 'drafts' / 'annotate.json'
        annotate_p.parent.mkdir(exist_ok=True)
        annotate_p.write_text(json.dumps({'EV-000002-01': {'durability': 'episodic'}}), encoding='utf-8')
        ns = novel_memory.build_parser().parse_args(['maintain', str(self.root), '--annotate', str(annotate_p), '--annotate-chapter', '2'])
        self.assertEqual('maintain', ns.command)
        self.assertEqual([2], ns.annotate_chapter)
        from novel_mem.cli import _cmd_maintain
        self.assertEqual(0, _cmd_maintain(ns))
        after = {e['id']: e for e in self.read_events_lines()}
        self.assertEqual('episodic', after['EV-000002-01']['durability'])
        self.assertNotIn('durability', after['EV-000001-01'])

    def test_promote_supersedes_missing_rolls_back_nothing(self) -> None:
        self.make_valid_project(1)
        before_ev = (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8')
        card_p, draft = self._promote_ch2({}, ev_extra={'supersedes': ['EV-999999-99']})
        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertIn('不存在的事件ID', str(ctx.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertEqual(before_ev, (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8'))

    def test_context_filters_episodic_superseded_and_recalls_by_ref(self) -> None:
        events = self.make_valid_project(3)
        events[1]['durability'] = 'episodic'
        events[1]['fact'] = '假内扣诱兽侧摔单章动作流水'
        events[2]['currency'] = 'superseded'
        events[2]['fact'] = '旧积分排名快照已被覆盖'
        dup = dict(events[0])
        events.append(dup)
        self.write_events_lines(events)
        ctx = novel_memory.build_context(self.root, 4, ['CH-0001'], ['铜符', '假内扣'])
        ev_sec = ctx.split('## 相关事件')[1].split('## 活跃伏笔')[0]
        self.assertIn('EV-000001-01', ev_sec)
        self.assertNotIn('EV-000002-01', ev_sec)
        self.assertNotIn('EV-000003-01', ev_sec)
        ctx_ref = novel_memory.build_context(self.root, 4, [], ['第2章', '第3章'])
        ev_ref = ctx_ref.split('## 相关事件')[1].split('## 活跃伏笔')[0]
        self.assertIn('EV-000002-01', ev_ref)
        self.assertIn('EV-000003-01', ev_ref)
        ctx_id = novel_memory.build_context(self.root, 4, [], ['EV-000003-01'])
        self.assertIn('旧积分排名快照已被覆盖', ctx_id)
        ctx_dup = novel_memory.build_context(self.root, 4, ['CH-0001'], [])
        self.assertEqual(1, ctx_dup.count('- EV-000001-01（'))

    def test_maintain_cold_storage_merges_and_idempotent(self) -> None:
        novel_memory.init_project(self.root)
        ch = {'id': 'CH-0001', 'name': '楚不见', 'status': 'canon_text', 'current_state': {'k': 30}, 'last_appearance': 40,
              'state_history': [{'chapter': i, 'value': f'状态{i}', 'source_event_ids': []} for i in range(1, 31)],
              'knowledge': [{'chapter': i, 'fact': f'认知{i}'} for i in range(1, 26)],
              'source_refs': [{'type': 'canon_text', 'chapter': i, 'path': f'manuscript/chapters/{i:06d}.md'} for i in range(1, 41)]}
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0001.json', ch)
        dry_msgs = novel_memory.maintain_project(self.root, keep=10, keep_refs=15, dry_run=True)
        self.assertTrue(any('dry-run' in m for m in dry_msgs))
        self.assertFalse((self.root / 'memory' / 'character_history' / 'CH-0001.json').exists())
        novel_memory.maintain_project(self.root, keep=10, keep_refs=15)
        main_after = json.loads((self.root / 'memory' / 'characters' / 'CH-0001.json').read_text(encoding='utf-8'))
        cold_p = self.root / 'memory' / 'character_history' / 'CH-0001.json'
        cold_after = json.loads(cold_p.read_text(encoding='utf-8'))
        self.assertEqual(10, len(main_after['state_history']))
        self.assertEqual(20, len(cold_after['state_history']))
        self.assertEqual(30, len(main_after['state_history']) + len(cold_after['state_history']))
        self.assertEqual(15, len(main_after['source_refs']))
        self.assertEqual(40, len(main_after['source_refs']) + len(cold_after['source_refs']))
        msgs2 = novel_memory.maintain_project(self.root, keep=10, keep_refs=15)
        self.assertTrue(any('0 个发生超窗外置' in m for m in msgs2))
        self.assertEqual(cold_after, json.loads(cold_p.read_text(encoding='utf-8')))
        cold_after['state_history'][0]['source_event_ids'] = ['EV-999999-99']
        novel_memory.write_json(cold_p, cold_after)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any('EV-999999-99' in e for e in errors), errors)
        novel_memory.write_json(self.root / 'memory' / 'character_history' / 'CH-9999.json', {'character_id': 'CH-9999'})
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any('CH-9999' in e for e in errors), errors)

    def test_context_people_merge_cold_only_in_full_history(self) -> None:
        self.make_valid_project(1)
        ch_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        ch = json.loads(ch_p.read_text(encoding='utf-8'))
        ch['state_history'] = [{'chapter': i, 'value': f'普通状态{i}', 'source_event_ids': []} for i in range(2, 12)]
        ch['last_appearance'] = 1
        ch['last_appearance'] = 11
        novel_memory.write_json(ch_p, ch)
        novel_memory.maintain_project(self.root, keep=4)
        ctx_compact = novel_memory.build_context(self.root, 2, ['CH-0001'], [], full_character_history=False)
        self.assertIn('普通状态11', ctx_compact)
        self.assertNotIn('普通状态2', ctx_compact)
        ctx_full = novel_memory.build_context(self.root, 2, ['CH-0001'], [], full_character_history=True, budget=0)
        self.assertIn('普通状态2', ctx_full)

    def test_hygiene_warnings_and_summary_nav(self) -> None:
        self.make_valid_project(12)
        ch_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        ch = json.loads(ch_p.read_text(encoding='utf-8'))
        ch['unresolved_ties'] = [f'未结牵挂{i}' for i in range(10)]
        novel_memory.write_json(ch_p, ch)
        loops = [{'id': 'FS-0001', 'status': 'open', 'notes': '长' * 350}]
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in loops), encoding='utf-8')
        _, warnings = novel_memory.validate_project(self.root)
        self.assertTrue(any('unresolved_ties 共 10 条' in w for w in warnings), warnings)
        self.assertTrue(any('notes 长达' in w for w in warnings), warnings)
        sdir = self.root / 'memory' / 'summaries'
        (sdir / '000001-000010.md').write_text('# 1-10摘要\n- 铜符入主角手\n', encoding='utf-8')
        (sdir / '000011-000020.md').write_text('# 11-20摘要\n- 渡口大战\n', encoding='utf-8')
        ctx = novel_memory.build_context(self.root, 13, ['CH-0001'], [], budget=0)
        sec = ctx.split('## 分层摘要')[1].split('## 最近定稿正文')[0]
        self.assertIn('000011-000020.md', sec)
        self.assertIn('000001-000010', sec)
        self.assertIn('000011-000020*', sec)
