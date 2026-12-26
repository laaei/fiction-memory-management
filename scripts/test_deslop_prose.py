from __future__ import annotations

import json
import unittest
from pathlib import Path

from nm_test_support import NmCoreFixtures, novel_memory
from novel_mem.deslop import scan_deslop
from novel_mem.qc import chapter_qc_metrics
from novel_mem.style import build_style_baseline, parse_anchor_chapters, style_anchor_excerpt_versions


def _oral_narration_paras(n: int = 34) -> list[str]:
    """Clean natural paragraphs with oral connectives and thoughts, zero exclamation marks in narration."""
    pool = [
        '第{i}组刚走到跑道口，他心里就开始犯嘀咕：这套跑法看着简单，真轮到自己上场可不一定好使。',
        '“别光盯着脚下看，”旁边的老队员把毛巾甩到肩上，“先把第{i}道的步子踩稳了，后面的活儿自然有你的。”',
        '他嘴上应了一声，心里却不太服气，不过第{i}次转念一想，人家说的也不是没道理，毕竟昨天那次就是栽在急上。',
        '第{i}圈跑到一半，风从看台方向灌过来，他眯了眯眼，把节奏重新调慢了一点，这才没跟丢前面的人。',
    ]
    return [pool[i % 4].format(i=i + 1) for i in range(n)]


def _write_chapter_draft(root: Path, paras: list[str], name: str = 'ch2_prose.md', title: str = '第二章　测试正文') -> Path:
    p = root / 'drafts' / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f'# {title}\n\n' + '\n\n'.join(paras) + '\n', encoding='utf-8')
    return p


class DeslopProseTests(NmCoreFixtures, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_valid_project(1)
        self.cfg = novel_memory.load_config(self.root)

    def _scan(self, paras: list[str], config: dict | None = None) -> dict:
        lines = ['# 第二章　测试正文'] + paras
        return scan_deslop(lines, config or {}, chapter=2)

    def test_narrative_exclaim_ignores_dialogue_and_acks(self) -> None:
        # Add many dialogue exclamations only: narration must stay 0.
        shout_paras = ['“好！”、“妙！”、“冲！”'] + ['他喊：“快跑！快追！别放走他们！”'] * 12
        r_dialog = self._scan(shout_paras)
        self.assertFalse(any(rv['rule_id'] == 'narrative-exclaim-tic' for rv in r_dialog['reviews']), r_dialog['reviews'])

        nar_bang = [f'第{i}次碰撞把台面震得一颤，四周的叫喊声几乎掀翻屋顶！观众席的声浪一波高过一波！' for i in range(12)]
        r_nar = self._scan(nar_bang)
        self.assertTrue(any(rv['rule_id'] == 'narrative-exclaim-tic' for rv in r_nar['reviews']), r_nar['reviews'])
        self.assertGreaterEqual(r_nar['stats']['narr_exclaim_count'], 20)
        d = _write_chapter_draft(self.root, _oral_narration_paras(36) + nar_bang)
        s_fail, _ = novel_memory.run_check_draft(self.root, [d])
        self.assertFalse(s_fail['ok'])
        self.assertLess(s_fail['chapter_results'][0]['metrics']['flavor_score'], 100.0)
        s_ack, rep_ack = novel_memory.run_check_draft(self.root, [d], acks=['narrative-exclaim-tic:决赛现场声浪描写刻意夸张'])
        rids = [rv['rule_id'] for rv in s_ack['chapter_results'][0]['deslop']['reviews']]
        if 'narrative-exclaim-tic' in rids:
            acked = [rv for rv in s_ack['chapter_results'][0]['deslop']['reviews'] if rv['rule_id'] == 'narrative-exclaim-tic'][0]
            self.assertTrue(acked['acked'], rep_ack)

    def test_trailer_new_variants_and_real_deadline_control(self) -> None:
        for tail in (
            '心里那团火却一下子烧得更旺——下一个要追上他的对手，已经先一步逼上来了！',
            '卫冕冠军那把刀还没出鞘，留给他的准备时间，已经不多了！',
        ):
            r = self._scan(_oral_narration_paras(30) + [tail])
            self.assertTrue(any(rv['rule_id'] == 'trailer-ending' for rv in r['reviews']), (tail, r['reviews']))

        calm_deadline = '裁判在终端上确认了一下赛程：“留给下一组的时间只有十分钟，都抓紧时间热身。”'
        urgent_cliff = '看台护栏突然向外崩开，星兽直直撞进人群边缘，已经来不及了！'
        for safe_tail in (calm_deadline, urgent_cliff):
            r = self._scan(_oral_narration_paras(30) + [safe_tail])
            self.assertFalse(any(rv['rule_id'] == 'trailer-ending' for rv in r['reviews']), (safe_tail, r['reviews']))

    def test_dry_narration_review_and_oral_counterexample(self) -> None:
        dry_paras = [
            f'第{i}轮对练开始之后，拳锋贴着靶面滑开半寸，腕骨随即向内收拢三分，肩胛发力沿脊线一路沉到脚底，重心压在左脚前掌不肯移动半步，呼吸频率卡在四拍一顿的节奏上，脚下胶垫被踩出轻微凹陷，膝盖弯曲角度始终维持在同一刻度，腰腹肌肉绷紧又松开循环往复，全程没有多余动作也没有半句交流。'
            for i in range(16)
        ]
        r_dry = self._scan(dry_paras)
        self.assertTrue(any(rv['rule_id'] == 'dry-narration-tic' for rv in r_dry['reviews']), r_dry['stats'])
        self.assertLessEqual(r_dry['stats']['conn_per_k'], 7.5)

        oral_paras = [
            f'第{i}轮对练开始之后，他本来想着照着昨天的法子再来一遍，可是拳头一递出去就被人家拨开了，其实他早就知道对方会抢这一步，只是没想到来得这么快，心里一急脚下就有点乱，好在旁边的人提醒了一句他才稳住。'
            for i in range(16)
        ]
        r_oral = self._scan(oral_paras)
        self.assertFalse(any(rv['rule_id'] == 'dry-narration-tic' for rv in r_oral['reviews']), r_oral['stats'])

    def test_not_is_family_threshold_and_soft_dedup(self) -> None:
        fam = [
            '这一下不靠蛮力硬顶，全靠重心转换卸开来势。',
            '不是对手出手太快，是他的视线被假动作晃了一下。',
            '他没有去赌对方收招，只盯着中路那一点空当打。',
        ]
        r2 = self._scan(_oral_narration_paras(30) + fam[:2])
        self.assertFalse(any(rv['rule_id'] == 'not-is-family-tic' for rv in r2['reviews']))
        self.assertTrue(any('not-is-comparison' in h for h in r2['soft_hints']), r2['soft_hints'])

        r3 = self._scan(_oral_narration_paras(30) + fam)
        self.assertTrue(any(rv['rule_id'] == 'not-is-family-tic' for rv in r3['reviews']), r3['reviews'])
        self.assertFalse(any('not-is-comparison' in h or 'reverse-not-is' in h for h in r3['soft_hints']), r3['soft_hints'])

        # Can be acked; one review costs flavor points but never drops clean chapters below 100.
        clean = _oral_narration_paras(40)
        m_clean = chapter_qc_metrics(['# 第二章　测试正文'] + clean, 2000, 3000)
        self.assertEqual(100.0, m_clean['flavor_score'])

    def test_flat_period_ending_passes_without_hook_penalty_and_min_hook_opt_in(self) -> None:
        # Pure narration ending with period, no exclamation/question, no 刀/血/下一个 hook keywords.
        paras = [
            f'第{i}组把器材收回器材室的时候，天已经黑透了，走廊里的灯只亮了一半，大家虽然累得不想说话，脚步却比上午整齐了不少，因为每个人都清楚下一轮选拔留给自己的机会并不宽裕。'
            for i in range(36)
        ] + ['他把手里的记录板放回桌上，关灯带门，沿着空下来的走廊慢慢走回宿舍。']
        d = _write_chapter_draft(self.root, paras, name='flat_end.md')
        s_ok, rep_ok = novel_memory.run_check_draft(self.root, [d])
        m = s_ok['chapter_results'][0]['metrics']
        self.assertTrue(s_ok['ok'], rep_ok)
        self.assertNotIn('感叹收尾', m['hook_end_signals'])
        self.assertLess(m['hook_score'], 7.5)

        cfg_p = self.root / 'memory' / 'project.json'
        cfg = json.loads(cfg_p.read_text(encoding='utf-8'))
        cfg['min_hook_score'] = 7.5
        cfg_p.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
        s_hard, rep_hard = novel_memory.run_check_draft(self.root, [d])
        self.assertFalse(s_hard['ok'])
        self.assertTrue(any('章末钩子得分' in x for x in s_hard['hard_issues']), rep_hard)

    def test_style_anchor_baseline_and_context_excerpt(self) -> None:
        self.assertEqual([1, 2, 3, 7], parse_anchor_chapters('1-3, 7'))
        self.assertEqual([1, 2, 3], parse_anchor_chapters([1, 2, 3, 2]))
        self.assertEqual([], parse_anchor_chapters(''))

        marker = 'ANCHOR_ORAL_MARK_别把步子踩碎'
        for n in (1, 2, 3):
            body = (f'第{n}章开场他就知道今儿个这活儿不好干，不过既然来了就没有半路退回去的道理。“你行不行啊？”旁边的人凑过来问了一句，他咧嘴一笑，把护腕往上提了提：“行不行，打完这一轮你就知道了。”\n\n' + marker + f'第{n}段，他慢慢把呼吸调匀，看着对面的人先沉不住气。' * 8 + '\n\n') * 3
            novel_memory.chapter_path(self.root, n, {'chapter_digits': 6}).write_text(f'# 第{n}章　早期锚点\n\n{body}', encoding='utf-8')

        cfg = dict(self.cfg)
        cfg['style_anchor_chapters'] = '1-3'
        b = build_style_baseline(self.root, cfg, before_chapter=10)
        self.assertIsNotNone(b)
        self.assertEqual('anchor', b['source'])
        self.assertEqual([1, 2, 3], b['chapters'])

        ex_v = style_anchor_excerpt_versions(self.root, cfg, chapter=10)
        self.assertTrue(ex_v)
        self.assertIn('只学句段节奏', ex_v[0])
        self.assertIn('第1章锚点例段', ex_v[0])

        # Project without config returns no anchor excerpt block; with project.json config build-context injects it.
        self.assertEqual([], style_anchor_excerpt_versions(self.root, self.cfg, chapter=10))
        cfg_p = self.root / 'memory' / 'project.json'
        saved = json.loads(cfg_p.read_text(encoding='utf-8'))
        saved['style_anchor_chapters'] = '1-3'
        cfg_p.write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
        ctx = novel_memory.build_context(self.root, 10, [], [], budget=0)
        self.assertIn('## 文风锚点例段', ctx)
        self.assertIn('ANCHOR_ORAL_MARK_别把步子踩碎', ctx)


if __name__ == '__main__':
    unittest.main()
