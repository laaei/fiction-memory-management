from __future__ import annotations

import unittest

from nm_test_support import NmCoreFixtures, novel_memory
from novel_mem.context_sections import compact_character, speech_brief
from novel_mem.deslop import scan_deslop


def _pingpong_paras(n: int = 24) -> list[str]:
    paras = []
    names = ('林青', '贺岩', '老周', '阿禾')
    for i in range(n):
        who = names[i % 4]
        paras.append(
            f'{who}把第{i + 1}页记录单推过去，指尖在边角敲了敲：“第{i + 1}项的数据都在这张表上，没一项是临时补的。”'
            f'{who}抬眼看了对面一眼，“要是有疑问，现在就当面说清楚。”'
        )
    return paras


def _bare_dialogue_paras(n: int = 24) -> list[str]:
    return [f'“第{i + 1}趟跑下来，腿肚子是有点酸，不过那股发虚的劲儿算是缓过来了，歇口气接着练？”' for i in range(n)]


class DeslopDialogueTests(NmCoreFixtures, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_valid_project(1)

    def test_pingpong_review_fires_on_sandwich_tag_chains_and_ack_works(self) -> None:
        res = scan_deslop(_pingpong_paras(), {})
        rev = [r for r in res['reviews'] if r['rule_id'] == 'dialogue-tag-pingpong']
        self.assertEqual(len(rev), 1, res['reviews'])
        self.assertTrue(rev[0]['locs'])
        self.assertTrue(res['review_issues'])
        self.assertGreaterEqual(res['stats']['dialogue_tagged_ratio'], 0.95)
        self.assertGreaterEqual(res['stats']['dialogue_sandwich_ratio'], 0.95)
        # bare dialogue with same count must not trigger
        bare = scan_deslop(_bare_dialogue_paras(), {})
        self.assertFalse([r for r in bare['reviews'] if r['rule_id'] == 'dialogue-tag-pingpong'])
        self.assertEqual(bare['stats']['dialogue_tagged_ratio'], 0.0)
        # ack by reason suppresses review_issue
        acked = scan_deslop(_pingpong_paras(), {}, ack_map={(None, 'dialogue-tag-pingpong'): '公开听证轮流发言需点名'})
        self.assertFalse(acked['review_issues'])
        self.assertTrue(acked['reviews'][0]['acked'])

    def test_colon_prefix_alone_without_sandwich_not_flagged_as_ai(self) -> None:
        # Traditional “人物动作：“…”” without sandwich stays clean (colon tag alone is genre habit, not AI fingerprint).
        paras = []
        for i in range(22):
            who = '林青' if i % 2 == 0 else '贺岩'
            paras.append(f'{who}低头在训练簿第{i + 1}行写下记号：“今天先练到这里吧，剩下那点量明天早上再补回来。”')
        res = scan_deslop(paras, {})
        self.assertFalse(res['reviews'], res['reviews'])
        self.assertEqual([], res['soft_hints'])

    def test_written_tic_soft_hint_and_whitelist_exemption(self) -> None:
        paras = ['他说：“因此我们必须先把规矩讲清楚，这不是商量的事。”', '她又道：“你知道吗，我其实很怕输。”']
        res = scan_deslop(paras, {})
        self.assertTrue(any('dialogue-written-tic' in h for h in res['soft_hints']), res['soft_hints'])
        # single filler alone stays silent (human chapters also use 听着/相信我 once)
        one_filler = scan_deslop(['他说：“听着，这事儿咱们换个法子办。”'], {})
        self.assertFalse(any('dialogue-written-tic' in h for h in one_filler['soft_hints']))
        # literal whitelist fragment exempts quoted match
        wl = scan_deslop(paras, {}, whitelist=['因此我们必须先把规矩讲清楚'])
        self.assertFalse(any('因此' in h and 'dialogue-written-tic' in h for h in wl['soft_hints']), wl['soft_hints'])

    def test_check_draft_flavor_penalty_ack_and_56_default_dialogue_limit(self) -> None:
        paras = []
        for i in range(26):
            who = '林青' if i % 2 == 0 else '贺岩'
            paras.append(f'{who}把第{i + 1}页记录单推过去：“第{i + 1}项数据都在表上，没一项临时补填。”{who}抬眼，“有疑问现在就说清楚。”')
        d = self.root / 'drafts' / 'dlg.md'
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text('# 第二章　对话测试\n\n' + '\n\n'.join(paras) + '\n', encoding='utf-8')
        s, rep = novel_memory.run_check_draft(self.root, [d], min_chars=800, max_chars=6000)
        r = s['chapter_results'][0]
        self.assertIn('dialogue-tag-pingpong', [x['rule_id'] for x in r['deslop']['reviews']])
        self.assertLess(r['metrics']['flavor_score'], 100.0, r['metrics'])
        self.assertGreaterEqual(r['metrics']['deslop_flavor_penalty'], 7, r['metrics'])
        self.assertFalse(s['ok'])
        # with ack and soft hints absent/low, flavor penalty from review disappears
        s_ack, rep_ack = novel_memory.run_check_draft(self.root, [d], min_chars=800, max_chars=6000, acks=['dialogue-tag-pingpong:听证场景需明确发言者'])
        r_ack = s_ack['chapter_results'][0]
        self.assertTrue(s_ack['ok'], rep_ack)
        self.assertLess(r_ack['metrics']['deslop_flavor_penalty'], 4, r_ack['metrics'])
        self.assertFalse(any('超56字对话' in x for x in r_ack['fix_items']))
        # 40-char natural slow-paced sentence passes default 56 limit; >56 char sentence is flagged
        long40 = '你昨晚那一下我不是没看见，我只是想先把步子站稳了再往上接，省得又像以前那样冲得太猛收不回来'
        huge60 = '你昨晚那一下我不是没看见我只是想先把步子站稳了再往上接省得又像以前那样冲得太猛收不回来还得慢慢调整节奏重新找发力点'
        self.assertTrue(32 < len(long40) <= 56, len(long40))
        self.assertGreater(len(huge60), 56, len(huge60))
        base = _bare_dialogue_paras(40)
        base.append(f'林青看着他：“{long40}。”')
        base.append(f'贺岩也接了一句：“{huge60}。”')
        d2 = self.root / 'drafts' / 'len.md'
        d2.write_text('# 第三章　句长测试\n\n' + '\n\n'.join(base) + '\n', encoding='utf-8')
        s2, _ = novel_memory.run_check_draft(self.root, [d2], min_chars=800, max_chars=8000)
        issues2 = '\n'.join(s2['chapter_results'][0]['issues'])
        self.assertIn('对话单句超56字', issues2)
        self.assertNotIn(f'({len(long40)}字)', issues2)
        # strict=False downgrades review to soft and drops review penalty (doc parity)
        cfg = dict(novel_memory.load_config(self.root), deslop_review_strict=False)
        d_cfg = scan_deslop(paras, cfg)
        self.assertFalse(d_cfg['review_issues'])

    def test_speech_style_and_example_injected_into_context(self) -> None:
        rec = {'id': 'CH-0001', 'name': '林青', 'speech_style': '说话爱用反问，句子短，生气时不骂人只点事实，' * 6, 'speech_example': '“上周不是说好别这么练吗？”'}
        comp = compact_character(rec)
        self.assertIn('speech_example', comp)
        self.assertIn('上周不是说好', comp['speech_example'])
        self.assertTrue(len(comp['speech_style']) > 60)
        self.assertIn('例句：', speech_brief(rec))
        p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        import json
        d = json.loads(p.read_text(encoding='utf-8'))
        d['speech_style'] = '极短口语，反问收尾'
        d['speech_example'] = '“你先把步子站稳。”'
        novel_memory.write_json(p, d)
        from novel_mem.context_build import _ctx_people
        _, _, _, pver = _ctx_people(self.root, [], None, ['CH-0001'], [], novel_memory.load_config(self.root), False, False)
        self.assertIn('例句：', pver[1])
        self.assertIn('你先把步子站稳', pver[2])


if __name__ == '__main__':
    unittest.main()
