from __future__ import annotations
from nm_test_support import *


class StyleAndRecentCtxTests(NmCoreFixtures, unittest.TestCase):

    def _baseline_prose(self, ch: int) -> str:
        # 无对白、少感叹、长句长段：与干净战斗/对白草稿形成明显文风差，用于触发偏离
        para = (
            f'训练场里的灯光沿着白色标线一寸一寸铺展开来第{ch}组队员按照既定节奏调整呼吸核对脚下站位，'
            f'场边的记录员低头核对每一组器械刻度并把异常数值仔细登记在纸质台账上以备赛后复盘调用，'
            f'整个场馆除了规律的脚步声与器械碰撞声之外听不到多余的交谈或者惊呼。'
        )
        return f'# 第{ch}章　基线\n\n' + '\n\n'.join([para] * 10) + '\n'

    def _write_canon_baseline(self, count: int = 6) -> None:
        for ch in range(1, count + 1):
            novel_memory.chapter_path(self.root, ch).write_text(self._baseline_prose(ch), encoding='utf-8')

    def _clean_dialog_draft(self, ch: int, title: str, fname: str) -> Path:
        paras = []
        for i in range(40):
            if i % 2 == 0:
                paras.append(f'训练场第{i + 1}区里众人稳步往前推进，脚下却很扎实，灯光照着白线。林青抬头望向第{i + 1}处标线开口道：“大家跟上别掉队，先把呼吸稳住再往前走。”')
            else:
                paras.append(f'四周第{i + 1}排看台响起整齐的脚步声，场内掌声和欢呼不断。贺岩把外套搭在第{i + 1}号栏杆上笑着说：“配合比昨天顺多了，再来一轮我也不嫌累。”')
        paras.append('最后一页记录已经写好，剩下的准备工夫却来不及了，他明白前面的路只能靠自己，必须拿下下一场胜利！')
        p = self.root / 'drafts' / fname
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f'# {title}\n\n' + '\n\n'.join(paras) + '\n', encoding='utf-8')
        return p

    def test_style_features_newline_split_and_curly_quotes(self) -> None:
        text = (
            '# 第一章　测试\n\n'
            '他沿着跑道慢慢往前走去。\n\n'
            '她站在终点线旁边安静地等着他回来。\n\n'
            '“你今天比昨天快了整整两秒呢。”她笑着说。\n\n'
            '风从看台的缺口吹进来有点凉。'
        )
        f = novel_memory.style_features_from_text(text)
        # 4 个有效句段：8、13、14（引号内）、10 左右，均值应在 10—16 之间而非被 \n 二次切半
        self.assertGreater(f['avg_sent_len'], 9.0)
        self.assertLess(f['avg_sent_len'], 18.0)
        self.assertGreater(f['dialog_ratio'], 0.2)
        ex_text = '他猛地回头喊道：“快闪开！前面有危险！”\n\n人群顿时乱成一团。'
        fe = novel_memory.style_features_from_text(ex_text)
        self.assertGreater(fe['exclaim_per_100'], 5.0)

    def test_style_baseline_window_and_tolerance_rules(self) -> None:
        self._write_canon_baseline(8)
        # 第 9 章放入正史目录但晚于本批起始章，基线必须排除第 9 章
        novel_memory.chapter_path(self.root, 9).write_text('# 第九章　未来\n\n短句！短句！短句！\n', encoding='utf-8')
        b = novel_memory.build_style_baseline(self.root, novel_memory.load_config(self.root), 9, ref_chapters=5)
        self.assertIsNotNone(b)
        self.assertEqual([4, 5, 6, 7, 8], b['chapters'])
        f, warns = novel_memory.compare_style_to_baseline(self._baseline_prose(99), b)
        self.assertEqual([], warns, warns)
        self.assertIn('avg_sent_len', f)
        _f2, warns2 = novel_memory.compare_style_to_baseline('短！\n\n炸！\n\n杀！\n', b)
        self.assertTrue(warns2)
        self.assertIsNone(novel_memory.build_style_baseline(self.root, novel_memory.load_config(self.root), 1))

    def test_check_draft_style_soft_strict_and_no_style(self) -> None:
        self._write_canon_baseline(6)
        d1 = self._clean_dialog_draft(7, '第七章　对白测试', '第7章.md')
        s_def, r_def = novel_memory.run_check_draft(self.root, [d1])
        self.assertTrue(s_def['ok'], msg=r_def)
        self.assertFalse(s_def['style_strict'])
        self.assertTrue(s_def['chapter_results'][0]['style_warnings'])
        self.assertIn('文风基线对照', r_def)
        self.assertIn('软提醒模式', r_def)
        self.assertIn('逐条三态裁决', r_def)
        self.assertIn('须逐条裁决', r_def)
        self.assertIn('容差', r_def)

        s_strict, r_strict = novel_memory.run_check_draft(self.root, [d1], style_strict=True)
        self.assertFalse(s_strict['ok'])
        self.assertTrue(any('文风偏离基线' in x for x in s_strict['hard_issues']))
        self.assertIn('硬拦模式', r_strict)

        # config 级 style_strict=true 默认硬拦，显式 style_strict=False 可覆盖
        cfg_p = self.root / 'memory' / 'project.json'
        cfg = json.loads(cfg_p.read_text(encoding='utf-8'))
        cfg['style_strict'] = True
        novel_memory.write_json(cfg_p, cfg)
        s_cfg, _ = novel_memory.run_check_draft(self.root, [d1])
        self.assertFalse(s_cfg['ok'])
        s_ov, _ = novel_memory.run_check_draft(self.root, [d1], style_strict=False)
        self.assertTrue(s_ov['ok'])

        s_off, r_off = novel_memory.run_check_draft(self.root, [d1], no_style=True)
        self.assertTrue(s_off['ok'])
        self.assertEqual([], s_off['chapter_results'][0]['style_warnings'])
        self.assertIn('--no-style 跳过', r_off)

    def test_check_draft_style_baseline_ignores_later_or_batch_chapters(self) -> None:
        self._write_canon_baseline(6)
        # 第 7、8 章也在 manuscript 中（模拟补写中间章或章号跳跃），审第 7、8 章草稿时基线只能取 <7
        novel_memory.chapter_path(self.root, 8).write_text(self._baseline_prose(8), encoding='utf-8')
        novel_memory.chapter_path(self.root, 7).write_text('短！\n\n炸！\n', encoding='utf-8')
        d7 = self._clean_dialog_draft(7, '第七章　重写稿', '第7章新.md')
        d8 = self._clean_dialog_draft(8, '第八章　重写稿', '第8章新.md')
        s, _ = novel_memory.run_check_draft(self.root, [d7, d8], style_ref_chapters=3)
        self.assertEqual([4, 5, 6], s['style_baseline']['chapters'])

    def test_check_draft_cli_style_flags(self) -> None:
        self._write_canon_baseline(5)
        d1 = self._clean_dialog_draft(6, '第六章　命令行', 'cli6.md')
        with mock.patch('sys.argv', ['novel_memory.py', 'check-draft', str(self.root), '--draft', str(d1), '--style-strict', '--strict']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(1, novel_memory.main())
        with mock.patch('sys.argv', ['novel_memory.py', 'check-draft', str(self.root), '--draft', str(d1), '--no-style', '--strict']), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, novel_memory.main())

    def test_build_context_recent_full_default_zero_and_excerpts(self) -> None:
        self.make_valid_project(6)
        for n in (4, 5, 6):
            head = f'CH{n}_HEAD_FULL_MARK'
            tail = f'CH{n}_TAIL_MARK'
            filler = ('中间过渡段描写天色与脚步变化。' * 5 + '\n\n') * 30
            novel_memory.chapter_path(self.root, n).write_text(f'# 第{n}章\n\n{head}\n\n{filler}\n\n{tail}\n', encoding='utf-8')
        kw = ['不存在的检索关键词XYZ']
        ctx_def = novel_memory.build_context(self.root, 7, [], kw, budget=0)
        self.assertIn('CH5_HEAD_FULL_MARK', ctx_def)
        self.assertIn('CH6_HEAD_FULL_MARK', ctx_def)
        self.assertNotIn('CH4_HEAD_FULL_MARK', ctx_def)

        ctx_zero = novel_memory.build_context(self.root, 7, [], kw, budget=0, recent_full=0)
        self.assertNotIn('CH6_HEAD_FULL_MARK', ctx_zero)
        self.assertIn('CH6_TAIL_MARK', ctx_zero)

        ctx_1 = novel_memory.build_context(self.root, 7, [], kw, budget=0, recent_full=1)
        self.assertNotIn('CH5_HEAD_FULL_MARK', ctx_1)
        self.assertIn('CH6_HEAD_FULL_MARK', ctx_1)

    def test_build_context_dialog_style_pinned_no_duplicate_and_budget_cap(self) -> None:
        self._make_big_context_project()
        ds_body = '说话短促，留白多，不靠喊叫来撑气势。' * 30 + 'DIALOG_STYLE_UNIQUE_MARK'
        (self.root / 'memory' / 'world' / '对话风格.md').write_text('# 对话风格\n\n## 角色口吻总则\n' + ds_body + '\n', encoding='utf-8')
        ctx = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'], budget=16000)
        self.assertLessEqual(len(ctx), 16000)
        self.assertIn('DIALOG_STYLE_UNIQUE_MARK', ctx)
        self.assertEqual(1, ctx.count('DIALOG_STYLE_UNIQUE_MARK'))
        self.assertEqual(1, ctx.count('## 角色对话风格'))
        # 预算紧到装不下全文时允许降级正史，但常驻对话风格不降级
        tight = novel_memory.build_context(self.root, 9, ['CH-0001'], ['联赛资格'], budget=9500)
        self.assertLessEqual(len(tight), 9500)
        self.assertIn('DIALOG_STYLE_UNIQUE_MARK', tight)

    def test_build_context_dialog_style_respects_only_world_and_full(self) -> None:
        self.make_valid_project(3)
        (self.root / 'memory' / 'world' / '对话风格.md').write_text('# 对话风格\n\nPIN_DS_LINE\n', encoding='utf-8')
        (self.root / 'memory' / 'world' / '力量规则.md').write_text('# 力量规则\n\n## 淬体规则\n力量规则正文。\n', encoding='utf-8')
        only_other = novel_memory.build_context(self.root, 4, [], [], only_world=['力量规则'], budget=0)
        self.assertNotIn('PIN_DS_LINE', only_other)
        full_ctx = novel_memory.build_context(self.root, 4, [], [], full=True, budget=0)
        self.assertIn('PIN_DS_LINE', full_ctx)
        self.assertEqual(1, full_ctx.count('PIN_DS_LINE'))

    def test_recent_full_cli_flag(self) -> None:
        self.make_valid_project(4)
        for n in (3, 4):
            novel_memory.chapter_path(self.root, n).write_text(f'# 第{n}章\n\nHEAD_MARK_CH{n}\n' + ('正文铺陈句。' * 800) + '\n', encoding='utf-8')
        out = self.root / 'context' / 'cli_ctx.md'
        with mock.patch('sys.argv', ['novel_memory.py', 'build-context', str(self.root), '--chapter', '5', '--recent-full', '0', '--budget', '0', '--output', str(out)]), contextlib.redirect_stdout(io.StringIO()):
            rc = novel_memory.main()
        self.assertEqual(0, rc)
        self.assertNotIn('HEAD_MARK_CH4', out.read_text(encoding='utf-8'))
