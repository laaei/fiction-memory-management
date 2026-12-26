from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from nm_test_support import NmCoreFixtures, novel_memory
from novel_mem.deslop import parse_acks, scan_deslop
from novel_mem.qc import chapter_qc_metrics
from novel_mem.constants import _HD_HOOK_TYPES


def _base_paras(n: int = 44) -> list[str]:
    paras: list[str] = []
    for i in range(n):
        if i % 2 == 0:
            paras.append(f'训练场第{i + 1}区里众人稳步往前推进，脚下却很扎实，灯光照着白线。林青抬头望向第{i + 1}处标线开口道：“大家跟上别掉队，先把呼吸稳住再往前走。”')
        else:
            paras.append(f'四周第{i + 1}排看台响起整齐的脚步声，场内掌声和欢呼不断。贺岩把外套搭在第{i + 1}号栏杆上笑着说：“配合比昨天顺多了，再来一轮我也不嫌累。”')
    return paras


class DeslopLayerTests(NmCoreFixtures, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_valid_project(1)

    def _write_draft(self, extra: list[str], append_end: list[str] | None = None, name: str = 'ch2_deslop.md') -> object:
        paras = _base_paras()
        paras.extend(extra)
        if append_end:
            paras.extend(append_end)
        paras.append('最后一页记录已经写好，剩下的准备工夫却来不及了，他明白前面的路只能靠自己，必须拿下下一场胜利！')
        d = self.root / 'drafts' / name
        d.write_text('# 第二章\u3000测试去味分层\n\n' + '\n\n'.join(paras) + '\n', encoding='utf-8')
        return d

    def _reviews(self, summary: dict) -> list[dict]:
        return summary['chapter_results'][0]['deslop']['reviews']

    def test_clean_baseline_passes_without_deslop_false_positives(self) -> None:
        d = self._write_draft([])
        s, rep = novel_memory.run_check_draft(self.root, [d])
        self.assertTrue(s['ok'], rep)
        self.assertEqual([], self._reviews(s))

    def test_hard_degeneration_and_quote_boundary(self) -> None:
        cases = [
            ('bold-leak', ['他抬起头。**这一拳非赢不可。**']),
            ('placeholder', ['这一段还没写完，TODO后面再补上。']),
            ('ai-self-meta', ['作为人工智能，我无法继续描写这一段。']),
            ('repetition-loop', ['走廊尽头的冷光灯忽然闪了三下才重新稳住。', '远处的脚步声依旧一声一声地靠近着。', '走廊尽头的冷光灯忽然闪了三下才重新稳住。', '墙角的灰尘被风卷起又慢慢落回地面。', '走廊尽头的冷光灯忽然闪了三下才重新稳住。']),
            ('line-repeat', ['地面上的水珠沿着裂缝慢慢滑进了排水口', '地面上的水珠沿着裂缝慢慢滑进了排水口']),
        ]
        for rid, extra in cases:
            with self.subTest(rid=rid):
                lines = ['# 第二章\u3000测试'] + _base_paras(10) + extra + _base_paras(8) + ['刀光已经到了眼前！']
                res = scan_deslop(lines, {})
                self.assertTrue(any(rid in x for x in res['hard_issues']), res['hard_issues'])

        trunc_res = scan_deslop(['# 第二章\u3000测试'] + _base_paras(12) + ['他推开门看见走廊尽头站着一个人'], {})
        self.assertTrue(any('truncation' in x for x in trunc_res['hard_issues']))

        q_lines = ['# 第二章\u3000测试'] + _base_paras(10) + ['角色冷冷地说：“作为AI，我无法继续装下去了。”'] + _base_paras(8)
        q_res = scan_deslop(q_lines, {})
        self.assertFalse(any('ai-self-meta' in x for x in q_res['hard_issues']), q_res['hard_issues'])

    def test_ack_cannot_exempt_hard_degeneration_via_run(self) -> None:
        d = self._write_draft(['**重点句加粗。**'])
        with self.assertRaises(ValueError):
            novel_memory.run_check_draft(self.root, [d], acks=['bold-leak:想保留加粗格式'])

    def test_em_dash_review_ack_and_chapter_scope(self) -> None:
        dash_lines = [f'第{i}号选手把护腕重新缠紧——掌心全是汗。' for i in range(10)]
        d = self._write_draft(dash_lines)
        s1, r1 = novel_memory.run_check_draft(self.root, [d])
        self.assertFalse(s1['ok'])
        rv1 = self._reviews(s1)
        self.assertTrue(any(x['rule_id'] == 'em-dash-overuse' and not x['acked'] for x in rv1))
        self.assertIn('em-dash-overuse', r1)

        reason = '角色高压下的顿挫节奏，每处承担换气功能'
        s2, r2 = novel_memory.run_check_draft(self.root, [d], acks=[f'em-dash-overuse:{reason}'])
        self.assertTrue(s2['ok'], '\n'.join(s2['hard_issues']))
        self.assertTrue(all(x['acked'] for x in self._reviews(s2)))
        self.assertIn(reason, r2)
        self.assertEqual([], s2['deslop_unused_acks'])

        s3, r3 = novel_memory.run_check_draft(self.root, [d], acks=['第38章:em-dash-overuse:只放行三十八章的破折号'])
        self.assertFalse(s3['ok'])
        self.assertEqual(1, len(s3['deslop_unused_acks']))
        self.assertIn('未命中任何复核项的 --ack', r3)

        qc_p = self.root / 'drafts' / 'qc_deslop.md'
        novel_memory.run_check_draft(self.root, [d], acks=[f'em-dash-overuse:{reason}'], write_qc_report=qc_p)
        self.assertIn(reason, qc_p.read_text(encoding='utf-8'))

    def test_whitelist_literal_fragments(self) -> None:
        dash_lines = [f'第{i}号选手掌心一紧——指节发白，脚下却没有退半步。' for i in range(10)]
        d = self._write_draft(dash_lines)
        (self.root / '.deslop-whitelist').write_text('# 本书常用顿挫句式豁免（字面片段，非正则）\n掌心一紧——指节发白\n甲\n', encoding='utf-8')
        s, rep = novel_memory.run_check_draft(self.root, [d])
        self.assertTrue(s['ok'], rep)
        stats = s['chapter_results'][0]['deslop']['stats']
        self.assertEqual(0, stats['dash_count'])
        self.assertGreaterEqual(stats['whitelisted_skips'], 10)
        self.assertIn('字面白名单已豁免', rep)

    def test_trailer_ending_and_dialogue_exemption(self) -> None:
        d1 = self._write_draft([], append_end=['他不知道的是，走廊尽头还有人没走。', '没人知道的是，巷口已经站满了人。'])
        s1, _ = novel_memory.run_check_draft(self.root, [d1])
        self.assertFalse(s1['ok'])
        self.assertTrue(any(x['rule_id'] == 'trailer-ending' for x in self._reviews(s1)))
        s2, _ = novel_memory.run_check_draft(self.root, [d1], acks=['trailer-ending:本章说书人固定口吻，作者确认保留'])
        self.assertTrue(s2['ok'], s2['hard_issues'])

        self.assertTrue(any(x['rule_id'] == 'trailer-ending' and x['count'] == 2 for x in self._reviews(s1)), self._reviews(s1))
        d2 = self._write_draft([], append_end=['他低声说：“他不知道的是，另一队还没走。”', '没人知道的秘密，他暂时还不想提。'])
        s3, r3 = novel_memory.run_check_draft(self.root, [d2])
        self.assertFalse(any(x['rule_id'] == 'trailer-ending' for x in self._reviews(s3)), r3)

    def test_dialectic_calm_voice_thresholds_and_quotes(self) -> None:
        d_one = self._write_draft(['他心想，换言之，这一局只能靠自己。', '他看着水面，平静得好像什么都能放下。', '她的声音不大，却压过了全场喧闹。'], name='one_soft.md')
        s_one, _ = novel_memory.run_check_draft(self.root, [d_one])
        self.assertEqual([], self._reviews(s_one))
        hints = s_one['chapter_results'][0]['deslop_hints']
        self.assertTrue(any('dialectic-hedging-tic' in h for h in hints), hints)
        self.assertTrue(any('calm-simile-tic' in h for h in hints), hints)
        self.assertTrue(any('voice-contrast' in h for h in hints), hints)
        self.assertTrue(s_one['ok'], s_one['hard_issues'])

        d_two = self._write_draft(['换言之，他已经没有退路了。', '他一方面算积分，另一方面又怕伤情加重。'], name='two_dial.md')
        s_two, _ = novel_memory.run_check_draft(self.root, [d_two])
        self.assertTrue(any(x['rule_id'] == 'dialectic-hedging-tic' for x in self._reviews(s_two)))

        q_lines = ['# 第二章\u3000台词豁免'] + _base_paras(10) + ['他说：“换言之，我们非赢不可。某种程度上，这就是赌命。另一方面，也没退路。”'] + _base_paras(10)
        q_res = scan_deslop(q_lines, {})
        self.assertFalse(any(x['rule_id'] == 'dialectic-hedging-tic' for x in q_res['reviews']))

    def test_micro_action_threshold(self) -> None:
        micro_lines = [f'第{i}号队员抬手擦了一下额角的汗。' for i in range(22)]
        d = self._write_draft(micro_lines)
        s, _ = novel_memory.run_check_draft(self.root, [d])
        self.assertTrue(any(x['rule_id'] == 'micro-action-tic' for x in self._reviews(s)))

    def test_outline_copy_soft_and_quote_anchor_exempt(self) -> None:
        od = self.root / 'outlines'
        od.mkdir(parents=True, exist_ok=True)
        phrase = '楚不见在低桩外八步的节奏里连换三次重心才稳住身形'
        outline = od / '第一卷.md'
        outline.write_text(f'# 细纲\n\n| 章 | 章名 | 锚句 | 事件 | 状态 |\n|---|---|---|---|---|\n| 2 | 测试二 |  | {phrase} | planned |\n', encoding='utf-8')

        d = self._write_draft([phrase + '。'])
        s1, _ = novel_memory.run_check_draft(self.root, [d])
        self.assertTrue(s1['ok'], s1['hard_issues'])
        self.assertTrue(any('细纲原句照搬' in h for h in s1['chapter_results'][0]['deslop_hints']), s1['chapter_results'][0]['deslop_hints'])

        outline.write_text(f'# 细纲\n\n| 章 | 章名 | 锚句 | 事件 | 状态 |\n|---|---|---|---|---|\n| 2 | 测试二 | “{phrase}” | 别的概述文字 | planned |\n', encoding='utf-8')
        s2, _ = novel_memory.run_check_draft(self.root, [d])
        self.assertFalse(any('细纲原句照搬' in h for h in s2['chapter_results'][0]['deslop_hints']))

    def test_flavor_regex_fix_and_non_diluted_score(self) -> None:
        base = ['# 第一章\u3000测'] + _base_paras(30)
        m1 = chapter_qc_metrics(base + ['这不是风刀霜剑，而是烈火烹油。'], 2000, 3000)
        self.assertIn('机械对仗', ' '.join(m1['flavor_hits']))
        self.assertEqual(2, m1['flavor_penalty'])
        self.assertEqual(94.0, m1['flavor_score'])
        many = base + [f'第{i}次交锋不是临时起意，而是蓄谋已久的杀招。' for i in range(3)]
        m3 = chapter_qc_metrics(many, 2000, 3000)
        self.assertLess(m3['flavor_score'], 85.0)

    def test_hook_preview_words_not_rewarded(self) -> None:
        kws = {w for _, ws in _HD_HOOK_TYPES for w in ws}
        for bad in ('他不知道的是', '没人知道', '与此同时', '另一边', '而在'):
            self.assertNotIn(bad, kws)
        m = chapter_qc_metrics(['# 第一章\u3000测', '门外的灯灭了，风贴着墙缝往里钻，他不知道接下来会怎样。'], 2000, 3000)
        self.assertNotIn('转折收尾', m['hook_end_signals'])

    def test_blind_package_checklist_includes_pen_and_causal_layers(self) -> None:
        from novel_mem.blind import _checklist_lines
        text = '\n'.join(_checklist_lines())
        self.assertIn('重点抓这六类', text)
        self.assertIn('三层同义复述', text)
        self.assertIn('单场局部因果', text)
        self.assertIn('表层文字 AI 腔移交说明', text)
        self.assertIn('去味精修 Pass', text)

    def test_parse_acks_validation_and_cli_strict(self) -> None:
        for bad in ('trailer-ending', 'trailer-ending:好', 'flavor:理由充足', 'bold-leak:想保留加粗'):
            with self.assertRaises(ValueError, msg=bad):
                parse_acks([bad])
        with self.assertRaises(ValueError):
            parse_acks(['trailer-ending:理由一', 'trailer-ending:重复理由'])

        from novel_mem.cli import main
        d = self._write_draft([], append_end=['殊不知，真正的麻烦才刚刚开头。'])
        argv = ['novel_memory.py', 'check-draft', str(self.root), '--draft', str(d), '--strict']
        buf = io.StringIO()
        with mock.patch('sys.argv', argv), contextlib.redirect_stdout(buf):
            self.assertEqual(1, main())
        argv_ok = argv + ['--ack', 'trailer-ending:作者确认的说书人章末口吻']
        buf2 = io.StringIO()
        with mock.patch('sys.argv', argv_ok), contextlib.redirect_stdout(buf2):
            self.assertEqual(0, main())
        self.assertIn('作者确认的说书人章末口吻', buf2.getvalue())


if __name__ == '__main__':
    unittest.main()
