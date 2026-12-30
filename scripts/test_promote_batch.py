from __future__ import annotations
from nm_test_support import *
from contextlib import redirect_stderr, redirect_stdout
import io as _io


def _all_files_bytes(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}


class PromoteBatchTests(NmCoreFixtures, unittest.TestCase):

    def _seed_fs_outline_snapshot(self) -> None:
        loop = {
            'id': 'FS-0001', 'type': 'foreshadowing', 'status': 'open', 'fact_status': 'canon_text',
            'surface_meaning': '楚不见左肩旧伤隐患', 'true_meaning': '伏笔真相', 'truth_status': 'planned',
            'setup_event_ids': ['EV-000001-01'], 'development_event_ids': [], 'payoff_event_id': None,
            'notes': '初始埋设',
        }
        (self.root / 'memory' / 'foreshadowing.jsonl').write_text(json.dumps(loop, ensure_ascii=False) + '\n', encoding='utf-8')
        (self.root / 'outlines').mkdir(exist_ok=True)
        (self.root / 'outlines' / '细纲.md').write_text(
            '| 章 | 名 | 状态 |\n|---|---|---|\n'
            '| 1 | A | `canon_text` |\n| 2 | B | `canon_text` |\n'
            '| 3 | C | `planned` |\n| 4 | D | `draft` |\n| 5 | E | `planned` |\n| 6 | F | `planned` |\n',
            encoding='utf-8',
        )
        novel_memory.write_json(self.root / 'memory' / 'state' / '000002.json', {
            'chapter': 2, 'status': 'canon_text', 'time': '旧时间',
            'competition': {'keep': 1, 'score': 6}, 'pending_loops': ['FS-0001'],
        })

    def _write_drafts_345(self) -> list[Path]:
        ddir = self.root / 'drafts' / '第3-5章'
        ddir.mkdir(parents=True, exist_ok=True)
        t3 = (
            '# 第三章\u3000药浴初醒\n\n'
            '戈娅把回气散递给楚不见，两人站在校医室窗前。\n\n'
            '回气散是用星草熬成的药末，能缓解肌肉酸痛。\n\n'
            '楚不见喝下后活动左肩，点头记下用法。\n'
        )
        t4 = (
            '# 第四章\u3000楼道试手\n\n'
            '戈娅在楼道拦住楚不见，要比一场短拳。\n\n'
            '楚不见\n'
            '只退了半步便稳住重心。\n\n'
            '两人约好明日再上擂台。\n'
        )
        t5 = (
            '# 第五章\u3000旧伤查明\n\n'
            '沈医生复查确认左肩隐患已除，戈娅也在场。\n\n'
            '楚不见把结论写进训练簿，转身离开诊室。\n'
        )
        p3 = ddir / '第3章.md'
        p45 = ddir / '第4-5章.md'
        p3.write_text(t3, encoding='utf-8')
        p45.write_text(t4 + '\n' + t5, encoding='utf-8')
        return [p3, p45]

    def _batch_spec(self) -> dict:
        return {
            'character_profiles': {
                '戈娅': {'aliases': ['阿娅'], 'speech_style': '直爽', 'profile': {'origin': '矿区人族'}},
            },
            'chapters': [
                {
                    'chapter': 3,
                    'chapter_file': 'drafts/第3-5章/第3章.md',
                    'summary': '楚不见在戈娅帮助下服用回气散缓解肩酸，开始复健。',
                    'time_start': '10月20日早', 'time_end': '10月20日午',
                    'events': [
                        {'fact': '戈娅给楚不见回气散', 'quote': '戈娅把回气散递给楚不见', 'tags': ['用药']},
                        {'fact': '楚不见了解回气散效用并记下用法', 'quote': '回气散是用星草熬成的药末', 'causes': [1]},
                    ],
                    'characters': {
                        '楚不见': {'location': '校医室', 'injury': '左肩酸缓解', 'source_event_ids': [2]},
                        '戈娅': {'goal': '陪楚不见复健'},
                    },
                    'knowledge_changes': [
                        {'character': '楚不见', 'about_event_id': 1, 'note': '知戈娅懂药性'},
                    ],
                    'new_terms': [
                        {'term': '回气散', 'reader_definition': '用星草熬制、缓解肌肉酸痛的恢复药末。', 'quote': '回气散是用星草熬成的药末，能缓解肌肉酸痛。'},
                    ],
                    'foreshadowing': {'FS-0001': {'note': '肩酸出现，隐患初显', 'events': [1]}},
                },
                {
                    'chapter': 4,
                    'summary': '戈娅与楚不见试手，楚不见跨段稳住重心，两人约好再上擂台。',
                    'participants': ['楚不见', '阿娅'],
                    'events': [
                        {'fact': '楚不见在楼道试手中稳住重心', 'quote': '楚不见\n只退了半步便稳住重心。', 'participants': ['楚不见']},
                    ],
                    'characters': {'楚不见': {'location': '楼道'}},
                    'foreshadowing': {'FS-0001': '试手未见恶化'},
                },
                {
                    'chapter': 5,
                    'summary': '沈医生确认左肩隐患已除，楚不见记录结论离开诊室。',
                    'events': [
                        {'fact': '沈医生确认左肩隐患已除', 'quote': '沈医生复查确认左肩隐患已除', 'participants': ['楚不见']},
                    ],
                    'foreshadowing': {'FS-0001': {'note': '隐患已查明并解除', 'status': 'resolved', 'payoff_event_id': 1}},
                },
            ],
            'snapshot': {'time': '10月22日午后', 'competition': {'score': 12}},
        }

    def test_promote_batch_full_pipeline_and_auto_derivation(self) -> None:
        self.make_valid_project(2)
        self._seed_fs_outline_snapshot()
        p3, p45 = self._write_drafts_345()
        ctx_dir = self.root / 'context'
        (ctx_dir / '第3章_基础上下文.md').write_text('旧缓存', encoding='utf-8')
        (ctx_dir / '盲读审校包_第3-5章.md').write_text('旧盲包', encoding='utf-8')
        spec = self._batch_spec()
        spec['chapters'][0]['characters']['楚不见']['ties'] = ['FS-0001 左肩隐患待查', '与戈娅约定复健']
        in_p = self.root / 'drafts' / 'batch_input.json'
        in_p.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding='utf-8')

        res = novel_memory.promote_batch(self.root, in_p)

        self._assert_full_results(res)

    def _assert_full_results(self, res) -> None:
        in_p = self.root / 'drafts' / 'batch_input.json'
        p3 = self.root / 'drafts' / '第3-5章' / '第3章.md'
        p45 = self.root / 'drafts' / '第3-5章' / '第4-5章.md'
        ctx_dir = self.root / 'context'
        self.assertEqual([3, 4, 5], res['promoted'])
        self.assertEqual({'戈娅': 'CH-0002'}, res['created_characters'])
        self.assertEqual(0, res['validate_errors'])
        self.assertEqual(0, res['validate_warnings'], 'validate 应 0 警告')
        self.assertFalse(in_p.exists(), '成功默认删除输入清单')
        self.assertFalse(p3.exists() or p45.exists(), '已定稿草稿应被删除')
        self.assertFalse((self.root / 'drafts' / '第3-5章').exists(), '空草稿子目录应被清理')
        self.assertFalse((ctx_dir / '第3章_基础上下文.md').exists())
        self.assertFalse((ctx_dir / '盲读审校包_第3-5章.md').exists())
        ctx_next = ctx_dir / '第6-8章_基础上下文.md'
        self.assertTrue(ctx_next.is_file() and ctx_next.stat().st_size > 500)
        ctx_text = ctx_next.read_text(encoding='utf-8')
        self.assertTrue(ctx_text.startswith('# 第6—8章批量基础上下文'), ctx_text[:80])
        self.assertIn('## 本批章节与后续细纲衔接', ctx_text)
        self.assertEqual([ctx_next], sorted(ctx_dir.glob('*.md')), 'context/ 应只留 1 份下一批共享上下文')

        expected_quotes = {
            3: ['戈娅把回气散递给楚不见', '回气散是用星草熬成的药末'],
            4: ['楚不见\n只退了半步便稳住重心。'],
            5: ['沈医生复查确认左肩隐患已除'],
        }
        for ch, exp_qs in expected_quotes.items():
            ms = novel_memory.chapter_path(self.root, ch)
            self.assertTrue(ms.is_file())
            card = json.loads((self.root / 'memory' / 'chapter_cards' / f'{ch:06d}.json').read_text(encoding='utf-8'))
            self.assertEqual('canon_text', card['status'])
            self.assertEqual(len(exp_qs), len(card['events']))
            lines = [l for l in ms.read_text(encoding='utf-8').splitlines() if l.strip()]
            for e, exp_q in zip(card['events'], exp_qs):
                src = e['source']
                self.assertEqual('canon_text', e['status'])
                self.assertEqual(''.join(exp_q.split()), ''.join(src['quote'].split()))
                joined = '\n'.join(lines[src['paragraphs'][0] - 1:src['paragraphs'][-1]])
                self.assertIn(''.join(exp_q.split()), ''.join(joined.split()))

        card3 = json.loads((self.root / 'memory' / 'chapter_cards' / '000003.json').read_text(encoding='utf-8'))
        self.assertEqual('药浴初醒', card3['title'])
        self.assertEqual('EV-000003-01', card3['events'][1]['causes'][0])
        self.assertIn('戈娅把回气散递给楚不见', card3['events'][0]['source']['quote'])
        self.assertEqual(['EV-000003-02'], card3['state_changes'][0]['source_event_ids'])
        fields3 = [sc['field'] for sc in card3['state_changes'] if sc['entity_id'] == 'CH-0001']
        self.assertEqual(sorted(set(fields3)), sorted(fields3), 'state_changes 不应重复')
        self.assertEqual('CH-0001', card3['knowledge_changes'][0]['character_id'])
        self.assertEqual('EV-000003-01', card3['knowledge_changes'][0]['about_event_id'])

        char1 = json.loads((self.root / 'memory' / 'characters' / 'CH-0001.json').read_text(encoding='utf-8'))
        self.assertEqual(5, char1['last_appearance'])
        self.assertEqual('楼道', char1['current_state']['location'])
        self.assertEqual(['与戈娅约定复健'], char1['unresolved_ties'], 'resolved 伏笔牵挂自动清理')
        sc1_ch3 = [h for h in char1['state_history'] if h['chapter'] == 3 and h['field'] == 'location']
        self.assertEqual(1, len(sc1_ch3), 'state_history 每字段每章只派生一条')
        self.assertEqual(1, sum(1 for k in char1['knowledge'] if k.get('about_event_id') == 'EV-000003-01'))

        char2 = json.loads((self.root / 'memory' / 'characters' / 'CH-0002.json').read_text(encoding='utf-8'))
        self.assertEqual('戈娅', char2['name'])
        self.assertEqual(3, char2['first_appearance'])
        self.assertEqual(5, char2['last_appearance'])
        self.assertIn('阿娅', char2['aliases'])
        self.assertEqual('canon_text', char2['status'])

        evs = self.read_events_lines()
        ev_map = {e['id']: e for e in evs}
        self.assertEqual('current', ev_map['EV-000003-01'].get('currency', 'current'))
        self.assertEqual('persistent', ev_map['EV-000003-01'].get('durability'))
        self.assertEqual('current', ev_map['EV-000003-01'].get('currency'))
        self.assertEqual([], ev_map['EV-000003-01'].get('supersedes'))
        card3_ev = {e['id']: e for e in card3['events']}
        self.assertEqual('persistent', card3_ev['EV-000003-01'].get('durability'))
        self.assertEqual([], card3_ev['EV-000003-01'].get('supersedes'))
        fs = [json.loads(l) for l in (self.root / 'memory' / 'foreshadowing.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()][0]
        self.assertEqual('resolved', fs['status'])
        self.assertEqual('EV-000005-01', fs['payoff_event_id'])
        self.assertIn('EV-000003-01', fs['development_event_ids'])

        terms = self.read_terms()
        self.assertEqual(1, len(terms))
        self.assertEqual('回气散', terms[0]['term'])
        self.assertEqual(3, terms[0]['first_appearance']['chapter'])
        self.assertEqual([2, 2], terms[0]['first_appearance']['paragraphs'])
        self.assertEqual([3, 3], terms[0]['explanation']['paragraphs'])

        snap = json.loads((self.root / 'memory' / 'state' / '000005.json').read_text(encoding='utf-8'))
        self.assertEqual({'keep': 1, 'score': 12}, snap['competition'])
        self.assertEqual('10月22日午后', snap['time'])
        self.assertNotIn('FS-0001', snap['pending_loops'])

        sums = sorted(p.name for p in (self.root / 'memory' / 'summaries').glob('*.md'))
        self.assertIn('000001-000005.md', sums)
        sum_text = (self.root / 'memory' / 'summaries' / '000001-000005.md').read_text(encoding='utf-8')
        self.assertIn('楚不见在戈娅帮助下服用回气散', sum_text)
        self.assertIn('FS-0001(resolved)', sum_text)

        op_text = (self.root / 'outlines' / '细纲.md').read_text(encoding='utf-8')
        self.assertIn('| 3 | C | `canon_text` |', op_text)
        self.assertIn('| 4 | D | `canon_text` |', op_text)
        self.assertIn('| 5 | E | `canon_text` |', op_text)
        self.assertIn('| 6 | F | `planned` |', op_text)

    def test_cross_paragraph_quote_and_omitted_participants_and_chapter_file(self) -> None:
        self.make_valid_project(1)
        ddir = self.root / 'drafts' / 'auto'
        ddir.mkdir(parents=True)
        (ddir / '第2章.md').write_text('# 第二章\u3000自动定位\n\n楚不见抬头看向窗外。\n\n雨滴落在玻璃上。\n', encoding='utf-8')
        spec = {'chapters': [{'chapter': 2, 'events': [{'fact': '楚不见望雨', 'quote': '楚不见抬头看向窗外。\n\n雨滴落在玻璃上。'}]}], 'context_span': 1}
        res = novel_memory.promote_batch(self.root, spec, keep_input=True)
        self.assertEqual([2], res['promoted'])
        self.assertTrue((self.root / 'context' / '第3章_基础上下文.md').is_file(), 'context_span=1 时应生成单章包')
        card = json.loads((self.root / 'memory' / 'chapter_cards' / '000002.json').read_text(encoding='utf-8'))
        self.assertEqual('自动定位', card['title'])
        self.assertEqual(['CH-0001'], card['participants'])
        self.assertEqual([2, 3], card['events'][0]['source']['paragraphs'])

    def test_failure_on_ch3_rolls_back_ch2_and_all_bytes(self) -> None:
        self.make_valid_project(1)
        self._seed_fs_outline_snapshot()
        p2 = self.root / 'drafts' / 'ch2.md'
        p3 = self.root / 'drafts' / 'ch3.md'
        p2.write_text('# 第二章\u3000A\n\n楚不见正常出拳。\n', encoding='utf-8')
        p3.write_text('# 第三章\u3000B\n\n楚不见继续出拳。\n', encoding='utf-8')
        in_p = self.root / 'drafts' / 'batch.json'
        spec = {
            'chapters': [
                {'chapter': 2, 'events': [{'fact': '正常事件2', 'quote': '楚不见正常出拳。'}], 'characters': {'楚不见': {'location': '拳馆'}}},
                {'chapter': 3, 'events': [{'fact': '坏事件3', 'quote': '楚不见继续出拳。'}], 'state_changes': [{'entity_id': 'CH-0001', 'field': 'x', 'after': 1, 'source_event_ids': ['EV-999999-99']}]},
            ],
        }
        in_p.write_text(json.dumps(spec, ensure_ascii=False), encoding='utf-8')
        before = _all_files_bytes(self.root)
        with self.assertRaises(ValueError):
            novel_memory.promote_batch(self.root, in_p)
        after = _all_files_bytes(self.root)
        self.assertEqual(before, after, '整批回滚后所有文件字节与目录必须完全复原')
        self.assertFalse(novel_memory.chapter_path(self.root, 2).exists())

    def test_failure_on_missing_quote_and_ties_over_limit_leave_no_trace(self) -> None:
        self.make_valid_project(1)
        d = self.root / 'drafts' / 'ch2.md'
        d.write_text('# 第二章\u3000A\n\n楚不见站在场边。\n', encoding='utf-8')
        before = _all_files_bytes(self.root)
        bad_quote = {'chapters': [{'chapter': 2, 'events': [{'fact': 'x', 'quote': '根本不存在的原句……省略'}]}]}
        with self.assertRaises(ValueError):
            novel_memory.promote_batch(self.root, bad_quote)
        many_ties = {'chapters': [{'chapter': 2, 'events': [{'fact': 'x', 'quote': '楚不见站在场边。'}], 'characters': {'楚不见': {'ties': [f'牵挂{i}' for i in range(10)]}}}]}
        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_batch(self.root, many_ties)
        self.assertIn('unresolved_ties', str(ctx.exception))
        self.assertEqual(before, _all_files_bytes(self.root))

    def test_coined_term_gate_still_enforced_in_batch(self) -> None:
        self.make_valid_project(1)
        d = self.root / 'drafts' / 'ch2.md'
        d.write_text('# 第二章\u3000A\n\n他服下玄冰髓。\n', encoding='utf-8')
        before = _all_files_bytes(self.root)
        spec = {'chapters': [{'chapter': 2, 'events': [{'fact': '服玄冰髓', 'quote': '他服下玄冰髓。'}]}]}
        with self.assertRaises(ValueError) as ctx:
            novel_memory.promote_batch(self.root, spec)
        self.assertIn('私造', str(ctx.exception))
        self.assertEqual(before, _all_files_bytes(self.root))

    def test_cli_promote_batch_and_flags(self) -> None:
        self.make_valid_project(1)
        d = self.root / 'drafts' / 'ch2.md'
        d.write_text('# 第二章\u3000A\n\n楚不见收拳离开。\n', encoding='utf-8')
        in_p = self.root / 'drafts' / 'in.json'
        in_p.write_text(json.dumps({'chapters': [{'chapter': 2, 'chapter_file': 'drafts/ch2.md', 'events': [{'fact': '收拳离开', 'quote': '楚不见收拳离开。'}]}]}, ensure_ascii=False), encoding='utf-8')
        from novel_mem.cli import main
        buf_out, buf_err = _io.StringIO(), _io.StringIO()
        argv = ['novel_memory.py', 'promote-batch', str(self.root), '--input', str(in_p), '--keep-input', '--keep-drafts', '--no-context']
        with mock.patch('sys.argv', argv), redirect_stdout(buf_out), redirect_stderr(buf_err):
            code = main()
        self.assertEqual(0, code, buf_out.getvalue() + buf_err.getvalue())
        self.assertIn('批量定稿完成：第 2 章', buf_out.getvalue())
        self.assertTrue(in_p.exists())
        self.assertTrue(d.exists())
        self.assertTrue(novel_memory.chapter_path(self.root, 2).is_file())
