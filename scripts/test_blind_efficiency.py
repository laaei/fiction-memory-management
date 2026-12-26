from __future__ import annotations
from nm_test_support import *
import contextlib
import io
import re


def _clean_paras(n: int = 30) -> list[str]:
    paras = []
    for i in range(n):
        if i % 2 == 0:
            paras.append(f'训练场第{i + 1}区里众人稳步往前推进，脚下却很扎实，灯光照着白线。林青抬头望向第{i + 1}处标线开口道：“大家跟上别掉队，先把呼吸稳住再往前走。”')
        else:
            paras.append(f'四周第{i + 1}排看台响起整齐的脚步声，场内掌声和欢呼不断。贺岩把外套搭在第{i + 1}号栏杆上笑着说：“配合比昨天顺多了，再来一轮我也不嫌累。”')
    return paras


class BlindAndDraftFlowEfficiencyTests(NmCoreFixtures, unittest.TestCase):

    def test_overlong_dialogue_all_listed_with_exact_paragraph_and_snippet(self) -> None:
        self.make_valid_project(1)
        paras = _clean_paras(30)
        target_idxs: list[int] = []
        for k in range(12):
            sent = f'这一句是专门用来测试的第{k}号超长对话句子长度早已越过三十二个汉字上限还没结束'
            paras.append(f'第{k}号旁观者凑近栏杆压低声音解释道：“{sent}。”')
            target_idxs.append(len(paras) + 1)  # non-empty line index (heading is line 1, appended item index len(paras))
        paras.append('最后一页记录已经写好，剩下的准备工夫却来不及了，他明白前面的路只能靠自己，必须拿下下一场胜利！')
        d = self.root / 'drafts' / 'ch2_long.md'
        text = '# 第二章\u3000定位测试\n\n' + '\n\n'.join(paras) + '\n'
        d.write_text(text, encoding='utf-8')
        summary, report = novel_memory.run_check_draft(self.root, [d], max_dialog_chars=32)
        self.assertFalse(summary['ok'])
        fix_items = [x for x in summary['chapter_results'][0]['fix_items'] if '超32字对话' in x]
        self.assertEqual(12, len(fix_items), '12 句超长对话必须一次全部列出，不能只列前 3 句')
        d_lines = [l for l in text.splitlines() if l.strip()]
        for item, p in zip(fix_items, target_idxs):
            self.assertTrue(item.startswith(f'段{p} '), f'段号应精确对应：{item}')
            m = re.search('“(.+?)”（', item)
            self.assertIsNotNone(m)
            self.assertIn(m.group(1), d_lines[p - 1], '附带的原句片段须能在该段原文中直接找到用于 Edit')
        self.assertIn('逐条定位清单', report)
        self.assertLess(len(report), 8000)

    def test_redline_loc_details_and_score_invariance(self) -> None:
        self.make_valid_project(1)
        cfg_p = self.root / 'memory' / 'project.json'
        cfg = json.loads(cfg_p.read_text(encoding='utf-8'))
        cfg['banned_phrases'] = ['星轨表']
        cfg['ban_latin_in_body'] = True
        novel_memory.write_json(cfg_p, cfg)
        paras = _clean_paras(30)
        special_p = 7  # inserted at paras[5] -> non-empty line index 5+2 (heading is line 1)
        paras.insert(5, '本章他看了一眼星轨表上的A标记。')
        paras.append('最后一页记录已经写好，剩下的准备工夫却来不及了，他明白前面的路只能靠自己，必须拿下下一场胜利！')
        d = self.root / 'drafts' / 'ch2_red.md'
        d.write_text('# 第二章\u3000红线定位\n\n' + '\n\n'.join(paras) + '\n', encoding='utf-8')
        s1, r1 = novel_memory.run_check_draft(self.root, [d])
        s2, r2 = novel_memory.run_check_draft(self.root, [d], with_validate=True)
        self.assertEqual(s1['chapter_results'][0]['metrics']['qc_score'], s2['chapter_results'][0]['metrics']['qc_score'])
        self.assertEqual(s1['chapter_results'][0]['metrics']['flavor_score'], s2['chapter_results'][0]['metrics']['flavor_score'])
        self.assertEqual(s1['ok'], s2['ok'], 'with_validate 在项目本身干净时不得改变草稿 PASS/FAIL')
        self.assertEqual([], s2['validate_errors'])
        joined = '\n'.join(s1['hard_issues'])
        for key in ('星轨表', '拉丁字母', '元话语'):
            self.assertIn(key, joined)
        self.assertTrue(any(f'段{special_p} 元话语「本章」' == x for x in s1['chapter_results'][0]['fix_items']), str(s1['chapter_results'][0]['fix_items']))
        self.assertTrue(any(f'段{special_p} 拉丁字母「A」' == x for x in s1['chapter_results'][0]['fix_items']))
        self.assertTrue(any(f'段{special_p} 禁词「星轨表」' == x for x in s1['chapter_results'][0]['fix_items']))
        self.assertNotIn('new_terms 预填 JSON（0 词', r1)

    def test_check_draft_with_validate_cli_exit_and_output(self) -> None:
        self.make_valid_project(1)
        from novel_mem.cli import main
        d = self.root / 'drafts' / 'ch2_clean.md'
        d.write_text('# 第二章\u3000干净章\n\n' + '\n\n'.join(_clean_paras(44) + ['他必须赢下这一场！']) + '\n', encoding='utf-8')
        buf = io.StringIO()
        argv = ['novel_memory.py', 'check-draft', str(self.root), '--draft', str(d), '--strict', '--with-validate']
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            code_ok = main()
        self.assertEqual(0, code_ok, buf.getvalue())
        self.assertIn('validate 合并检查：0 错误，0 警告', buf.getvalue())
        self.assertNotIn('new_terms 预填 JSON', buf.getvalue())
        card_p = self.root / 'memory' / 'chapter_cards' / '000001.json'
        card = json.loads(card_p.read_text(encoding='utf-8'))
        card['events'][0]['source']['paragraphs'] = [999, 999]
        novel_memory.write_json(card_p, card)
        buf2 = io.StringIO()
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf2):
            code_bad = main()
        self.assertEqual(1, code_bad, 'validate 出错时 --strict --with-validate 必须返回 1')
        self.assertIn('validate 合并检查：', buf2.getvalue())
        self.assertIn('错误：', buf2.getvalue())

    def test_excerpt_paragraphs_draft_and_canon_and_cli(self) -> None:
        self.make_valid_project(3)
        d = self.root / 'drafts' / 'ch4_draft.md'
        d.write_text('# 第四章\u3000新章\n\n草稿第2段原句。\n\n草稿第3段过渡句。\n\n草稿第4段目标句。\n', encoding='utf-8')
        out = novel_memory.excerpt_paragraphs(self.root, ['4:2,4:4-4,1:3,2:3'], draft_paths=[d])
        lines = out.strip().splitlines()
        self.assertEqual(4, len(lines), out)
        self.assertEqual('第4章[稿] 段2：草稿第2段原句。', lines[0])
        self.assertEqual('第4章[稿] 段4：草稿第4段目标句。', lines[1])
        self.assertEqual('第1章[史] 段3：关键引文1号在此。', lines[2])
        self.assertEqual('第2章[史] 段3：关键引文2号在此。', lines[3])
        edge = novel_memory.excerpt_paragraphs(self.root, ['4:99', 'badref', '1:1-20'], draft_paths=[d])
        self.assertIn('超出范围（本章共 4 个非空段', edge)
        self.assertIn('无法解析 ref', edge)
        self.assertIn('超过 15 段上限', edge)
        from novel_mem.cli import main
        buf = io.StringIO()
        argv = ['novel_memory.py', 'excerpt', str(self.root), '--draft', str(d), '--ref', '4:4,3:3']
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            code = main()
        self.assertEqual(0, code)
        self.assertIn('第4章[稿] 段4：草稿第4段目标句。', buf.getvalue())
        self.assertIn('第3章[史] 段3：关键引文3号在此。', buf.getvalue())
