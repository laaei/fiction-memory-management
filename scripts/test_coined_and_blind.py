from __future__ import annotations
from nm_test_support import *

class CoinedTermGateTests(NmTmpBase, unittest.TestCase):

    def _prepare_coined_ch2(self, body_paras: list[str], extra_new_terms=None) -> tuple[Path, Path]:
        novel_memory.init_project(self.root)
        ms1 = self.root / 'manuscript' / 'chapters' / '000001.md'
        ms1.write_text('# 第一章\u3000起点\n\n他喝下一口清水，推开门走到街上。\n', encoding='utf-8')
        novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / '000001.json', {'chapter': 1, 'title': '起点', 'summary': '起点', 'status': 'canon_text', 'participants': [], 'events': [], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []})
        char_dir = self.root / 'memory' / 'characters'
        novel_memory.write_json(char_dir / 'CH-0001.json', {'id': 'CH-0001', 'name': '楚不见', 'aliases': [], 'status': 'alive', 'profile': {}, 'first_appearance': 1, 'last_appearance': 2, 'current_state': {}, 'state_history': [], 'relationships': [], 'knowledge': [], 'unresolved_ties': [], 'source_refs': [{'type': 'canon_text', 'chapter': 1, 'path': 'manuscript/chapters/000001.md'}]})
        draft = self.root / 'drafts' / 'ch2.md'
        body = ['# 第二章\u3000试药'] + body_paras + ['关键引文2号在此。']
        draft.write_text('\n\n'.join(body) + '\n', encoding='utf-8')
        ev2 = {'id': 'EV-000002-01', 'status': 'canon_text', 'fact': '楚不见测试新物', 'participants': ['CH-0001'], 'source': {'chapter': 2, 'path': 'manuscript/chapters/000002.md', 'paragraphs': [len(body)], 'quote': '关键引文2号在此。'}}
        card = {'chapter': 2, 'title': '试药', 'summary': '第二章摘要', 'status': 'canon_text', 'participants': ['CH-0001'], 'events': [ev2], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': [], 'new_terms': extra_new_terms or []}
        card_p = self.root / 'drafts' / 'card2.json'
        novel_memory.write_json(card_p, card)
        return (draft, card_p)

    def test_promote_blocks_unregistered_coined_noun_and_rolls_back(self) -> None:
        draft, card_p = self._prepare_coined_ch2(['他从兜里摸出一瓶淬体液，仰头灌了下去。', '他咂了咂嘴，觉得味道还行。'])
        (self.root / 'memory' / 'world' / '武学.md').write_text('淬体境与淬体剂是基础修炼概念。', encoding='utf-8')
        events_before = (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8')
        terms_before = (self.root / 'memory' / 'terms.jsonl').read_text(encoding='utf-8')
        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_chapter(self.root, card_p, draft)
        msg = str(ctx.exception)
        self.assertIn('淬体液', msg)
        self.assertIn('已回滚', msg)
        self.assertIn('淬体剂', msg)
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())
        self.assertFalse((self.root / 'memory' / 'chapter_cards' / '000002.json').exists())
        self.assertEqual(events_before, (self.root / 'memory' / 'events.jsonl').read_text(encoding='utf-8'))
        self.assertEqual(terms_before, (self.root / 'memory' / 'terms.jsonl').read_text(encoding='utf-8'))

    def test_promote_coined_gate_escape_paths(self) -> None:
        draft, card_p = self._prepare_coined_ch2(['他喝下一瓶淬体液解渴。'])
        pj = self.root / 'memory' / 'project.json'
        cfg = json.loads(pj.read_text(encoding='utf-8'))
        cfg['term_discovery_ignore'] = ['淬体液']
        pj.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
        novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertTrue(novel_memory.chapter_path(self.root, 2).exists())

    def test_promote_coined_gate_allow_flag_and_warn_mode(self) -> None:
        draft, card_p = self._prepare_coined_ch2(['他喝下一瓶淬体液解渴。'])
        novel_memory.promote_chapter(self.root, card_p, draft, allow_coined_terms=['淬体液'])
        self.assertTrue(novel_memory.chapter_path(self.root, 2).exists())
        char_p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        ch = json.loads(char_p.read_text(encoding='utf-8'))
        ch['last_appearance'] = 3
        novel_memory.write_json(char_p, ch)
        c2 = json.loads((self.root / 'memory' / 'chapter_cards' / '000002.json').read_text(encoding='utf-8'))
        c2['chapter'] = 3
        c2['events'][0]['id'] = 'EV-000003-01'
        c2['events'][0]['source']['chapter'] = 3
        c2['events'][0]['source']['path'] = 'manuscript/chapters/000003.md'
        c3_card = self.root / 'drafts' / 'card3.json'
        novel_memory.write_json(c3_card, c2)
        d3 = self.root / 'drafts' / 'ch3.md'
        d3.write_text('# 第三章\u3000再试\n\n他又灌了一盒聚灵膏。\n\n关键引文2号在此。\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            novel_memory.promote_chapter(self.root, c3_card, d3)
        cfg = json.loads((self.root / 'memory' / 'project.json').read_text(encoding='utf-8'))
        cfg['coined_term_gate'] = 'warn'
        (self.root / 'memory' / 'project.json').write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
        novel_memory.promote_chapter(self.root, c3_card, d3)
        self.assertTrue(novel_memory.chapter_path(self.root, 3).exists())

    def test_promote_coined_via_card_new_terms_with_real_explanation(self) -> None:
        draft, card_p = self._prepare_coined_ch2(['他喝下一瓶淬体液，只觉一股暖流散开。', '淬体液专门用来辅助淬体。'], extra_new_terms=[{'term': '淬体液', 'reader_definition': '一种帮助淬体修炼的低级药剂', 'explanation': {'mode': 'same_scene', 'chapter': 2, 'paragraphs': [3], 'quote': '淬体液专门用来辅助淬体。'}}])
        novel_memory.promote_chapter(self.root, card_p, draft)
        self.assertTrue(novel_memory.chapter_path(self.root, 2).exists())
        self.assertIn('淬体液', (self.root / 'memory' / 'terms.jsonl').read_text(encoding='utf-8'))

    def test_draft_cli_auto_detects_coined_without_term_flag(self) -> None:
        self._prepare_coined_ch2(['他喝了一口清水。'])
        draft = self.root / 'drafts' / 'd19.md'
        draft.write_text('# 第十九章\u3000新物\n\n他摸出一瓶淬体液，又听说这把兵器名叫破空梭。\n', encoding='utf-8')

        def run_cli(*args):
            buf = io.StringIO()
            with mock.patch('sys.argv', ['novel_memory.py', *args]), contextlib.redirect_stdout(buf):
                rc = novel_memory.main()
            return type('R', (), {'returncode': rc, 'stdout': buf.getvalue(), 'stderr': ''})()
        r1 = run_cli('terms', str(self.root), '--draft', str(draft))
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertIn('淬体液', r1.stdout)
        self.assertIn('破空梭', r1.stdout)
        self.assertIn('自动检出疑似未登记私造新名词', r1.stdout)
        r2 = run_cli('terms', str(self.root), '--draft', str(draft), '--strict-draft')
        self.assertEqual(r2.returncode, 1, r2.stdout)

    def test_validate_full_canon_coined_points_to_first_intro_chapter(self) -> None:
        self._prepare_coined_ch2(['他喝了一口清水。'])
        novel_memory.promote_chapter(self.root, self.root / 'drafts' / 'card2.json', self.root / 'drafts' / 'ch2.md')
        (self.root / 'manuscript' / 'chapters' / '000002.md').write_text('# 第二章\u3000晶\n\n她掌心凝出玄冰晶。\n', encoding='utf-8')
        (self.root / 'manuscript' / 'chapters' / '000003.md').write_text('# 第三章\u3000晶\n\n玄冰晶又亮了一下。\n', encoding='utf-8')
        _, warns = novel_memory.validate_project(self.root)
        coined_warns = [w for w in warns if '玄冰晶' in w and '首现引入于第2章' in w]
        self.assertTrue(coined_warns, warns)
        self.assertFalse(any(('玄冰晶' in w and '首现引入于第3章' in w for w in warns)))
        cfg = json.loads((self.root / 'memory' / 'project.json').read_text(encoding='utf-8'))
        cfg['coined_term_gate'] = 'error_everywhere'
        (self.root / 'memory' / 'project.json').write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
        errs, _ = novel_memory.validate_project(self.root)
        self.assertTrue(any(('玄冰晶' in e and '首现引入于第2章' in e for e in errs)), errs)

    def test_extractor_suffix_config_and_generic_precision(self) -> None:
        cands = novel_memory.extract_coined_candidates('干粉灭火器喷出白雾，他说听口令，地面碎石乱蹦。')
        self.assertEqual(cands, [])
        cands2 = novel_memory.extract_coined_candidates('他掷出破空梭。', {'coined_term_extra_suffixes': ['梭']})
        self.assertIn('破空梭', [c['word'] for c in cands2])

class RenToneBanTests(unittest.TestCase):

    def test_ren_ai_tone_banned_and_normal_usage_kept(self) -> None:
        cfg = {}
        bad = ['# 第十九章\u3000测试', '贺山海说：“裴照夜自己也没认！”', '“行，我认了。”', '他认栽了。']
        issues = novel_memory.draft_redline_issues(bad, cfg, 32)
        self.assertTrue(any(('认' in i and '表态腔' in i for i in issues)), issues)
        ok = ['# 第十九章\u3000测试', '宫九域道：“上午输给你，我认。”', '模型认出了信号，他也认得那个字，做事很认真。']
        self.assertEqual(novel_memory.draft_redline_issues(ok, cfg, 32), [])

class ReaderBlindAuditTests(NmInitBase, unittest.TestCase):

    def setUp(self) -> None:
        super().setUp()
        for ch in range(1, 6):
            text = f'# 第{ch}章\u3000测试标题{ch}\n\n星历8642731年10月{ch}日，正文发生第{ch}件事。\n\n[CANON_BODY_{ch}]\n'
            novel_memory.chapter_path(self.root, ch).write_text(text, encoding='utf-8')
        (self.root / 'outlines').mkdir(parents=True, exist_ok=True)
        (self.root / 'outlines' / '细纲.md').write_text('第4章细纲：OUTLINE_SECRET_第4章故意黑化', encoding='utf-8')
        (self.root / 'memory' / 'world' / '秘密设定.md').write_text('WORLD_SECRET_未公开世界暗线', encoding='utf-8')
        (self.root / 'memory' / 'terms.jsonl').write_text(json.dumps({'term': '铜符', 'reader_definition': 'TERM_SECRET_DEF_读者还没见过的定义'}, ensure_ascii=False) + '\n', encoding='utf-8')
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps({'id': 'FS-1', 'true_meaning': 'LOOP_SECRET_TRUTH_真正凶手是某某'}, ensure_ascii=False) + '\n', encoding='utf-8')
        (self.root / 'memory' / 'characters' / 'CH-0001.json').write_text(json.dumps({'id': 'CH-0001', 'current_state': {'goal': 'CHAR_SECRET_GOAL_隐藏目的'}}, ensure_ascii=False), encoding='utf-8')
        self.d1 = self.root / 'drafts' / 'ch4.md'
        self.d2 = self.root / 'drafts' / 'ch5.md'
        self.d_other = self.root / 'drafts' / 'ch99.md'
        self.d1.write_text('# 第四章\u3000新章\n\nDRAFT_OK_4 他走进了门。\n', encoding='utf-8')
        self.d2.write_text('# 第五章\u3000下章\n\nDRAFT_OK_5 又出事了。\n', encoding='utf-8')
        self.d_other.write_text('# 第九十九章\u3000远章\n\nOTHER_DRAFT_SECRET_无关草稿情节\n', encoding='utf-8')

    def test_reader_audit_excludes_all_author_only_material(self) -> None:
        info = novel_memory.build_reader_audit_pack(self.root, draft_paths=[self.d2, self.d1], recent_full=2)
        content = info['content']
        self.assertEqual(info['first_chapter'], 4)
        self.assertEqual(info['last_chapter'], 5)
        self.assertIn('DRAFT_OK_4', content)
        self.assertIn('DRAFT_OK_5', content)
        self.assertIn('[CANON_BODY_2]', content)
        self.assertIn('[CANON_BODY_3]', content)
        self.assertIn('星历8642731年10月1日', content)
        self.assertNotIn('[CANON_BODY_4]', content)
        self.assertNotIn('[CANON_BODY_5]', content)
        for secret in ('OUTLINE_SECRET', 'WORLD_SECRET', 'TERM_SECRET_DEF', 'LOOP_SECRET_TRUTH', 'CHAR_SECRET_GOAL', 'OTHER_DRAFT_SECRET'):
            self.assertNotIn(secret, content)
        for wp in info['whitelist_paths']:
            self.assertTrue('manuscript' in wp or wp == str(self.d1.resolve()) or wp == str(self.d2.resolve()), f'whitelist leaked non-reader path: {wp}')
        self.assertIn('每条总字数 ≤180 字', content)
        self.assertIn('绝对硬顶 200 字', content)
        self.assertIn('合并成 1 条', content)

    def test_reader_audit_canon_chapters_mode_and_filter(self) -> None:
        info = novel_memory.build_reader_audit_pack(self.root, chapters_spec='2', recent_full=1)
        self.assertIn('待审：第2章', info['content'])
        self.assertIn('[CANON_BODY_2]', info['content'])
        self.assertNotIn('[CANON_BODY_3]', info['content'])
        info_f = novel_memory.build_reader_audit_pack(self.root, draft_paths=[self.d1, self.d2], chapters_spec='4', recent_full=0)
        self.assertIn('DRAFT_OK_4', info_f['content'])
        self.assertNotIn('DRAFT_OK_5', info_f['content'])
        self.assertNotIn(str(self.d2.resolve()), info_f['whitelist_paths'])

    def test_reader_audit_cli_output_and_errors(self) -> None:
        out_p = self.root / 'context' / 'custom_blind.md'
        argv = ['novel_memory.py', 'reader-audit', str(self.root), '--draft', str(self.d1), '--output', str(out_p), '--json']
        buf = io.StringIO()
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            code = novel_memory.main()
        self.assertEqual(code, 0)
        self.assertTrue(out_p.is_file())
        txt = out_p.read_text(encoding='utf-8')
        self.assertIn('DRAFT_OK_4', txt)
        self.assertNotIn('OUTLINE_SECRET', txt)
        self.assertIn('硬顶200字', buf.getvalue())
        self.assertIn('最多 3 轮', buf.getvalue())
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code2 = novel_memory.main()
        self.assertEqual(code2, 1)
        argv_bad = ['novel_memory.py', 'blind-review', str(self.root)]
        with mock.patch('sys.argv', argv_bad), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code3 = novel_memory.main()
        self.assertEqual(code3, 1)

    def test_blind_timeout_and_dual_agent_prompt_rules(self) -> None:
        info = novel_memory.build_reader_audit_pack(self.root, draft_paths=[self.d1], blind_timeout=180)
        self.assertEqual(info['blind_timeout'], 180)
        self.assertIn('硬时限为 180 秒', info['content'])
        self.assertIn('交报告优先于查证完整性', info['content'])
        info_hi = novel_memory.build_reader_audit_pack(self.root, draft_paths=[self.d1], blind_timeout=999)
        self.assertEqual(info_hi['blind_timeout'], 300)
        info_lo = novel_memory.build_reader_audit_pack(self.root, draft_paths=[self.d1], blind_timeout=10)
        self.assertEqual(info_lo['blind_timeout'], 60)
        out_p = self.root / 'context' / 'timeout_blind.md'
        buf = io.StringIO()
        argv = ['novel_memory.py', 'reader-audit', str(self.root), '--draft', str(self.d1), '--blind-timeout', '240', '--output', str(out_p), '--json', '--force']
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            code = novel_memory.main()
        self.assertEqual(code, 0)
        txt = buf.getvalue()
        self.assertIn('硬时限为 240 秒', txt)
        self.assertIn('两个全新只读子代理', txt)
        self.assertIn('max_turns=12', txt)
        self.assertIn('严禁同轮重派第三个子代理', txt)
        self.assertIn('最多 3 轮', txt)
        self.assertIn('硬顶200字', txt)
        self.assertIn('"blind_timeout": 240', txt)

    def test_reader_audit_recalls_old_rules_and_flags_zero_hit_terms(self) -> None:
        for n in range(1, 31):
            special = ''
            if n == 2:
                special = '青木测灵池的规矩是每月只准开放一次，超次扣除双倍积分，谁也破例不得。'
            elif n == 5:
                special = '玄纹鞘是一种专门用来收纳刀气压制反震的木鞘。'
            body = [f'# 第{n}章\u3000标题{n}', f'星历9000001年1月{n}日，沈青山在第{n}号武馆练拳。']
            if special:
                body.append(special)
            body.append(f'林秋月说：“今天练第{n}组桩功，积分不能乱算。”')
            novel_memory.chapter_path(self.root, n).write_text('\n\n'.join(body) + '\n', encoding='utf-8')
        (self.root / 'memory' / 'summaries').mkdir(parents=True, exist_ok=True)
        (self.root / 'memory' / 'summaries' / '0001-0010.md').write_text('SUMMARY_SECRET_后台摘要', encoding='utf-8')
        draft = self.root / 'drafts' / 'ch31.md'
        draft.write_text('# 第31章\u3000再临\n\n楚不见走进青木测灵池，又摸了摸玄纹鞘，随后掏出一瓶紫霄淬脉液。', encoding='utf-8')
        info = novel_memory.build_reader_audit_pack(self.root, draft_paths=[draft], recent_full=2, budget=30000)
        text = info['content']
        self.assertLessEqual(info['chars'], 30000)
        self.assertIn('每月只准开放一次', text)
        self.assertIn('超次扣除双倍积分', text)
        self.assertIn('玄纹鞘是一种专门用来收纳刀气压制反震的木鞘', text)
        self.assertIn('紫霄淬脉液', info['zero_hit_candidates'])
        self.assertNotIn('SUMMARY_SECRET', text)
        self.assertNotIn('TERM_SECRET_DEF', text)

    def test_reader_audit_budget_cap_scale_and_cli_budget(self) -> None:
        for n in range(1, 101):
            paras = [f'# 第{n}章\u3000试炼{n}']
            for j in range(1, 15):
                paras.append(f'韩铁山说：“赤焰刀诀与寒星剑谱第{j}式，规则积分净胜不得违背医嘱配额。”')
            novel_memory.chapter_path(self.root, n).write_text('\n\n'.join(paras) + '\n', encoding='utf-8')
        draft = self.root / 'drafts' / 'ch101.md'
        draft.write_text('# 第101章\u3000终试\n\n韩铁山再演赤焰刀诀与寒星剑谱，玄冥淬骨丹和九霄雷纹符也登场。', encoding='utf-8')
        p_small = novel_memory.build_reader_audit_pack(self.root, draft_paths=[draft], recent_full=2, budget=12000)
        p_big = novel_memory.build_reader_audit_pack(self.root, draft_paths=[draft], recent_full=2, budget=22000)
        self.assertLessEqual(p_small['chars'], 12000)
        self.assertLessEqual(p_big['chars'], 22000)
        self.assertIn('韩铁山', p_small['content'])
        self.assertIn('第101章', p_small['content'])
        with self.assertRaises(ValueError):
            novel_memory.build_reader_audit_pack(self.root, draft_paths=[draft], recent_full=2, budget=500)
        out_p = self.root / 'context' / 'budget_blind.md'
        buf = io.StringIO()
        argv = ['novel_memory.py', 'reader-audit', str(self.root), '--draft', str(draft), '--budget', '12000', '--output', str(out_p), '--json']
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            code = novel_memory.main()
        self.assertEqual(code, 0, buf.getvalue())
        self.assertLessEqual(len(out_p.read_text(encoding='utf-8')), 12000)
        self.assertIn('按包内报告格式节', buf.getvalue())
        self.assertNotIn('按包内第五节格式', buf.getvalue())
