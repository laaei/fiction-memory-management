from __future__ import annotations
from nm_test_support import *

class BatchAndDraftCheckTests(NmInitBase, unittest.TestCase):

    def make_valid_project(self, count: int=2) -> list[dict]:
        all_events = []
        for ch in range(1, count + 1):
            text = f'# 第{ch}章\u3000测试标题\n\n第{ch}章正文行。\n\n关键引文{ch}号在此。\n'
            novel_memory.chapter_path(self.root, ch).write_text(text, encoding='utf-8')
            ev = {'id': f'EV-{ch:06d}-01', 'status': 'canon_text', 'fact': f'第{ch}章发生关键引文{ch}事件', 'time_start': None, 'time_end': None, 'location_id': 'LOC-场', 'participants': ['CH-0001'], 'causes': [], 'consequences': [], 'source': {'chapter': ch, 'path': f'manuscript/chapters/{ch:06d}.md', 'paragraphs': [3, 3], 'quote': f'关键引文{ch}号在此。'}, 'tags': ['测试']}
            card = {'chapter': ch, 'title': f'测试标题{ch}', 'status': 'canon_text', 'summary': f'第{ch}章摘要', 'pov': 'CH-0001', 'participants': ['CH-0001'], 'events': [ev], 'state_changes': [], 'knowledge_changes': [], 'foreshadowing_changes': [], 'open_questions': []}
            novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / f'{ch:06d}.json', card)
            all_events.append(ev)
        (self.root / 'memory' / 'events.jsonl').write_text(''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in all_events)), encoding='utf-8')
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0001.json', {'id': 'CH-0001', 'name': '楚不见', 'aliases': [], 'status': 'canon_text', 'current_state': {'location': '场内'}, 'state_history': [], 'last_appearance': count, 'source_refs': []})
        return all_events

    def _clean_body_paragraphs(self, tag: str='', n: int=40) -> list[str]:
        paras = []
        for i in range(n):
            if i % 2 == 0:
                paras.append(f'训练场第{i + 1}区里众人稳步往前推进，脚下却很扎实，灯光照着白线。林青抬头望向第{i + 1}处标线开口道：“大家跟上别掉队，先把呼吸稳住再往前走。”')
            else:
                paras.append(f'四周第{i + 1}排看台响起整齐的脚步声，场内掌声和欢呼不断。贺岩把外套搭在第{i + 1}号栏杆上笑着说：“配合比昨天顺多了，再来一轮我也不嫌累。”')
        paras.append('最后一页记录已经写好，剩下的准备工夫却来不及了，他明白前面的路只能靠自己，必须拿下下一场胜利！')
        return paras

    def _clean_draft_file(self, ch: int, cn_title: str, filename: str) -> Path:
        body = self._clean_body_paragraphs(n=40)
        text = f'# {cn_title}\n\n' + '\n\n'.join(body) + '\n'
        p = self.root / 'drafts' / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
        return p

    def test_cn_to_int_and_parse_chapter_spec(self) -> None:
        self.assertEqual(novel_memory.cn_to_int('十九'), 19)
        self.assertEqual(novel_memory.cn_to_int('二十一'), 21)
        self.assertEqual(novel_memory.cn_to_int('一百零五'), 105)
        self.assertEqual(novel_memory.cn_to_int('12'), 12)
        self.assertIsNone(novel_memory.cn_to_int('甲'))
        self.assertEqual(novel_memory.parse_chapter_spec('19-21'), [19, 20, 21])
        self.assertEqual(novel_memory.parse_chapter_spec('20,22'), [20, 22])
        with self.assertRaises(ValueError):
            novel_memory.parse_chapter_spec('21-19')

    def test_parse_draft_chapters_multi_and_files(self) -> None:
        p1 = self._clean_draft_file(19, '第十九章\u3000旧星港', 'a.md')
        p2 = self._clean_draft_file(20, '第二十章\u3000新赛场', 'b.md')
        multi = self.root / 'drafts' / 'multi.md'
        multi.write_text('> 草稿头部说明不应计入段号\n\n临时说明行\n\n' + p1.read_text(encoding='utf-8') + '\n' + p2.read_text(encoding='utf-8'), encoding='utf-8')
        chs = novel_memory.parse_draft_chapters([multi])
        self.assertEqual([c['chapter'] for c in chs], [19, 20])
        self.assertTrue(chs[0]['lines'][0].startswith('# 第十九章'))
        self.assertEqual(chs[0]['lines'][1].split('第')[0], chs[0]['lines'][1].split('第')[0])
        chs2 = novel_memory.parse_draft_chapters([p2, p1])
        self.assertEqual([c['chapter'] for c in chs2], [19, 20])

    def test_build_context_batch_auto_characters_and_rows(self) -> None:
        self.make_valid_project(3)
        for ch in (19, 20, 21):
            novel_memory.chapter_path(self.root, ch).write_text(f'# 第{ch}章\u3000正文\n\n正文内容{ch}。\n', encoding='utf-8')
            novel_memory.chapter_path(self.root, ch).unlink()
        novel_memory.chapter_path(self.root, 18).write_text('# 第十八章\u3000前情\n\n上一章结尾留在跑道边。\n', encoding='utf-8')
        novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / '000018.json', {'chapter': 18, 'pov': 'CH-0001', 'participants': ['CH-0001']})
        novel_memory.write_json(self.root / 'memory' / 'characters' / 'CH-0099.json', {'id': 'CH-0099', 'name': '沈某', 'aliases': [], 'status': 'canon_text', 'current_state': {'location': '调查组'}, 'last_appearance': 3})
        op = self.root / 'outlines' / '第一卷.md'
        op.parent.mkdir(parents=True, exist_ok=True)
        rows = ['# 细纲', '', '| 章 | 暂定章名 | 时间刻度 | 核心事件与兑现 | 伏笔操作 | 章末钩子 | 状态 |', '|---:|---|---|---|---|---|---|', '| 18 | 前情 | 9月29日 | 前情 | 无 | 信号 | `canon_text` |', '| 19 | 调查 | 9月30日 | 楚不见配合联合调查 | 推 FS-0004 | 公告 | `planned` |', '| 20 | 联赛 | 10月5日 | 沈某主持联赛抽签仪式 | 推 FS-0009 | 硬签 | `planned` |', '| 21 | 对决 | 10月6日 | 楚不见对战裴照夜 | 推 FS-0006 | 门槛 | `planned` |', '| 22 | 极境 | 10月中旬 | 后续细纲行甲 | 无 | 指标 | `planned` |', '| 23 | 冲境 | 10月中旬 | 后续细纲行乙 | 无 | 测试 | `planned` |', '| 24 | 过线 | 10月中旬 | 后续细纲行丙 | 无 | 红牌 | `planned` |', '| 25 | 先行 | 10月中旬 | 后续细纲行丁 | 无 | 交换 | `planned` |', '| 26 | 签表 | 10月下旬 | 后续细纲行戊 | 无 | 名单 | `planned` |']
        op.write_text('\n'.join(rows) + '\n', encoding='utf-8')
        pack = novel_memory.build_context(self.root, 19, [], [], batch_end=21, budget=25000)
        self.assertTrue(pack.startswith('# 第19—21章批量基础上下文'))
        self.assertIn('沈某主持联赛抽签仪式', pack)
        self.assertIn('后续细纲行戊', pack)
        people_sec = pack.split('\n## 相关人物')[1].split('\n## 相关事件')[0]
        self.assertIn('沈某', people_sec)
        self.assertLessEqual(len(pack), 25000 + 1500)
        single = novel_memory.build_context(self.root, 19, [], [])
        self.assertTrue(single.startswith('# 第000019章基础上下文'))

    def test_check_draft_clean_pass_and_files(self) -> None:
        f1 = self._clean_draft_file(19, '第十九章\u3000调查风波', '第19章.md')
        f2 = self._clean_draft_file(20, '第二十章\u3000联合评测', '第20章.md')
        qc_out = self.root / 'context' / 'auto_qc.md'
        sug_out = self.root / 'context' / 'sugg.json'
        summary, report = novel_memory.run_check_draft(self.root, [f1, f2], write_qc_report=qc_out, suggestions_out=sug_out)
        self.assertTrue(summary['ok'], msg=report)
        for r in summary['chapter_results']:
            self.assertEqual(r['metrics']['qc_score'], 100)
            self.assertEqual(r['metrics']['flavor_score'], 100.0)
            self.assertGreaterEqual(r['metrics']['hook_score'], 0.0)
        self.assertTrue(qc_out.is_file() and '| 章 |' in qc_out.read_text(encoding='utf-8'))
        self.assertTrue(sug_out.is_file())
        self.assertLess(len(report), 2500)

    def test_check_draft_redline_and_coined_detection(self) -> None:
        cfg_p = self.root / 'memory' / 'project.json'
        cfg = json.loads(cfg_p.read_text(encoding='utf-8'))
        cfg['banned_phrases'] = ['星轨表']
        cfg['ban_latin_in_body'] = True
        cfg_p.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
        f1 = self._clean_draft_file(19, '第十九章\u3000红线测试', 'bad19.md')
        t = f1.read_text(encoding='utf-8')
        t += '\n他说：“这一句对话的长度明显超过了三十二个汉字的限制，就是要触发脚本的超长对话拦截规则。”\n'
        t += '\n本章他掏出了一瓶名叫淬体液的私造药，又看了一眼星轨表上的A记号。\n'
        f1.write_text(t, encoding='utf-8')
        summary, report = novel_memory.run_check_draft(self.root, [f1])
        self.assertFalse(summary['ok'])
        joined = '\n'.join(summary['hard_issues'])
        self.assertIn('星轨表', joined)
        self.assertIn('拉丁字母', joined)
        self.assertIn('淬体液', joined)
        self.assertIn('元话语', joined)

    def test_new_terms_auto_suggestions_pass_real_inspect(self) -> None:
        novel_memory.chapter_path(self.root, 1).write_text('# 第一章\u3000星门史\n\n人族第一座跨星门贯通那一年启用了历法。\n', encoding='utf-8')
        b2 = self._clean_body_paragraphs('第二', 6)
        ch2_text = '# 第二章\u3000谁动了星门\n\n' + '\n\n'.join(b2[:3]) + '\n\n货走的是星门货运中转港。星门就是跨星球运人运货的大型通道闸口。\n\n' + '\n\n'.join(b2[3:])
        b3 = self._clean_body_paragraphs('第三', 8)
        b3.insert(4, '这种比赛方式叫作联评制度，多校选手放在一起打积分循环来决定正赛名额。')
        ch3_text = '# 第三章\u3000开赛\n\n' + '\n\n'.join(b3)
        b4 = self._clean_body_paragraphs('第四', 10)
        b4.insert(2, '联评制度第二天继续沿用，所有队伍都已经熟悉了规则。')
        ch4_text = '# 第四章\u3000循环\n\n' + '\n\n'.join(b4)
        multi = self.root / 'drafts' / 'ch2-4.md'
        multi.write_text(ch2_text + '\n\n' + ch3_text + '\n\n' + ch4_text + '\n', encoding='utf-8')
        summary, report = novel_memory.run_check_draft(self.root, [multi], extra_new_terms=['星门', '联评制度'], min_chars=100)
        self.assertTrue(summary['ok'], msg=report)
        r2, r3, r4 = summary['chapter_results']
        names2 = [x['term'] for x in r2['new_terms']]
        names3 = [x['term'] for x in r3['new_terms']]
        names4 = [x['term'] for x in r4['new_terms']]
        self.assertIn('星门', names2)
        self.assertIn('联评制度', names3)
        self.assertNotIn('联评制度', names4)
        for r in (r2, r3, r4):
            chs = {c['chapter']: c for c in novel_memory.parse_draft_chapters([multi])}
            chd = chs[r['chapter']]
            novel_memory.chapter_path(self.root, chd['chapter']).write_text('\n\n'.join(chd['lines']) + '\n', encoding='utf-8')
        tp = self.root / 'memory' / 'terms.jsonl'
        entries = [json.loads(l) for l in tp.read_text(encoding='utf-8').splitlines() if l.strip()] if tp.exists() else []
        all_sugg = r2['new_terms'] + r3['new_terms']
        for i, nt in enumerate(all_sugg, 1):
            nt['reader_definition'] = f'关于{nt['term']}的通俗一句话解释。'
            entries.append(dict({'id': f'TERM-{900 + i}', 'aliases': [], 'status': 'active', 'explain_required': True, 'first_appearance': None, 'notes': ''}, **nt))
        tp.write_text(''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in entries)), encoding='utf-8')
        _, term_errors, _, _ = novel_memory.inspect_terms(self.root, novel_memory.load_config(self.root))
        self.assertEqual(term_errors, [])

    def test_check_draft_cli_strict_exit_code(self) -> None:
        f1 = self._clean_draft_file(5, '第五章\u3000短章', 'ch5.md')
        f1.write_text('# 第五章\u3000短章\n\n太短了。\n', encoding='utf-8')
        argv = ['novel_memory.py', 'check-draft', str(self.root), '--draft', str(f1), '--strict']
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(io.StringIO()):
            code = novel_memory.main()
        self.assertEqual(code, 1)
        argv2 = ['novel_memory.py', 'build-context', str(self.root), '--chapters', '2-4']
        with mock.patch('sys.argv', argv2), contextlib.redirect_stdout(io.StringIO()):
            code2 = novel_memory.main()
        self.assertEqual(code2, 0)
