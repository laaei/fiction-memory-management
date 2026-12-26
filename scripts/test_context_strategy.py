from __future__ import annotations
from nm_test_support import *
import json
from novel_mem.context_sections import select_world_lines, state_summary_line, _summary_excerpt
from novel_mem import context_build as cb


class ContextStrategyTests(NmCoreFixtures, unittest.TestCase):

    def test_pinned_world_section_survives_unrelated_keywords_and_tight_budget(self) -> None:
        self.make_valid_project(10)
        wdir = self.root / 'memory' / 'world'
        wdir.mkdir(parents=True, exist_ok=True)
        core_body = '这是与当季关键词完全无关但必须常驻的核心对表铁律。' * 25 + 'PIN_CORE_RULE_XYZ'
        (wdir / '战力铁律.md').write_text(f'# 战力铁律\n\n## 冷门排版的等效刻度\n\n{core_body}\n\n## 无关细则\n\n随手补充。\n', encoding='utf-8')
        cfg = novel_memory.load_config(self.root)
        cfg['pinned_world_sections'] = ['战力铁律#冷门排版']
        novel_memory.write_json(self.root / 'memory' / 'project.json', cfg)
        ctx = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'], budget=14000)
        self.assertIn('PIN_CORE_RULE_XYZ', ctx)
        # 紧凑档 select_world_lines 也必须保留 pinned 节
        compact_cfg = dict(cfg, world_section_budget_chars=1100, max_world_total_chars=2600)
        lines = select_world_lines(self.root, compact_cfg, ['不相关词甲乙'], '', [])
        self.assertIn('PIN_CORE_RULE_XYZ', '\n'.join(lines))

    def test_world_headings_demoted_and_breadcrumb_on_subsection(self) -> None:
        self.make_valid_project(5)
        wdir = self.root / 'memory' / 'world'
        wdir.mkdir(parents=True, exist_ok=True)
        (wdir / '力量规则.md').write_text(
            '# 力量规则速查\n\n> 元信息前言不该抢正文小节预算的TAGMETA\n\n'
            '## 一、武道境界与战力标尺\n\n简短引言。\n\n'
            '### 2. 前四境细节\n\n' + '联赛资格 星元 淬体 子节独特标记SUBCRUMB。\n' * 30 + '\n'
            '## 二、别的章节\n\n普通背景说明。\n',
            encoding='utf-8',
        )
        lines = select_world_lines(self.root, novel_memory.load_config(self.root), ['联赛资格', '星元'], '', [])
        joined = '\n'.join(lines)
        self.assertIn('#### 一、武道境界与战力标尺 › 2. 前四境细节', joined)
        self.assertIn('SUBCRUMB', joined)
        self.assertNotIn('TAGMETA', joined)
        for l in lines:
            if l.startswith('#'):
                self.assertTrue(l.startswith('### ') or l.startswith('#### '), f'unexpected heading level: {l}')

    def test_snapshot_carries_competition_and_protagonist_fields(self) -> None:
        self.make_valid_project(12)
        sdir = self.root / 'memory' / 'state'
        sdir.mkdir(parents=True, exist_ok=True)
        snap = {
            'chapter': 11, 'time': '星历某日午',
            'competition_and_university': {'qualifier_status': 'UNIQUE_QUALIFIER_RULE_88：十轮循环前二直通'},
            'protagonist': {'identity': 'UNIQUE_PROTAGONIST_ID_77：已获保送', 'injury': '右肩稳定'},
        }
        novel_memory.write_json(sdir / '000011.json', snap)
        ctx = novel_memory.build_context(self.root, 12, ['CH-0001'], [], budget=0)
        ssec = ctx.split('## 最近世界状态快照')[1].split('##')[0] if False else ctx.split('## 最近世界状态快照')[1].split('## 相关人物')[0]
        self.assertIn('UNIQUE_QUALIFIER_RULE_88', ssec)
        self.assertIn('UNIQUE_PROTAGONIST_ID_77', ssec)

    def test_tight_budget_degrades_world_before_summary_cards_snapshot(self) -> None:
        self.make_valid_project(13)
        wdir = self.root / 'memory' / 'world'
        wdir.mkdir(parents=True, exist_ok=True)
        seg = '联赛资格 星元 战斗 规则 护膜 储能 推演 位阶 。' * 28
        for fi in range(3):
            body = '\n\n'.join(f'## 联赛资格星元战斗专节{fi}_{i}\n\n{seg} MARK_{fi}_{i}' for i in range(3))
            (wdir / f'规则大部头{fi}.md').write_text(f'# 规则{fi}\n\n' + body + '\n', encoding='utf-8')
        cfg = novel_memory.load_config(self.root)
        cfg['world_section_budget_chars'] = 3200
        cfg['max_world_total_chars'] = 12000
        novel_memory.write_json(self.root / 'memory' / 'project.json', cfg)
        # 摘要 11-12 覆盖上一章 12
        (self.root / 'memory' / 'summaries' / '000011-000012.md').write_text('# 摘要\n- UNIQUE_SUMMARY_POINT_11 主角拿到关键资格与名额\n', encoding='utf-8')
        sdir = self.root / 'memory' / 'state'
        sdir.mkdir(parents=True, exist_ok=True)
        novel_memory.write_json(sdir / '000012.json', {'chapter': 12, 'time': '第九日', 'competition_and_university': {'qualifier_status': 'UNIQUE_SNAPSHOT_Q_22 前二直通'}})
        full_rich = novel_memory.build_context(self.root, 13, [], ['联赛资格', '星元'], budget=0, recent_full=0)
        tight = novel_memory.build_context(self.root, 13, [], ['联赛资格', '星元'], budget=9500, recent_full=0)
        self.assertLess(len(tight), 9500)
        self.assertIn('UNIQUE_SUMMARY_POINT_11', tight)
        self.assertIn('UNIQUE_SNAPSHOT_Q_22', tight)
        # 人物或卡片也不被砍成纯空路径
        self.assertIn('第9章', tight)

    def test_people_sort_recency_and_clean_lean_lines(self) -> None:
        self.make_valid_project(25)
        cdir = self.root / 'memory' / 'characters'
        novel_memory.write_json(cdir / 'CH-0051.json', {'id': 'CH-0051', 'name': '旧友甲', 'aliases': [], 'current_state': {'location': '城南旧馆', 'injury': '无', 'goal': '闲逛'}, 'last_appearance': 3})
        novel_memory.write_json(cdir / 'CH-0052.json', {'id': 'CH-0052', 'name': '新友乙', 'aliases': [], 'current_state': {'location': '市立赛场', 'injury': '左臂擦伤', 'goal': '备战'}, 'last_appearance': 24})
        odir = self.root / 'outlines'
        odir.mkdir(exist_ok=True)
        (odir / '细纲.md').write_text('| 章 | 内容 | 状态 |\n|---|---|---|\n| 25 | 旧友甲与新友乙同场 | `planned` |\n', encoding='utf-8')
        ctx = novel_memory.build_context(self.root, 25, [], ['旧友甲', '新友乙'], budget=0)
        psec = ctx.split('## 相关人物')[1].split('## 相关事件')[0]
        self.assertIn('新友乙', psec)
        self.assertIn('旧友甲', psec)
        self.assertLess(psec.find('新友乙'), psec.find('旧友甲'))
        from novel_mem import context_build as cb
        _, _, _, pver = cb._ctx_people(self.root, [], None, ['CH-0051', 'CH-0052'], ['旧友甲', '新友乙'], novel_memory.load_config(self.root), False, False)
        self.assertIn('市立赛场', pver[2])
        self.assertIn('左臂擦伤', pver[2])
        for line in pver[2].splitlines():
            s = line.strip()
            self.assertFalse(s.startswith('- {') or s.startswith('{'), f'bad raw json line: {line}')

    def test_recent_active_events_included_without_keyword_hit_and_config_cap(self) -> None:
        self.make_valid_project(14)
        ep = self.root / 'memory' / 'events.jsonl'
        lines = [l for l in ep.read_text(encoding='utf-8').splitlines() if l.strip()]
        extra = []
        for i in range(1, 24):
            ch = 13 if i <= 20 else 12
            extra.append({
                'id': f'EV-{ch:06d}-9{i:02d}'[:12] if False else f'EV-{ch:06d}-{80 + i:02d}',
                'status': 'canon_text',
                'fact': f'无关键词独立医疗约束事实第{i}号RESTRICT_MARK_{i}',
                'participants': [], 'tags': [],
                'source': {'chapter': ch, 'quote': 'x'},
            })
        # 用卡片内嵌 events 同步避免双写不一致不必要，这里仅测 build_context 读取 events.jsonl
        ep.write_text('\n'.join(lines) + '\n' + '\n'.join(json.dumps(x, ensure_ascii=False) for x in extra) + '\n', encoding='utf-8')
        cfg = novel_memory.load_config(self.root)
        cfg['max_context_events'] = 32
        novel_memory.write_json(self.root / 'memory' / 'project.json', cfg)
        ctx = novel_memory.build_context(self.root, 14, [], ['完全不存在的关键词zzz'], budget=0)
        esec = ctx.split('## 相关事件')[1].split('## 活跃伏笔')[0]
        self.assertIn('RESTRICT_MARK_1', esec)
        self.assertIn('RESTRICT_MARK_20', esec)
        self.assertIn('RESTRICT_MARK_22', esec)
        self.assertIn('RESTRICT_MARK_23', esec)
    def test_card_brief_excerpt_keeps_sentence_boundaries_and_ending_hook(self) -> None:
        self.make_valid_project(10)
        long_summary = (
            '10月20日17点复评三项回绿一项黄，沈医生拒签提前放行、令签续休确认单等21日早8点总复评；'
            '楚不见主动签续休、签收队友五人分工的训练分级表，晚训40分钟到点即停。'
            '复评全绿，四组标准恢复测试首拳5.7/5.3/5.0/4.9吨，花晓晴拆出锁肩弹臂与低桩外八步，'
            '又见赛前公开冲击状态抽检公告，写下UNIQUE_TAIL_HOOK“还在藏”。'
        )
        novel_memory.write_json(self.root / 'memory' / 'chapter_cards' / '000010.json', {
            'chapter': 10, 'title': '测试卡', 'summary': long_summary,
            'state_changes': [{'note': '这是一条特别长的状态变更记录用来检验短项截断是否落在标点处而不是硬切' * 3}],
            'open_questions': [],
        })
        v0, v1, v2 = cb._ctx_cards(self.root, 10, 6, novel_memory.load_config(self.root), False)[0]
        self.assertIn('UNIQUE_TAIL_HOOK', v1)
        self.assertIn('UNIQUE_TAIL_HOOK', v2)
        self.assertNotIn('5.0/\n', v1)
        self.assertNotIn('5.0/\n', v2)
        for line in v1.splitlines() + v2.splitlines():
            if line.startswith('- 第10章'):
                self.assertTrue(line.endswith('。') or line.endswith('…'), line)
        item = cb._short_item(long_summary, 60)
        self.assertTrue(item.endswith('…'))
        self.assertLessEqual(len(item), 81)
        raw_cut = _summary_excerpt('无标点长串' * 60, 40)
        self.assertTrue(raw_cut.endswith('…'))
        q = _summary_excerpt('第一段完整结束。她低声说：“左边；膝盖内收，外八碾步”，又见赛前抽检公告，写下“还在藏”。' + '补一句凑长。' * 30, 60)
        self.assertIn('又见赛前抽检公告', q)
        q2 = _summary_excerpt('起句完毕背景说明充分交代清楚。更多细节补充继续拉长文本。她记：“肩不沉；膝盖内收”，又见公告写下“还在藏”。', 45)
        self.assertEqual(q2, '起句完毕背景说明充分交代清楚。更多细节补充继续拉长文本。……又见公告写下“还在藏”。')


    def test_short_replies_not_penalized_and_dialog_hints_catch_robotic_lines(self) -> None:
        from novel_mem.qc import chapter_qc_metrics, dialog_style_hints
        m = chapter_qc_metrics(['# 标题'] + ['“嗯。”', '“好。”', '“知道了。”'] * 20, 2000, 3000)
        self.assertEqual(m['flavor_dlg'], 0)
        bad = '裴照夜说，“你好。你的第二局录像，我看了。我一胜一负，靠两次逼退排一号位，不算干净。你在第二局临时改出了模型外的新招，二号种子不亏。正赛若碰面，我会把模型修得更厚。”'
        good = '“我今早刚改过推演。还是把那口假呼吸当真了。这场我输得服气。刚才那式留好，下回我再领教。”'
        self.assertTrue(dialog_style_hints([bad]))
        self.assertEqual(dialog_style_hints([good]), [])

    def test_people_compact_lines_carry_speech_style(self) -> None:
        from novel_mem.context_build import _ctx_people
        self.make_valid_project(8)
        p = self.root / 'memory' / 'characters' / 'CH-0001.json'
        d = json.loads(p.read_text(encoding='utf-8'))
        d['speech_style'] = '极短口语，不解释不列清单'
        novel_memory.write_json(p, d)
        p2 = self.root / 'memory' / 'characters' / 'CH-0002.json'
        d2 = dict(d, id='CH-0002', name='测试乙')
        novel_memory.write_json(p2, d2)
        _, _, _, pver = _ctx_people(self.root, [], None, ['CH-0001', 'CH-0002'], [], novel_memory.load_config(self.root), False, False)
        self.assertIn('口吻：', pver[2])
        self.assertIn('不列清单', pver[2])
