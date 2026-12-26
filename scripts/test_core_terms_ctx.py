from __future__ import annotations
from nm_test_support import *

class CoreTermsCtxTests(NmCoreFixtures, unittest.TestCase):

    def test_term_deferred_and_delayed_payoff_rules(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n神秘的星元在石板上发光。\n', encoding='utf-8')
        self.write_terms([self.make_term(explanation={'mode': 'deferred', 'author_approved': False, 'explain_by_chapter': 2})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('author_approved: true' in e for e in errors)), errors)
        self.write_terms([self.make_term(explanation={'mode': 'deferred', 'author_approved': True, 'explain_by_chapter': 2})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)
        novel_memory.chapter_path(self.root, 2).write_text('# 第二章\u3000B\n\n过渡。\n', encoding='utf-8')
        novel_memory.chapter_path(self.root, 3).write_text('# 第三章\u3000C\n\n过渡。\n', encoding='utf-8')
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('延后解释期限' in e for e in errors)), errors)
        novel_memory.chapter_path(self.root, 2).write_text('# 第二章\u3000B\n\n后来大家才知道星元是一种驱动星图的能量。\n', encoding='utf-8')
        self.write_terms([self.make_term(explanation={'mode': 'delayed_payoff', 'author_approved': True, 'chapter': 2, 'paragraphs': [2], 'quote': '星元是一种驱动星图的能量'})])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_autofill_only_fills_first_appearance_never_explanation(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n星元在掌心亮起。\n', encoding='utf-8')
        self.write_terms([self.make_term()])
        changed, _ = novel_memory.autofill_first_appearance(self.root)
        self.assertEqual(1, changed)
        entry = self.read_terms()[0]
        self.assertEqual(1, entry['first_appearance']['chapter'])
        self.assertIsNone(entry.get('explanation'))
        _, term_errors, _, _ = novel_memory.inspect_terms(self.root, novel_memory.load_config(self.root))
        self.assertTrue(term_errors)

    def test_unregistered_world_candidate_warning_and_strict_flag(self) -> None:
        (self.root / 'memory' / 'world' / '设定.md').write_text('**暗星力**是星核能源。', encoding='utf-8')
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n暗星力在掌心凝聚。\n', encoding='utf-8')
        errors, warnings = novel_memory.validate_project(self.root)
        self.assertFalse(any(('暗星力' in e for e in errors)), errors)
        self.assertTrue(any(('暗星力' in w for w in warnings)), warnings)
        cfg_p = self.root / 'memory' / 'project.json'
        cfg = json.loads(cfg_p.read_text(encoding='utf-8'))
        cfg['term_candidates_as_errors'] = True
        novel_memory.write_json(cfg_p, cfg)
        errors, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('暗星力' in e for e in errors)), errors)

    def test_promote_new_terms_enforced_and_atomic_rollback(self) -> None:
        draft, ev2 = self._prepare_ch2_for_promote()
        card_p = self.root / 'drafts' / 'card2.json'

        def make_card(new_terms):
            return {'chapter': 2, 'title': '测试标题', 'summary': '第二章摘要', 'participants': ['CH-0001'], 'events': [ev2], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': [], 'new_terms': new_terms}
        novel_memory.write_json(card_p, make_card(['暗星力']))
        with self.assertRaises(ValueError) as ctx1:
            novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertIn('未在 memory/terms.jsonl 登记', str(ctx1.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        before_terms = (self.root / 'memory' / 'terms.jsonl').read_text(encoding='utf-8')
        bad_card = make_card([{'term': '暗星力', 'reader_definition': '星核能量', 'explanation': {'mode': 'same_scene', 'chapter': 2, 'paragraphs': [3], 'quote': '不存在的假解释引文一句话'}}])
        novel_memory.write_json(card_p, bad_card)
        with self.assertRaises(ValueError) as ctx2:
            novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertIn('回滚', str(ctx2.exception))
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertEqual(before_terms, (self.root / 'memory' / 'terms.jsonl').read_text(encoding='utf-8'))
        good_card = make_card([{'term': '暗星力', 'reader_definition': '人族从星核提炼的特种能量', 'explanation': {'mode': 'same_scene', 'chapter': 2, 'paragraphs': [3], 'quote': '暗星力，是人族从星核里提炼的特种能量。'}}])
        novel_memory.write_json(card_p, good_card)
        novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertTrue(novel_memory.chapter_path(self.root, 2).is_file())
        self.assertEqual('暗星力', self.read_terms()[0]['term'])
        errors, _ = novel_memory.validate_project(self.root)
        self.assertEqual([], errors, errors)

    def test_check_draft_terms_windows_and_cues(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n普通训练开始。\n', encoding='utf-8')
        self.write_terms([self.make_term('星元')])
        d1 = self.root / 'drafts' / 'd1.md'
        d1.write_text('# 第十九章\u3000A\n\n他催动星元向前。\n\n未登记新词甲在风里转动，跑道很长。\n', encoding='utf-8')
        out1 = novel_memory.check_draft_terms(self.root, d1, ['未登记新词甲'], 19)
        self.assertIn('【本草稿首现于正文】「星元」', out1)
        self.assertIn('【高风险】', out1)
        self.assertIn('【本草稿首现于正文】「未登记新词甲」', out1)
        d2 = self.root / 'drafts' / 'd2.md'
        d2.write_text('# 第十九章\u3000A\n\n他催动星元向前。\n\n星元是一种驱动星赐的能量，耗尽就会头晕脱力。\n', encoding='utf-8')
        out2 = novel_memory.check_draft_terms(self.root, d2, [], 19)
        self.assertIn('疑似解释句式', out2)
        self.assertNotIn('【高风险】', out2)
        d3 = self.root / 'drafts' / 'd3.md'
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n星赐仪式结束。\n', encoding='utf-8')
        self.write_terms([self.make_term('星赐', explanation={'mode': 'same_scene', 'chapter': 1, 'paragraphs': [2], 'quote': '星赐仪式结束后人群散去'})])
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n星赐仪式结束后人群散去。\n', encoding='utf-8')
        d3.write_text('# 第十九章\u3000A\n\n又是星赐觉醒季。\n', encoding='utf-8')
        out3 = novel_memory.check_draft_terms(self.root, d3, [], 19)
        self.assertIn('[正史已首现] 「星赐」', out3)

    def test_world_candidate_filters_person_names_titles_and_custom_stopwords(self) -> None:
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0001.json', {'id': 'CH-0001', 'name': '楚不见', 'aliases': ['楚哥']})
        (self.root / 'memory' / 'world' / '设定.md').write_text('**楚不见**与**楚哥**提到**沈医生**、**老校工**，以及**星元**和**不会**。\n', encoding='utf-8')
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n楚不见、楚哥、沈医生、老校工都说星元不会少。\n', encoding='utf-8')
        cands = novel_memory.extract_world_term_candidates(self.root, ['老校工'])
        self.assertIn('星元', cands)
        for bad in ('楚不见', '楚哥', '沈医生', '老校工', '不会'):
            self.assertNotIn(bad, cands)

    def test_world_candidate_ignores_meta_labels_and_bold_sentences(self) -> None:
        self.make_valid_project(3)
        (self.root / 'memory' / 'world' / '杂项.md').write_text(
            '**正史锚点**：旧记录。**不加千分位逗号**。**学校为何有活体**？**什么是武技与品级（正文统一口径）**。\n'
            '**武道高中（武高）不传授正式武技**只教基本功。**联赛名次只能提供复试加分**。\n'
            '真正候选有**星核境**与**星元淬炼舱（专用器械）**。\n',
            encoding='utf-8',
        )
        cands = novel_memory.extract_world_term_candidates(self.root)
        self.assertIn('星核境', cands)
        self.assertIn('星元淬炼舱', cands)
        for bad in ('正史锚点', '不加千分位逗号', '学校为何有活体', '什么是武技与品级', '武道高中', '联赛名次只能提供'):
            self.assertNotIn(bad, cands)

    def test_build_context_and_terms_cli(self) -> None:
        import contextlib
        import io
        from unittest import mock
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000A\n\n普通训练。\n', encoding='utf-8')
        self.write_terms([self.make_term('星元', intro_plan_chapter=2)])
        ctx = novel_memory.build_context(self.root, 2, [], ['星元'])
        self.assertIn('术语与名词首现解释', ctx)
        self.assertIn('驱动星赐或星图消耗的能量', ctx)
        buf = io.StringIO()
        with mock.patch('sys.argv', ['novel_memory.py', 'terms', str(self.root), '--json']), contextlib.redirect_stdout(buf):
            rc = novel_memory.main()
        self.assertEqual(0, rc)
        data = json.loads(buf.getvalue())
        self.assertEqual('unintroduced', data['terms'][0]['status_label'])
        novel_memory.chapter_path(self.root, 2).write_text('# 第二章\u3000B\n\n星元消耗很大。\n', encoding='utf-8')
        with mock.patch('sys.argv', ['novel_memory.py', 'terms', str(self.root)]), contextlib.redirect_stdout(io.StringIO()):
            rc2 = novel_memory.main()
        self.assertEqual(1, rc2)

    def test_context_budget_hard_cap_and_json_never_mangled(self) -> None:
        self._make_big_context_project()
        ctx = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'], budget=14000)
        self.assertLessEqual(len(ctx), 14000, f'context len {len(ctx)} exceeded budget 14000')
        for line in ctx.splitlines():
            s = line.strip()
            candidate = s[2:] if s.startswith('- {') else s if s.startswith('{') else None
            if candidate is not None:
                json.loads(candidate)
        self.assertIn('current_state', ctx)
        self.assertIn('位置标记LOC_XYZ', ctx)

    def test_context_full_and_granular_flags_restore_raw_data(self) -> None:
        self._make_big_context_project()
        lean = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'], recent_full=0)
        full = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'], full=True)
        self.assertGreater(len(full), len(lean) * 2)
        self.assertNotIn('START_OF_CH8', lean)
        self.assertIn('TAIL_OF_CH8', lean)
        default_ctx = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'])
        self.assertIn('START_OF_CH8', default_ctx)
        self.assertIn('START_OF_CH8', full)
        self.assertIn('杂项细节。杂项细节', full)
        self.assertIn('详' * 40, full)
        only_recent = novel_memory.build_context(self.root, 9, [], [], full_recent=True, budget=0)
        self.assertIn('START_OF_CH8', only_recent)
        self.assertNotIn('杂项细节。杂项细节', only_recent)
        only_world = novel_memory.build_context(self.root, 9, [], [], full_world=True, budget=0, recent_full=0)
        self.assertIn('杂项细节。杂项细节', only_world)
        self.assertNotIn('START_OF_CH8', only_world)
        only_ev = novel_memory.build_context(self.root, 9, [], [], full_events=True, budget=0, max_events=5, recent_full=0)
        self.assertIn('{\n  "id":', only_ev)

    def test_context_world_global_score_beats_alphabetical_order(self) -> None:
        self.make_valid_project(2)
        (self.root / 'memory' / 'world' / 'zz_联赛规则.md').write_text('# 规则\n\n## 联赛资格专章\n' + '联赛资格与联合评测积分规则详解。' * 15 + '\n', encoding='utf-8')
        (self.root / 'memory' / 'world' / 'aa_前置长文.md').write_text('# 前置\n\n## 无关宏观背景\n' + '宏大历史叙事与背景介绍。' * 80 + '\n', encoding='utf-8')
        cfg = novel_memory.load_config(self.root)
        cfg['max_world_total_chars'] = 900
        cfg['world_section_budget_chars'] = 600
        novel_memory.write_json(self.root / 'memory' / 'project.json', cfg)
        ctx = novel_memory.build_context(self.root, 2, [], ['联合评测'])
        wsec = ctx.split('## 世界规则')[1].split('## 术语与名词首现解释')[0]
        self.assertIn('zz_联赛规则.md', wsec.split('其余世界设定')[0])
        self.assertNotIn('宏大历史叙事与背景介绍', wsec)

    def test_context_cli_budget_flags_and_stats(self) -> None:
        import contextlib
        import io
        from unittest import mock
        self._make_big_context_project()
        out_p = self.root / 'context' / 'out_ctx.md'
        buf = io.StringIO()
        argv = ['novel_memory.py', 'build-context', str(self.root), '--chapter', '9', '--character', 'CH-0001', '--keyword', '联赛资格', '--budget', '13000', '--max-events', '10', '--max-loops', '5', '--output', str(out_p), '--force', '--stats']
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            rc = novel_memory.main()
        self.assertEqual(0, rc)
        text = out_p.read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 13000)
        self.assertIn('估算约', buf.getvalue())
        self.assertIn('字符 |', buf.getvalue())

    def test_init_default_config_has_budget_settings(self) -> None:
        cfg = json.loads((self.root / 'memory' / 'project.json').read_text(encoding='utf-8'))
        self.assertIn('max_context_chars', cfg)
        self.assertGreater(cfg['max_context_chars'], 0)
        self.assertIn('recent_tail_chars', cfg)
