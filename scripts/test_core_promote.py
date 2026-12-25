from __future__ import annotations
from nm_test_support import *

class CorePromoteTests(NmCoreFixtures, unittest.TestCase):

    def test_build_context_auto_loads_world_and_outline_lookahead(self) -> None:
        self.make_valid_project(1)
        (self.root / 'memory' / 'world' / '规则.md').write_text('世界铁律暗号WXYZ', encoding='utf-8')
        odir = self.root / 'outlines'
        odir.mkdir(exist_ok=True)
        rows = ['| 章 | 名 | 内容 | 状态 |', '|---|---|---|---|']
        for n in range(1, 26):
            st = '`canon_text`' if n == 1 else '`planned`'
            rows.append(f'| {n} | 第{n}章 | 标记词ROW{n} | {st} |')
        (odir / '细纲.md').write_text('\n'.join(rows) + '\n', encoding='utf-8')
        ctx = novel_memory.build_context(self.root, 2, ['CH-0001'], [])
        self.assertIn('世界铁律暗号WXYZ', ctx)
        outline_sec = ctx.split('## 本章与后续细纲衔接')[1].split('## 分层摘要')[0]
        self.assertIn('标记词ROW1', outline_sec)
        self.assertIn('标记词ROW2', outline_sec)
        self.assertIn('标记词ROW7', outline_sec)
        self.assertNotIn('标记词ROW8', outline_sec)
        self.assertNotIn('标记词ROW20', outline_sec)

    def test_source_excerpts_prioritize_recent_chapters(self) -> None:
        for ch in range(1, 10):
            novel_memory.chapter_path(self.root, ch).write_text(f'第{ch}章含铜符字眼\n', encoding='utf-8')
        ex = novel_memory.source_excerpts(self.root, 10, ['铜符'], 2)
        self.assertEqual(2, len(ex))
        self.assertIn('000009.md', ex[0][0])
        self.assertIn('000008.md', ex[1][0])

    def test_promote_success_and_rollback(self) -> None:
        self.make_valid_project(1)
        odir = self.root / 'outlines'
        odir.mkdir(exist_ok=True)
        op = odir / '细纲.md'
        op.write_text('| 章 | 名 | 状态 |\n|---|---|---|\n| 1 | A | `canon_text` |\n| 2 | B | `draft` |\n', encoding='utf-8')
        draft_file = self.root / 'drafts' / 'ch2.md'
        draft_file.write_text('# 第二章\u3000测试标题\n\n新章第二行。\n\n关键引文2号在此。\n', encoding='utf-8')
        ev2 = {'id': 'EV-000002-01', 'status': 'canon_text', 'fact': '第2章新事件', 'participants': ['CH-0001'], 'source': {'chapter': 2, 'path': 'manuscript/chapters/000002.md', 'paragraphs': [3, 3], 'quote': '关键引文2号在此。'}}
        card2 = {'chapter': 2, 'title': '测试标题', 'summary': '第二章摘要', 'participants': ['CH-0001'], 'events': [ev2], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []}
        card_p = self.root / 'drafts' / 'card2.json'
        novel_memory.write_json(card_p, card2)
        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_chapter(self.root, card_p, draft_file, update_outline=True)
        self.assertIn('回滚', str(ctx.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertFalse((self.root / 'memory' / 'chapter_cards' / '000002.json').exists())
        self.assertEqual(1, len(self.read_events_lines()))
        self.assertIn('| 2 | B | `draft` |', op.read_text(encoding='utf-8'))
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        char = json.loads(char_p.read_text(encoding='utf-8'))
        char['last_appearance'] = 2
        char['source_refs'].append({'type': 'canon_text', 'chapter': 2, 'path': 'manuscript/chapters/000002.md'})
        novel_memory.write_json(char_p, char)
        msgs = novel_memory.promote_chapter(self.root, card_p, draft_file, update_outline=True)
        self.assertTrue(any(('事务式入账第 2 章' in m for m in msgs)))
        self.assertTrue(novel_memory.chapter_path(self.root, 2).is_file())
        self.assertEqual(2, len(self.read_events_lines()))
        self.assertIn('| 2 | B | `canon_text` |', op.read_text(encoding='utf-8'))
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        novel_memory.promote_chapter(self.root, card_p, draft_file, update_outline=True)
        self.assertEqual(2, len(self.read_events_lines()))

    def test_promote_rejects_multi_chapter_file_without_touching_canon(self) -> None:
        self.make_valid_project(1)
        draft_file = self.root / 'drafts' / 'batch.md'
        draft_file.write_text('# 第二章\u3000A\n\n正文甲。\n\n# 第三章\u3000B\n\n正文乙。\n', encoding='utf-8')
        before = (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8')
        with self.assertRaises(ValueError):
            novel_memory.promote_chapter(self.root, self.root / 'memory' / 'chapter_cards' / '000001.json', draft_file)
        self.assertEqual(before, (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8'))

    def test_audit_reports_overdue_loop_and_old_context_cache(self) -> None:
        self.make_valid_project(3)
        loop = {'id': 'FS-0001', 'status': 'open', 'setup_event_ids': ['EV-000001-01'], 'development_event_ids': [], 'due_start': 1, 'due_end': 2}
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        (self.root / 'context' / '第2章_基础上下文.md').write_text('旧缓存', encoding='utf-8')
        errors, warnings, advisories = novel_memory.audit_project(self.root)
        self.assertEqual([], errors, errors)
        joined = '\n'.join(advisories)
        self.assertIn('due_end=2', joined)
        self.assertIn('第2章_基础上下文.md', joined)

    def test_init_creates_terms_ledger_and_template(self) -> None:
        self.assertTrue((self.root / 'memory' / 'terms.jsonl').is_file())
        self.assertEqual([], self.read_terms())
        tpl = json.loads((self.root / 'memory' / 'templates' / 'term.json').read_text(encoding='utf-8'))
        self.assertIn('reader_definition', tpl)
        self.assertIn('explanation', tpl)

    def test_term_valid_inline_explanation_passes(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000测试\n\n星元在掌心亮起微光。\n\n星元，是星赐者驱动星图消耗的能量。\n', encoding='utf-8')
        t = self.make_term(first_appearance={'chapter': 1, 'paragraphs': [2], 'quote': '星元'}, explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [3], 'quote': '星元，是星赐者驱动星图消耗的能量。'})
        self.write_terms([t])
        errors, warnings = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        self.assertEqual([], [w for w in warnings if '术语' in w or '候选词' in w])

    def test_term_unexplained_first_appearance_is_error(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000测试\n\n星元在掌心亮起微光。\n', encoding='utf-8')
        self.write_terms([self.make_term()])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('未登记 explanation' in e for e in errors)), errors)

    def test_term_cross_chapter_explanation_rejected_for_same_scene(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n星元在掌心亮起微光。\n', encoding='utf-8')
        novel_memory.chapter_path(self.root, 2).write_text('# 第二章\u3000B\n\n花晓晴解释星元是一种能量，驱动星图全靠它。\n', encoding='utf-8')
        t = self.make_term(explanation={'mode': 'same_scene', 'chapter': 2, 'paragraphs': [2], 'quote': '星元是一种能量，驱动星图全靠它。'})
        self.write_terms([t])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('与首现章第1章不一致' in e for e in errors)), errors)

    def test_term_explanation_lag_window_enforced(self) -> None:
        cfg_p = self.root / 'memory' / 'project.json'
        cfg = json.loads(cfg_p.read_text(encoding='utf-8'))
        cfg['term_explanation_max_lag_paragraphs'] = 3
        novel_memory.write_json(cfg_p, cfg)
        body = ['# 第一章\u3000A', '星元在掌心亮起微光。'] + [f'无关过渡第{i}句。' for i in range(4)] + ['这里终于解释星元是能量。']
        novel_memory.chapter_path(self.root, 1).write_text('\n\n'.join(body) + '\n', encoding='utf-8')
        t = self.make_term(explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [7], 'quote': '这里终于解释星元是能量。'})
        self.write_terms([t])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('超出首现就近范围' in e for e in errors)), errors)

    def test_term_short_quote_wrong_range_and_unrelated_window_rejected(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n星元在掌心亮起。\n\n无关描写天气很好阳光温暖。\n', encoding='utf-8')
        t1 = self.make_term(explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [2], 'quote': '星元'})
        self.write_terms([t1])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('至少 8 字' in e for e in errors)), errors)
        t2 = self.make_term(explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [2], 'quote': '无关描写天气很好阳光温暖。'})
        self.write_terms([t2])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('不在 source.paragraphs 标注的段落' in e for e in errors)), errors)
        t3 = self.make_term(explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [3], 'quote': '无关描写天气很好阳光温暖。'})
        self.write_terms([t3])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('未出现「星元」' in e for e in errors)), errors)

    def test_term_recorded_first_appearance_must_match_truth(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n星元在掌心亮起。\n', encoding='utf-8')
        novel_memory.chapter_path(self.root, 2).write_text('# 第二章\u3000B\n\n星元，是星赐者驱动星图消耗的能量。\n', encoding='utf-8')
        t = self.make_term(first_appearance={'chapter': 2, 'paragraphs': [2], 'quote': '星元'}, explanation={'mode': 'same_scene', 'chapter': 2, 'paragraphs': [2], 'quote': '星元，是星赐者驱动星图消耗的能量。'})
        self.write_terms([t])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('与正史真实首现不符' in e for e in errors)), errors)

    def test_term_exclude_patterns_and_aliases(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n他拼命突破限制，试图打破限制。\n', encoding='utf-8')
        novel_memory.chapter_path(self.root, 2).write_text('# 第二章\u3000B\n\n破限，是冲击身体极限阈值的练法。\n', encoding='utf-8')
        self.write_terms([self.make_term('破限', explanation={'mode': 'same_scene', 'chapter': 2, 'paragraphs': [2], 'quote': '破限，是冲击身体极限阈值的练法。'})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('与首现章第1章不一致' in e for e in errors)), errors)
        self.write_terms([self.make_term('破限', exclude_patterns=['突破限制', '打破限制'], explanation={'mode': 'same_scene', 'chapter': 2, 'paragraphs': [2], 'quote': '破限，是冲击身体极限阈值的练法。'})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        novel_memory.chapter_path(self.root, 3).write_text('# 第三章\u3000C\n\n青衡联合评测名单贴出。\n', encoding='utf-8')
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n联合评测海报贴出。\n', encoding='utf-8')
        ta = self.make_term('青衡联合评测', id='TERM-0002', aliases=['联合评测'], reader_definition='多校参加的联赛资格积分赛。', first_appearance={'chapter': 1, 'paragraphs': [2], 'quote': '联合评测'}, explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [2], 'quote': '联合评测海报贴出，多校同台。'})
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n联合评测海报贴出，多校同台。\n', encoding='utf-8')
        self.write_terms([ta])
        reports, term_errors, _, _ = novel_memory.inspect_terms(self.root, novel_memory.load_config(self.root))
        self.assertEqual([], term_errors, term_errors)
        self.assertEqual(1, reports[0]['first']['chapter'])
        self.assertEqual('联合评测', reports[0]['first']['matched_word'])
