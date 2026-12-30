from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .context_sections import _fit_blocks_to_budget, _item_text, _short_item, _short_plain, _summary_excerpt, _top_level_section_sizes, annotate_loop, char_sort_key, collect_cover_summaries, compact_character, compact_loop, compact_value_map, format_character_compact_lines, format_event_compact, matching_event, resolve_characters, select_world_lines, source_excerpts, speech_brief, state_summary_line, world_index_only_lines
from .io import chapter_path, compact_json, estimate_tokens, iter_jsonl, load_config, load_json, markdown_json, normalize_space, parse_outline_rows, read_text
from .terms import inspect_terms
from .terms_report import build_term_context_section
from .lifecycle import EVENT_LIFECYCLE_NOTE, event_active_default, merge_character_with_cold, parse_event_recalls, summary_nav_line
from .style import style_anchor_excerpt_versions

def _ctx_outline_kw(root, config, chapter, end_chapter, lookahead, keywords, is_batch):
    t_reports, _, _, t_unintro_cands = inspect_terms(root, config)
    outline_rows = parse_outline_rows(root)
    selected_rows = [r for r in outline_rows if chapter - 1 <= r['chapter'] <= end_chapter + lookahead]
    target_rows = [r for r in outline_rows if chapter <= r['chapter'] <= end_chapter]
    outline_target_text = '\n'.join((r['line'] for r in target_rows))
    kw_eff: list[str] = list(keywords or [])
    for tr in t_reports:
        for needle in [tr['term']] + list(tr.get('aliases') or []):
            if needle and needle in outline_target_text and (needle not in kw_eff):
                kw_eff.append(needle)
    char_dir_pre = root / 'memory' / 'characters'
    auto_char_ids: list[str] = []
    if char_dir_pre.is_dir():
        for cf in sorted(char_dir_pre.glob('*.json')):
            try:
                rec = load_json(cf)
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict):
                continue
            for nm in [rec.get('name')] + list(rec.get('aliases') or []):
                if isinstance(nm, str) and len(nm) >= 2 and (nm in outline_target_text):
                    if nm not in kw_eff:
                        kw_eff.append(nm)
                    if rec.get('id') and str(rec['id']) not in auto_char_ids:
                        auto_char_ids.append(str(rec['id']))
                    break
    keywords = kw_eff
    outline_heading = '## 本批章节与后续细纲衔接（本批各章及后续 planned 行前瞻窗口）' if is_batch else '## 本章与后续细纲衔接（本章及后续 planned 行前瞻窗口）'
    outline_lines: list[str] = [outline_heading, '']
    if selected_rows:
        by_file: dict[str, list[dict[str, Any]]] = {}
        for r in selected_rows:
            by_file.setdefault(r['path'], []).append(r)
        for rel_path, rlist in by_file.items():
            outline_lines.append(f'### {rel_path}（第 {max(1, chapter - 1)}—{end_chapter + lookahead} 章行；canon_text 仅索引，draft/planned 为未来计划）')
            outline_lines.append('')
            for r in sorted(rlist, key=lambda x: (x['line_no'], x['chapter'])):
                outline_lines.append(r['line'])
            outline_lines.append('')
    else:
        outline_lines.extend(['未在 outlines/ 找到对应区间的细纲表行（可能细纲格式非表格或尚未建立）。', ''])
    return (t_reports, outline_lines, outline_target_text, keywords, auto_char_ids, t_unintro_cands)

def _ctx_world_terms(root, config, keywords, outline_target_text, t_reports, t_unintro_cands, full, full_world, only_world, chapter, end_chapter, lookahead):
    world_lines = ['## 世界规则与写作约束（按本章相关性展开；完整原文按文件路径定点回查）', '']
    target_terms = [r['term'] for r in t_reports if r['term'] in outline_target_text]
    target_terms += [a for r in t_reports for a in r['aliases'] if a and a in outline_target_text]
    world_lines.extend(select_world_lines(root, config, keywords, outline_target_text, extra_terms=target_terms, full_world=bool(full or full_world), only_world=only_world))
    terms_v0_l = ['## 术语与名词首现解释（防止“作者懂、读者不懂”）', '> 铁律：设定名词首次写给读者时必须同段/就近段自然解释“是什么、用途/代价”；跨章或不解释须 author_approved=true。']
    _kws = [k for k in keywords if k]
    def _kw_hit(r: dict[str, Any]) -> bool:
        hay = r['term'] + ' ' + ' '.join(r['aliases']) + ' ' + r['reader_definition']
        return any((k in hay for k in _kws))
    _eff_la = lookahead + (end_chapter - chapter)
    _un = [r for r in t_reports if r['status_label'] == 'unintroduced']
    _un.sort(key=lambda r: (0 if _kw_hit(r) else 1, 0 if isinstance(r['intro_plan_chapter'], int) and chapter - 2 <= r['intro_plan_chapter'] <= chapter + _eff_la else 1, r['intro_plan_chapter'] if isinstance(r['intro_plan_chapter'], int) else 999999, r['term']))
    terms_v0_l.append('### 未介绍已登记术语（本章写出须配首现解释）')
    if _un:
        for r in _un[:30]:
            al = f"（别名：{'、'.join(r['aliases'])}）" if r['aliases'] else ''
            pl = f"，计划第{r['intro_plan_chapter']}章" if isinstance(r['intro_plan_chapter'], int) else ''
            terms_v0_l.append(f"- {r['term']}{al}{pl}：{r['reader_definition'] or '（未填定义）'}")
    else:
        terms_v0_l.append('（无）')
    _cs = [c for c in t_unintro_cands if len(c) <= 8 and not any(w in c for w in ('用词', '贴本', '铁律', '红线'))]
    _cs = sorted(_cs, key=lambda c: (0 if any((k in c for k in _kws)) else 1, c))[:12]
    terms_v0_l.append('### 候选未登记名词（正史未用过；首写须判断解释并登记）')
    terms_v0_l.append('、'.join(_cs) if _cs else '（无）')
    _kn = [r for r in t_reports if r['status_label'] in {'explained', 'deferred', 'exempt'} and r['reader_definition']]
    _kn.sort(key=lambda r: (0 if _kw_hit(r) else 1, -(r['first']['chapter'] if r['first'] else 0)))
    terms_v0_l.append('### 已入正史术语速查（用法不得偏离）')
    for r in _kn[:int(config.get('known_terms_in_ctx', 20))]:
        fch = r['first']['chapter'] if r['first'] else '?'
        terms_v0_l.append(f"- {r['term']}（首现第{fch}章）：{r['reader_definition']}")
    if not _kn:
        terms_v0_l.append('（暂无已登记条目）')
    terms_v0 = '\n'.join(terms_v0_l)
    t_kw = set(keywords) | {r['term'] for r in t_reports if r['term'] in outline_target_text}
    t_v1 = [terms_v0.splitlines()[0], '> 精简模式：仅列与本章直接相关/待首现的术语，完整定义速查见 memory/terms.jsonl 与 terms 命令。', '']
    for r in t_reports:
        if r['term'] in t_kw or (r['status_label'] == 'unintroduced' and isinstance(r['intro_plan_chapter'], int) and (abs(r['intro_plan_chapter'] - chapter) <= 3)):
            t_v1.append(f'- {r['term']}（{r['status_label']}）：{r['reader_definition']}')
    t_v1.append('')
    terms_versions = [terms_v0, '\n'.join(t_v1)]
    return (world_lines, terms_versions, target_terms)

def _ctx_summaries(root, previous, full, config):
    sum_head = '## 分层摘要'
    sum_v0: list[str] = [sum_head, '']
    sum_v1: list[str] = [sum_head, '> 精简模式（只留要点，全文按文件路径 Read）：', '']
    sum_v2: list[str] = [sum_head, '']

    def compress_summary(text: str, cap: int) -> str:
        raw_lines = [l for l in text.splitlines() if l.strip()]
        dense = [l for l in raw_lines if l.startswith('- ') or l.startswith('# ') or (not l.startswith('>') and len(l) < 80 and (not l.startswith('|')))]
        body_src = dense if len('\n'.join(dense)) > 300 else raw_lines
        joined = '\n'.join(body_src)
        if len(joined) <= cap:
            return joined
        cut = joined.rfind('\n', 0, cap)
        return joined[:cut if cut > 200 else cap].rstrip()
    summaries, covers_prev = collect_cover_summaries(root, previous)
    fb_note = '（最近已结束区间摘要，其后章节见卡片速览）' if not covers_prev else ''
    if summaries:
        sum_budget = 999999 if full else max(900, int(config.get('summary_max_chars', 2000)))
        main_s, _, main_sp = summaries[0]
        raw_sum = read_text(main_sp).strip()
        sum_path_shown = False
        if full:
            sum_v0.extend([f'### {main_sp.name}{fb_note}', '', raw_sum, ''])
        else:
            ch_lines = [l for l in raw_sum.splitlines() if re.match(r'^- (?:\*\*)?第\d+章', l.strip())]
            if ch_lines:
                main_lines = [f'### {main_sp.name}{fb_note}', '']
                ml = next((l for l in raw_sum.splitlines() if '区间主线' in l), '')
                if ml:
                    ml_txt = re.sub(r'^-\s*\*\*区间主线\*\*[：:]\s*', '', ml.strip())
                    main_lines.append('- 区间主线：' + _short_plain(ml_txt, 130))
                for cl in ch_lines[:12]:
                    body = re.sub(r'^-\s*(?:\*\*)?', '', cl.strip()).replace('**', '')
                    body = re.sub(r'（EV-[^）]+）', '', body)
                    q_s = ''
                    if '｜待核：' in body:
                        body, q_part = body.split('｜待核：', 1)
                        q_s = '｜待核：' + _short_plain(q_part, 24)
                    title_m = re.match(r'(第\d+章《[^》]+》)[：:]\s*(.*)', body)
                    if title_m:
                        main_lines.append(f'- {title_m.group(1)}：{_short_plain(title_m.group(2), 102)}{q_s}')
                    else:
                        main_lines.append('- ' + _short_plain(body + q_s, 118))
                main_lines.append(f'> 全摘要（含各章事件ID清单）：memory/summaries/{main_sp.name}')
                sum_path_shown = True
                sum_v0.extend(main_lines)
            else:
                sum_v0.extend([f'### {main_sp.name}{fb_note}', '', compress_summary(raw_sum, sum_budget), ''])
        if not full and not sum_path_shown:
            sum_v0.append(f'> 原文路径：memory/summaries/{main_sp.name}')
        sum_v1.extend([f'### {main_sp.name}{fb_note}', compress_summary(read_text(main_sp).strip(), 1100), f'（全文：memory/summaries/{main_sp.name}）', ''])
        sum_v2.extend([fb_note + '\n' if fb_note else '', compress_summary(read_text(main_sp).strip(), 680), f'> 区间摘要要点摘录（全文：memory/summaries/{main_sp.name}）', ''])
        if config.get('compact_summary_nav'):
            sum_v0.append('> 其余历史区间摘要见 memory/summaries/（按区间文件名定点 Read）。')
        else:
            nav = summary_nav_line(root, main_sp)
            if nav:
                sum_v0.extend([nav, ''])
            sum_v1.extend([nav, ''])
    else:
        for arr in (sum_v0, sum_v1, sum_v2):
            arr.append('无覆盖上一章的闭区间摘要（见下方最近章节卡速览）。')
        nav = summary_nav_line(root, None)
        if nav:
            sum_v0.extend([nav, ''])
            sum_v1.extend([nav, ''])
    summary_versions = ['\n'.join(sum_v0), '\n'.join(sum_v1), '\n'.join(sum_v2)]
    return summary_versions

def _ctx_recent(root, previous, chapter, config, full, full_recent, recent_full=None):
    recent_head = '## 最近定稿正文'
    recent_v0: list[str] = [recent_head, '']
    recent_v1: list[str] = [recent_head, '']
    tail_chars = max(200, int(config.get('recent_tail_chars', 1800)))
    prev_path = chapter_path(root, previous, config)
    recent_count = int(config['recent_raw_chapters'])
    recent_start = max(1, chapter - recent_count)
    digits = int(config['chapter_digits'])
    shown_recent_norm = ''

    def _full_block(nums: list[int]) -> str:
        ls = [recent_head, '> 语感样本：以下最近正史原文供对齐句段节奏与角色口吻（事实仍以账本引文核对）。', '']
        for n in nums:
            p = chapter_path(root, n, config)
            ls.extend([f'### {str(p.relative_to(root)).replace(chr(92), "/")}', '', read_text(p).strip(), ''])
        return '\n'.join(ls)

    def _tail_fallbacks(nums: list[int]) -> None:
        nonlocal recent_v0, recent_v1
        if nums:
            paths_note = '、'.join(f'manuscript/chapters/{n:0{digits}d}.md' for n in nums)
            recent_v0.append(f'> 预算降级：正史全文（{paths_note}）本包未展开，动笔前请按路径 Read 通读；此处保留上一章结尾原文。')
            recent_v1.append(f'> 预算降级：正史全文未展开，动笔前请 Read {paths_note}；此处保留上一章结尾片段。')
        if prev_path.is_file():
            ptext = read_text(prev_path).strip()
            seg = ptext[-tail_chars:]
            cut = seg.find('\n\n')
            if cut > 0 and len(seg) - cut - 2 >= 200:
                seg = seg[cut + 2:]
            shown_tail = normalize_space(seg)
            if nums:
                recent_v0.extend([f'### {str(prev_path.relative_to(root)).replace(chr(92), "/")}（上一章结尾 {len(seg)} 字原文）', '', seg, ''])
            else:
                recent_v0.extend([f'### {str(prev_path.relative_to(root)).replace(chr(92), "/")}（本章结尾精选 {len(seg)} 字；前段要点见上方摘要/事件/状态，全章 Read 此路径）', '', seg, ''])
            recent_v1.extend([f'### {str(prev_path.relative_to(root)).replace(chr(92), "/")}（上一章结尾 1000 字；完整正文 Read 此文件）', '', ptext[-min(len(ptext), 1000):], ''])
            return shown_tail
        recent_v0.append('未找到上一章正文。')
        recent_v1.append('未找到上一章正文。')
        return ''

    if full or full_recent:
        nums = [n for n in range(recent_start, chapter) if chapter_path(root, n, config).is_file()]
        recent_versions = [_full_block(nums)] if nums else [recent_head + '\n\n未找到前序正史正文。']
        shown_recent_norm = normalize_space(''.join(read_text(chapter_path(root, n, config)).strip() for n in nums))
        return (recent_versions, shown_recent_norm)

    wf_n = max(0, int(config.get('writer_recent_full', 2))) if recent_full is None else max(0, int(recent_full))
    if wf_n > 0:
        ms_dir = root / 'manuscript' / 'chapters'
        avail = sorted(int(p.stem) for p in ms_dir.glob('*.md') if p.stem.isdigit() and int(p.stem) < chapter) if ms_dir.is_dir() else []
        nums = avail[-wf_n:]
        if nums:
            t_full = _full_block(nums)
            shown_recent_norm = normalize_space(''.join(read_text(chapter_path(root, n, config)).strip() for n in nums))
            _tail_fallbacks(nums)
            if wf_n == 1 and len(avail) >= 2 and int(config.get('recent_prev_tail_chars', 850)) > 0:
                pn = avail[-2]
                pp = chapter_path(root, pn, config)
                if pp.is_file():
                    ptxt = read_text(pp).strip()
                    tail_n = max(200, int(config.get('recent_prev_tail_chars', 850)))
                    segp = ptxt[-tail_n:]
                    cp = segp.find('\n\n')
                    if cp > 0 and len(segp) - cp - 2 >= 150:
                        segp = segp[cp + 2:]
                    rel_p = str(pp.relative_to(root)).replace(chr(92), '/')
                    t_full = t_full.rstrip() + f"\n\n### {rel_p}（前章结尾 {len(segp)} 字；全章 Read 此路径）\n\n" + segp + '\n'
                    shown_recent_norm += normalize_space(segp)
            return (['\n'.join([t_full]), '\n'.join(recent_v0), '\n'.join(recent_v1)], shown_recent_norm)

    shown_recent_norm = _tail_fallbacks([]) or shown_recent_norm
    older = [str(chapter_path(root, n, config).relative_to(root)) for n in range(recent_start, previous) if chapter_path(root, n, config).is_file()]
    if older:
        recent_v0.append(f'> 更早近章全文按需 Read：{'、'.join(older)}\n')
    recent_versions = ['\n'.join(recent_v0), '\n'.join(recent_v1)]
    return (recent_versions, shown_recent_norm)

def _ctx_dialog_style(root: Path, only_world: list[str] | None, full: bool, full_world: bool) -> tuple[str, bool]:
    ds = root / 'memory' / 'world' / '对话风格.md'
    if not ds.is_file() or full or full_world:
        return '', False
    if only_world:
        wanted = {w.strip().removesuffix('.md') for w in only_world if w.strip()}
        if '对话风格' not in wanted:
            return '', False
    return ('## 角色对话风格（常驻全文，不受降级裁剪）\n\n' + read_text(ds).strip()), True

def _covered_card_chs(root: Path, previous: int) -> set[int]:
    try:
        sums, _ = collect_cover_summaries(root, previous)
        out: set[int] = set()
        for item in sums:
            sp = item[2] if isinstance(item[2], Path) else Path(str(item[2]))
            txt = read_text(sp)
            for mm in re.finditer(r'^-\s*(?:\*\*)?第(\d+)章', txt, re.M):
                out.add(int(mm.group(1)))
        return out
    except Exception:
        return set()


def _ctx_cards(root, previous, digits, config, full):
    prev_card_path = root / 'memory' / 'chapter_cards' / f'{previous:0{digits}d}.json'
    previous_card = load_json(prev_card_path) if prev_card_path.is_file() else None
    card_window = max(1, int(config.get('recent_card_summaries', 3)))
    card_head = '## 最近数章卡片速览' if not full else '## 最近数章章节卡'
    c_v0: list[str] = [card_head, '> 紧凑格式；完整事件与引文见对应卡片文件或下方相关事件区。', '']
    c_v1: list[str] = [card_head + '（仅概要/未决问题）', '']
    c_v2: list[str] = [card_head, '']
    c_paths: list[str] = []
    c_one: list[str] = []
    for number in range(max(1, previous - card_window + 1), previous + 1):
        cp = root / 'memory' / 'chapter_cards' / f'{number:0{digits}d}.json'
        if cp.is_file():
            try:
                c = load_json(cp)
            except json.JSONDecodeError:
                continue
            c_paths.append(str(cp.relative_to(root)))
            if full:
                c_v0.extend([f'### {cp.name}', markdown_json(c), ''])
            else:
                sc_items: list[str] = []
                oq_items = [_item_text(x, 46) for x in (c.get('open_questions') or [])[:2]]
                ch_n = int(c.get('chapter') or number)
                sc_sum = '' if ch_n in _covered_card_chs(root, previous) else _summary_excerpt(c.get('summary'), 80)
                for x in (c.get('state_changes') or []):
                    if isinstance(x, dict) and x.get('entity_id') and str(x.get('entity_id')).startswith('CH-'):
                        cch_path = root / 'memory' / 'characters' / f"{x['entity_id']}.json"
                        ccs = {}
                        if cch_path.is_file():
                            try:
                                ccs = load_json(cch_path).get('current_state') or {}
                            except json.JSONDecodeError:
                                ccs = {}
                        fld_k = x.get('field')
                        if fld_k in ccs:
                            continue
                        if str(x.get('after') or '')[:22] and str(x.get('after') or '')[:22] in json.dumps(ccs, ensure_ascii=False):
                            continue
                    sc_items.append(_item_text(x, 50))
                if sc_sum or sc_items or oq_items:
                    line_c = f"- 第{ch_n}章《{c.get('title', '')}》"
                    if sc_sum:
                        line_c += '：' + sc_sum
                    if sc_items:
                        line_c += '｜未同步变更：' + '；'.join(sc_items[:2])
                    if oq_items:
                        line_c += '｜未决：' + '；'.join(oq_items)
                    c_v0.append(line_c)
                c_v1.append(f'- 第{c.get("chapter")}章《{c.get("title", "")}》：{_summary_excerpt(c.get("summary"), 280)}')
                c_one.append(f'- 第{c.get("chapter")}章：{_summary_excerpt(c.get("summary"), 130)}')
    if len(c_v0) <= 3:
        c_v0.append('- 近章要点与状态变更已同步至分层摘要、当前人物状态与最近正文；卡片目录：memory/chapter_cards/。')
    c_v0.append('')
    c_v2.extend(c_one if c_one else ['- 无近章卡片'])
    c_v2.append('> 近章卡片完整文件见 memory/chapter_cards/')
    card_versions = ['\n'.join(c_v0), '\n'.join(c_v1), '\n'.join(c_v2)] if not full else ['\n'.join(c_v0)]
    return (card_versions, previous_card)

def _ctx_snapshots(root, chapter, full):
    snap_versions: list[str] = []
    snapshots: list[tuple[int, Path]] = []
    state_dir = root / 'memory/state'
    if state_dir.is_dir():
        for sp in state_dir.glob('*.json'):
            m = re.fullmatch(r'(\d+)', sp.stem)
            if m and int(m.group(1)) < chapter:
                snapshots.append((int(m.group(1)), sp))
    if snapshots:
        _, latest_sp = max(snapshots, key=lambda item: item[0])
        sh = '## 最近世界状态快照'
        rel = latest_sp.relative_to(root)
        if full:
            snap_versions = [sh + chr(10) + chr(10) + '来源：' + str(rel) + chr(10) + chr(10) + read_text(latest_sp).strip()]
        else:
            snap = load_json(latest_sp)
            keep0 = {'chapter': snap.get('chapter'), 'time': _short_plain(snap.get('time'), 90)}
            keep0['competition_and_university'] = compact_value_map(snap.get('competition_and_university'), 140, 6)
            keep0['protagonist'] = compact_value_map(snap.get('protagonist'), 110, 5)
            if snap.get('companion_states'):
                keep0['companion_states'] = _short_plain(snap.get('companion_states'), 180)
            if snap.get('investigation_status'):
                keep0['investigation_status'] = _short_plain(snap.get('investigation_status'), 100)
            keep0 = {k: v for k, v in keep0.items() if v not in (None, '', {})}
            _lbl = {'school_tournament_closed': '校内赛', 'qualifier_status': '资格', 'university_rules': '入学规则', 'key_rivals': '对手', 'key_events_next': '下一步', 'main_draw_first_round': '个人赛果', 'team_affiliate_status': '团队赛', 'semifinal_bracket': '半决赛', 'report_date': '报到', 'archive_permit': '档案许可', 'cohort_entry_rule': '入学批次'}
            _slines = [sh, '> 来源：' + str(rel) + '（全字段 Read 源文件）']
            if keep0.get('time'):
                _slines.append('- 时间：' + str(keep0['time']))
            comp_raw = snap.get('competition_and_university')
            if isinstance(comp_raw, dict) and comp_raw:
                pref_ck = ['qualifier_status', 'university_rules', 'team_affiliate_status']
                ckeys = [k for k in pref_ck if k in comp_raw] + [k for k in comp_raw if k not in pref_ck]
                if 'main_draw_first_round' in ckeys and '冠军' in str(comp_raw.get('qualifier_status', '')):
                    ckeys.remove('main_draw_first_round')
                ckeys = ckeys[:3] if any(k in comp_raw for k in pref_ck) else list(comp_raw.keys())[:4]
                citems = [f"{_lbl.get(str(k), str(k))}：{_short_plain(comp_raw[k], 82)}" for k in ckeys if comp_raw[k] not in (None, '', [], {})]
                if citems:
                    _slines.append('- 赛制/入学：' + '；'.join(citems))
            pr_raw = snap.get('protagonist')
            if isinstance(pr_raw, dict) and pr_raw and ('identity' in pr_raw or 'open_mystery_in_mind' in pr_raw):
                pparts = [_short_plain(pr_raw[pk], cap) for pk, cap in [('identity', 48), ('open_mystery_in_mind', 60)] if pr_raw.get(pk) not in (None, '', [], {})]
                if pparts:
                    _slines.append('- 主角身份：' + '；'.join(pparts))
            elif isinstance(pr_raw, dict) and pr_raw:
                pm = compact_value_map(pr_raw, 85, 2)
                if pm:
                    _slines.append('- 主角处境：' + '；'.join(f"{k}：{v}" for k, v in pm.items()))
            if keep0.get('companion_states'):
                _slines.append('- 同伴：' + _short_plain(keep0['companion_states'], 135))
            if keep0.get('investigation_status'):
                _slines.append('- 调查线：' + _short_plain(keep0['investigation_status'], 75))
            sv0 = chr(10).join(_slines)
            keep1 = {'chapter': snap.get('chapter'), 'time': _short_plain(snap.get('time'), 60)}
            keep1['competition_and_university'] = compact_value_map(snap.get('competition_and_university'), 85, 4)
            keep1['protagonist'] = compact_value_map(snap.get('protagonist'), 80, 2)
            keep1 = {k: v for k, v in keep1.items() if v not in (None, '', {})}
            sv1 = sh + chr(10) + '> 精简快照（来源 ' + str(rel) + '）' + chr(10) + compact_json(keep1)
            comp = compact_value_map(snap.get('competition_and_university'), 110, 2)
            comp_txt = '；'.join(f'{k}：{v}' for k, v in comp.items())
            sv2 = sh + chr(10) + '> 核心快照摘录（完整 Read ' + str(rel) + '）' + chr(10) + '- 时间：' + _short_plain(snap.get('time'), 55) + (chr(10) if comp_txt else '') + ('- ' + comp_txt if comp_txt else '')
            snap_versions = [sv0, sv1, sv2]
    return snap_versions

def _ctx_people(root, requested_characters, previous_card, auto_char_ids, keywords, config, full, full_character_history, ds_text: str = ''):
    all_char_objs: list[dict[str, Any]] = []
    for cf in sorted((root / 'memory' / 'characters').glob('*.json')):
        try:
            obj = load_json(cf)
            if isinstance(obj, dict):
                all_char_objs.append(obj)
        except json.JSONDecodeError:
            pass
    char_names = {str(c.get('id')): str(c.get('name', c.get('id'))) for c in all_char_objs}
    req_tokens = {str(x) for x in requested_characters if x}
    pov_val = previous_card.get('pov') if previous_card else None
    pov_tokens = {pov_val} if isinstance(pov_val, str) and pov_val else set(pov_val) if isinstance(pov_val, list) else set()
    explicit_req_ids: set[str] = set()
    for c in all_char_objs:
        names = {str(c.get('id', '')), str(c.get('name', ''))} | {str(a) for a in c.get('aliases') or []}
        if names.intersection(req_tokens | pov_tokens):
            explicit_req_ids.add(str(c.get('id')))
    eff_req_chars = list(requested_characters or [])
    for cid in auto_char_ids:
        if cid not in eff_req_chars:
            eff_req_chars.append(cid)
    character_ids, characters = resolve_characters(root, eff_req_chars, previous_card)
    characters = [merge_character_with_cold(root, r) for r in characters]

    characters = sorted(characters, key=lambda rec: char_sort_key(rec, explicit_req_ids, list(requested_characters or []) + list(eff_req_chars), keywords))
    cap_chars = len(characters) if full or full_character_history else max(int(config.get('max_context_characters', 6)), len(explicit_req_ids), len(eff_req_chars))
    cap_chars = max(1, cap_chars)
    p_head = '## 相关人物'
    p_v0: list[str] = [p_head, '> 保留全部有效 current_state（已去重）；全档 Read memory/characters/<ID>.json。', '']
    for record in characters[:cap_chars]:
        if full or full_character_history:
            payload_lines = [markdown_json(record)]
        else:
            payload_lines = format_character_compact_lines(record, keywords, char_names, ds_text)
        p_v0.extend([f'### {record.get('id')} {record.get('name', '')}', *payload_lines, ''])
    rest0 = characters[cap_chars:]
    if rest0:
        p_v0.append('> 其余关联角色（仅列名，未展开档案；需要时传 `--character <ID>`）：' + '、'.join((f'{r.get('id')} {r.get('name', '')}' for r in rest0)) + '\n')
    p_v1: list[str] = [p_head, '> 预算精简：核心指定角色全状态展开，其余角色仅保留当前状态一行。', '']
    shown_v1 = 0
    for record in characters:
        cid = str(record.get('id'))
        if cid in explicit_req_ids or (shown_v1 < min(4, cap_chars) and full_character_history):
            p_v1.extend([f'### {cid} {record.get('name', '')}', compact_json(compact_character(record, keywords)), ''])
            shown_v1 += 1
        else:
            p_v1.append(f'- `{cid}` {record.get("name", "")}：' + speech_brief(record, 48, 36) + f'{state_summary_line(record.get("current_state"), 5, 45)}')
    p_v1.append('')
    p_v2: list[str] = [p_head, '> 预算紧凑：仅保留角色当前位置/伤病/持有物状态，完整档案 Read 对应文件。', '']
    target_pool = characters if characters else all_char_objs[:5]
    for record in target_pool[:14]:
        p_v2.append(f'- `{record.get("id")}` {record.get("name", "")}：' + speech_brief(record, 40, 28) + f'{state_summary_line(record.get("current_state"), 4, 40)}（memory/characters/{record.get("id")}.json）')
    p_v2.append('')
    if characters:
        people_versions = ['\n'.join(p_v0), '\n'.join(p_v1), '\n'.join(p_v2)]
    else:
        people_versions = [p_head + '\n\n未匹配人物档案；按实际出场人物补充 --character。']
    return (character_ids, char_names, explicit_req_ids, people_versions)

def _ctx_events(root, config, full, full_events, max_events, previous, character_ids, explicit_req_ids, keywords, char_names, outline_text: str=''):
    eff_max_events = int(config['max_context_events']) if max_events is None else max(1, max_events)
    recent_win = max(2, int(config['recent_raw_chapters']) + 1)
    ref_ids, ref_chs = parse_event_recalls(outline_text, keywords)
    scored_events: list[tuple[float, int, str, dict[str, Any]]] = []
    events_path = root / 'memory' / 'events.jsonl'
    if events_path.is_file():
        for _, event in iter_jsonl(events_path):
            if not isinstance(event, dict) or event.get('status') not in {'canon_text', 'author_setting'}:
                continue
            src = event.get('source') or {}
            ev_ch = src.get('chapter') if isinstance(src.get('chapter'), int) else 0
            eid_str = str(event.get('id'))
            active = event_active_default(event)
            direct = eid_str in ref_ids or (ev_ch > 0 and ev_ch in ref_chs)
            if not active and not (full or full_events or direct):
                continue
            parts = set((str(p) for p in event.get('participants') or []))
            part_hits = len(parts.intersection(character_ids))
            req_hits = len(parts.intersection(explicit_req_ids))
            kw = [k for k in keywords if k]
            fact_hay = (str(event.get('fact', '')) + ' ' + ' '.join((str(t) for t in event.get('tags') or []))).casefold()
            json_hay = json.dumps(event, ensure_ascii=False).casefold()
            kw_fact = sum((1 for k in kw if k.casefold() in fact_hay))
            kw_all = sum((1 for k in kw if k.casefold() in json_hay))
            is_recent = ev_ch >= previous - recent_win + 1
            is_near_active = active and ev_ch >= previous - 7 and ev_ch <= previous
            if full or full_events:
                if not matching_event(event, character_ids, keywords):
                    continue
                score = kw_all * 100.0 + part_hits * 5.0 + max(0, 30 - max(0, previous - ev_ch))
            else:
                eligible = direct or kw_all > 0 or is_near_active or (is_recent and (part_hits > 0 or not character_ids)) or (not kw and part_hits > 0 and (ev_ch >= previous - 8))
                if not eligible:
                    continue
                score = kw_fact * 120.0 + kw_all * 40.0 + req_hits * 25.0 + part_hits * 5.0 + max(0, 24 - max(0, previous - ev_ch))
                if direct and not active:
                    score += 80.0
                if is_near_active:
                    score += max(0, 36 - max(0, previous - ev_ch) * 3)
            scored_events.append((score, ev_ch, eid_str, event))
    scored_events.sort(key=lambda item: (-item[0], -item[1], item[2]))
    events: list[dict[str, Any]] = []
    seen_ev_ids: set[str] = set()
    for item in scored_events:
        if item[2] not in seen_ev_ids:
            seen_ev_ids.add(item[2])
            events.append(item[3])
    e_head = '## 相关事件（关键词+近期因果排序）'
    shown_quotes: list[str] = []
    ev_v0: list[str] = [e_head, '> 单行紧凑（第N章段M对应 manuscript/chapters/；引文全字段按 events.jsonl 或原段回查）。', EVENT_LIFECYCLE_NOTE, '']
    ev_v1: list[str] = [e_head + '（预算精选前 14 条）', '']
    ev_v2: list[str] = [e_head + '（预算精选前 8 条）', '']
    if full or full_events:
        ev_full_list: list[str] = [e_head + '（全量 JSON）', '']
        for event in events[:eff_max_events]:
            ev_full_list.extend([markdown_json(event), ''])
        event_versions = ['\n'.join(ev_full_list)]
    else:
        n1, n2 = (min(14, eff_max_events), min(8, eff_max_events))
        for idx, event in enumerate(events[:eff_max_events]):
            line = format_event_compact(event, char_names)
            ev_v0.append(line)
            if idx < n1:
                ev_v1.append(line)
            if idx < n2:
                src = event.get('source') or {}
                ev_v2.append(f'- {event.get('id')}（第{src.get('chapter')}章段{src.get('paragraphs')}）：{str(event.get('fact', ''))[:85]}')
            q = src.get('quote') or ''
            if q:
                shown_quotes.append(normalize_space(q[:24]))
        if len(events) > eff_max_events:
            ev_v0.append(f'- （另有 {len(events) - eff_max_events} 条相关事件未展开，可调 `--max-events` 或直接检索 events.jsonl）')
        if len(events) > n1:
            ev_v1.append(f'- （预算外另 {len(events) - n1} 条见 memory/events.jsonl 或 --max-events/--full-events）')
        ev_versions_raw = [ev_v0, ev_v1, ev_v2]
        ev_v2.append(f'> 完整事件检索：memory/events.jsonl（或用 `--max-events` 提高条数）')
        event_versions = ['\n'.join(a) + '\n' for a in ev_versions_raw]
    return (event_versions, shown_quotes)

def _ctx_loops(root, config, character_ids, keywords, chapter, end_chapter, full, max_loops):
    loops: list[tuple[int, int, str, dict[str, Any]]] = []
    loops_path = root / 'memory' / 'foreshadowing.jsonl'
    if loops_path.is_file():
        for _, loop in iter_jsonl(loops_path):
            if not isinstance(loop, dict) or loop.get('status') not in {'open', 'advanced'}:
                continue
            related = set(loop.get('related_entities') or [])
            due_start, due_end = (loop.get('due_start'), loop.get('due_end'))
            due = (due_start is None or end_chapter >= due_start) and (due_end is None or chapter <= due_end)
            haystack = json.dumps(loop, ensure_ascii=False).casefold()
            relevant = bool(character_ids.intersection(related)) or any((k.casefold() in haystack for k in keywords if k))
            if due or relevant:
                due_score = 1 if due else 0
                ds = due_start if isinstance(due_start, int) else 999999
                loops.append((due_score, -ds, str(loop.get('id')), loop))
    loops.sort(key=lambda item: (-item[0], item[1], item[2]))
    eff_max_loops = int(config['max_open_loops']) if full else min(12, int(config['max_open_loops']))
    if max_loops is not None:
        eff_max_loops = max(1, max_loops)
    l_head = '## 活跃伏笔与未结关系'
    l_note = '> “真相(拟定)”未经正文证实，角色不得当事实断言或回述；标“已定”亦须结合正文语境。完整字段 Read memory/foreshadowing.jsonl。'
    def _loop_v0_line(lp: dict[str, Any]) -> str:
        ann = annotate_loop(lp)
        ts = ann.get('_true_meaning_status')
        ttag = '已定' if isinstance(ts, str) and ts.startswith('正文/作者设定') else '拟定'
        tm = _short_plain(lp.get('true_meaning'), 125)
        rels = '、'.join(str(x) for x in (lp.get('related_entities') or [])[:4])
        s = f"- {lp.get('id')}[{lp.get('due_start')}-{lp.get('due_end')}|{lp.get('status')}] {lp.get('surface_meaning') or ''}"
        if tm:
            s += f'｜真相({ttag})：{tm}'
        if rels:
            s += f'｜涉：{rels}'
        return s
    l_v0 = [l_head, l_note, ''] + [(markdown_json(x[3]) if full else _loop_v0_line(x[3])) for x in loops[:eff_max_loops]] + ['']
    l_v1 = [l_head + '（精简）', l_note, ''] + [f'- {x[3].get('id')}（{x[3].get('status')}，窗口{x[3].get('due_start')}-{x[3].get('due_end')}）：{str(x[3].get('surface_meaning') or '')[:90]}' for x in loops[:min(8, eff_max_loops)]] + ([f'- （其余 {len(loops) - min(8, eff_max_loops)} 条见 foreshadowing.jsonl）'] if len(loops) > min(8, eff_max_loops) else []) + ['']
    l_v2 = [l_head, ''] + [f'- {x[3].get('id')}：{str(x[3].get('surface_meaning') or '')[:40]}' for x in loops[:6]] + [f'> 全部活跃伏笔 Read memory/foreshadowing.jsonl'] + ['']
    if loops:
        loop_versions = ['\n'.join(l_v0), '\n'.join(l_v1), '\n'.join(l_v2)]
    else:
        loop_versions = [l_head + '\n\n无匹配的活跃伏笔。']
    return loop_versions

def _ctx_excerpts(root, chapter, keywords, config, full, shown_quotes, shown_recent_norm):
    ex_limit = int(config['max_source_excerpts']) if full else min(8, int(config['max_source_excerpts']))
    excerpts = source_excerpts(root, chapter, keywords, ex_limit * 2, pad=120 if full else 65)
    ex_v0: list[str] = ['## 关键词原文定位（补充上文未重复原句）', '']
    kept_ex = 0
    for path, keyword, excerpt in excerpts:
        norm_ex = normalize_space(excerpt)
        if any((q and q in norm_ex for q in shown_quotes)) or (shown_recent_norm and keyword in shown_recent_norm and (norm_ex[:30] in shown_recent_norm)):
            continue
        ex_v0.append(f'- `{path}`｜{keyword}：{excerpt}')
        kept_ex += 1
        if kept_ex >= ex_limit:
            break
    if kept_ex == 0:
        ex_v0.append('无新增关键词原文命中。')
    ex_versions = ['\n'.join(ex_v0) + '\n', '## 关键词原文定位\n> 相关原句已含于上方事件引文与上一章结尾原文；更多检索请用 Grep 查 manuscript/chapters/。\n']
    return ex_versions

def build_context(root: Path, chapter: int, requested_characters: list[str], keywords: list[str], outline_lookahead: int | None=None, full_character_history: bool=False, full: bool=False, budget: int | None=None, full_world: bool=False, full_recent: bool=False, full_events: bool=False, only_world: list[str] | None=None, max_events: int | None=None, max_loops: int | None=None, batch_end: int | None=None, recent_full: int | None=None) -> str:
    root = root.resolve()
    config = load_config(root)
    if chapter < 1:
        raise ValueError('chapter 必须是正整数')
    end_chapter = chapter if batch_end is None else int(batch_end)
    if end_chapter < chapter:
        raise ValueError('batch_end 不能小于起始 chapter')
    is_batch = end_chapter > chapter
    previous = chapter - 1
    lookahead = int(config.get('outline_lookahead', 5)) if outline_lookahead is None else max(0, int(outline_lookahead))
    digits = int(config['chapter_digits'])
    eff_budget = (0 if full else int(config.get('max_context_chars', 30000))) if budget is None else max(0, int(budget))
    title_line = f'# 第{chapter}—{end_chapter}章批量基础上下文（一次打包，全批共用）' if is_batch else f'# 第{chapter:0{digits}d}章基础上下文'
    header = '\n'.join([title_line, '', '> 高信号索引+关键原文；事实以正史正文与账本原文为准，未知不得补写为既定事实。', '> 回查纪律：勿全量 Read world/characters/manuscript；按路径+段号 Read(offset/limit) 定点回查；全量包用 `build-context --full`。', '', '## 写作约束', '', '- 区分 `canon_text`/`author_setting`（既有事实）与 `planned`/`inferred`（拟写/推测）；旧情节回述须有事件ID或正文出处；伏笔 `true_meaning` 标“拟定真相/推测”时角色不得当事实断言。', '- 写前对照‘本章与后续细纲衔接’后续 3—5 章 planned 行核对赛程、名额、伤病恢复、人物位置与知情范围。角色认知不等于客观事实。', '- 对照‘术语与名词首现解释’：本章凡首次写给读者看的设定名词必须在首现同段/就近段自然解释；定稿前用 `terms --draft` 预检并在章节卡 `new_terms` 声明。', '- 动笔前对照本包对话风格与最近正文；声线按各角色分化：能分清说话人的回合用裸对白，允许答非所问、打断与动作代沉默。只给结尾片段时先按路径 Read 全章再写。', ''])
    ds_text, ds_pinned = _ctx_dialog_style(root, only_world, full, full_world)
    world_only_eff = only_world
    if ds_pinned:
        world_only_eff = [wf.stem for wf in (root / 'memory' / 'world').glob('*.md') if wf.stem != '对话风格']
    t_reports, outline_lines, outline_target_text, keywords, auto_char_ids, t_unintro_cands = _ctx_outline_kw(root, config, chapter, end_chapter, lookahead, keywords, is_batch)
    world_lines, terms_versions, target_terms = _ctx_world_terms(root, config, keywords, outline_target_text, t_reports, t_unintro_cands, full, full_world, world_only_eff, chapter, end_chapter, lookahead)
    summary_versions = _ctx_summaries(root, previous, full, config)
    outline_versions = ['\n'.join(outline_lines)]
    recent_versions, shown_recent_norm = _ctx_recent(root, previous, chapter, config, full, full_recent, recent_full=recent_full)
    card_versions, previous_card = _ctx_cards(root, previous, digits, config, full)
    snap_versions = _ctx_snapshots(root, chapter, full)
    character_ids, char_names, explicit_req_ids, people_versions = _ctx_people(root, requested_characters, previous_card, auto_char_ids, keywords, config, full, full_character_history, ds_text=ds_text)
    event_versions, shown_quotes = _ctx_events(root, config, full, full_events, max_events, previous, character_ids, explicit_req_ids, keywords, char_names, outline_target_text)
    loop_versions = _ctx_loops(root, config, character_ids, keywords, chapter, end_chapter, full, max_loops)
    ex_versions = _ctx_excerpts(root, chapter, keywords, config, full, shown_quotes, shown_recent_norm)
    header_s = header
    todo_s = '\n'.join(['## 写作前待办', '- 写前对照后续 3—5 章 planned 行排查赛事/名额/伤病/日程（不落盘简报文件）；回述计划原文须回查；新增过去设定交作者拍板。', '- 盲审闭环：草稿过 check-draft --strict 与 validate 后自动跑双盲读子代理（每轮 2 个全新只读代理并行、各限时 180 秒、工具 Read+Grep ≤20 次且包外 Grep+Read ≤8 次、最后 60 秒硬停交卷；超时 TaskStop 且严禁同轮补派第三代理），主会话合并裁决修订复检（最多 3 轮、争取第 2 轮收工，结束清理临时包）。', ''])
    _widx = world_index_only_lines(root)
    if _widx and _widx[0].startswith('## '):
        _widx[0] = '### 世界设定索引（未展开小节按路径定点 Read）'
    world_v2 = (('## 世界规则与写作约束（常驻核心铁律）' + chr(10) + chr(10)) + chr(10).join(select_world_lines(root, config, keywords, outline_target_text, extra_terms=target_terms, only_world=world_only_eff, pinned_only=True)) + chr(10) + chr(10).join(_widx)) if config.get('pinned_world_sections') and not (full or full_world) else chr(10).join(world_index_only_lines(root))
    style_anchor_versions = style_anchor_excerpt_versions(root, config, chapter)
    blocks: list[tuple[str, list[str], int, str]] = [
        ('header', [header_s], 0, 'SKILL.md'),
        ('dialog_style', [ds_text] if ds_text else [], 0, 'memory/world/对话风格.md'),
        ('style_anchor', style_anchor_versions, 3, 'manuscript/chapters/'),
        ('world', [chr(10).join(world_lines), chr(10).join(['## 世界规则与写作约束（按本章相关性展开；紧凑额度）', ''] + select_world_lines(root, config | {'world_section_budget_chars': max(1100, int(config.get('world_section_budget_chars', 1800) * 0.5)), 'max_world_total_chars': max(2600, int(config.get('max_world_total_chars', 5200) * 0.5))}, keywords, outline_target_text, extra_terms=target_terms, only_world=world_only_eff)), world_v2] if not (full or full_world) else [chr(10).join(world_lines)], 8, 'memory/world/'),
        ('terms', terms_versions, 5, 'memory/terms.jsonl'),
        ('outline', outline_versions, 2, 'outlines/'),
        ('summaries', summary_versions, 4, 'memory/summaries/'),
        ('recent', recent_versions, 3, 'manuscript/chapters/'),
        ('cards', card_versions, 7, 'memory/chapter_cards/'),
        ('snapshot', snap_versions, 3, 'memory/state/'),
        ('people', people_versions, 6, 'memory/characters/'),
        ('events', event_versions, 5, 'memory/events.jsonl'),
        ('loops', loop_versions, 6, 'memory/foreshadowing.jsonl'),
        ('excerpts', ex_versions, 9, 'manuscript/chapters/'),
        ('todo', [todo_s], 0, 'SKILL.md'),
    ]
    body = _fit_blocks_to_budget(blocks, eff_budget)
    sec_sizes = [f'{name[3:12]}={size}' for name, size in _top_level_section_sizes(body)]
    budget_str = '不限' if eff_budget <= 0 else f'{eff_budget} 字'
    footer = '\n'.join(['---', f'> 上下文体积：占位字符（正文 {len(body)} 字 + 本统计行），估算约 {estimate_tokens(body) + 150} tokens；预算上限 {budget_str}。', '> 板块字符速览：' + '、'.join(sec_sizes[:10]), '> 降档说明：超预算时按优先级阶梯降级；常驻对话风格、project.json pinned 铁律与细纲不砍。', '> 全量恢复：`--full`（默认不限预算）或 `--full-world`/`--full-recent`/`--full-events`/`--budget N`。', ''])
    final = body.rstrip() + '\n\n' + footer
    final = final.replace('上下文体积：占位字符', f'上下文体积：{len(final)} 字符')
    return final
