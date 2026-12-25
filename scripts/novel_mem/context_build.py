from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .context_sections import _fit_blocks_to_budget, _short_item, _top_level_section_sizes, annotate_loop, compact_character, compact_loop, format_event_compact, matching_event, resolve_characters, select_world_lines, source_excerpts, world_index_only_lines
from .io import chapter_path, compact_json, estimate_tokens, iter_jsonl, load_config, load_json, markdown_json, normalize_space, parse_outline_rows, read_text
from .terms import inspect_terms
from .terms_report import build_term_context_section
from .lifecycle import EVENT_LIFECYCLE_NOTE, event_active_default, merge_character_with_cold, parse_event_recalls, summary_nav_line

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
    terms_v0 = '\n'.join(build_term_context_section(t_reports, t_unintro_cands, keywords, chapter, lookahead + (end_chapter - chapter)))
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
    summaries: list[tuple[int, int, Path]] = []
    for path in (root / 'memory' / 'summaries').glob('*.md'):
        match = re.fullmatch('(\\d+)-(\\d+)', path.stem)
        if match:
            s_n, e_n = (int(match.group(1)), int(match.group(2)))
            if s_n <= previous <= e_n:
                summaries.append((s_n, e_n, path))
    summaries.sort(key=lambda x: (x[1] - x[0], -x[1]))
    if summaries:
        sum_budget = 999999 if full else max(900, int(config.get('summary_max_chars', 2000)))
        main_s, _, main_sp = summaries[0]
        sum_v0.extend([f'### {main_sp.name}', '', read_text(main_sp).strip() if full else compress_summary(read_text(main_sp).strip(), sum_budget), ''])
        if not full:
            sum_v0.append(f'> 原文路径：memory/summaries/{main_sp.name}')
        sum_v1.extend([f'### {main_sp.name}', compress_summary(read_text(main_sp).strip(), 1100), f'（全文：memory/summaries/{main_sp.name}）', ''])
        sum_v2.append(f'- 覆盖上一章的区间摘要：`memory/summaries/{main_sp.name}`（本包预算内未展开正文，需要时 Read 该文件）')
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

def _ctx_recent(root, previous, chapter, config, full, full_recent):
    recent_head = '## 最近定稿正文'
    recent_v0: list[str] = [recent_head, '']
    recent_v1: list[str] = [recent_head, '']
    tail_chars = max(200, int(config.get('recent_tail_chars', 1800)))
    prev_path = chapter_path(root, previous, config)
    recent_count = int(config['recent_raw_chapters'])
    recent_start = max(1, chapter - recent_count)
    shown_recent_norm = ''
    if prev_path.is_file():
        ptext = read_text(prev_path).strip()
        shown_recent_norm = normalize_space(ptext[-tail_chars:])
        if full or full_recent:
            recent_full_lines = [recent_head, '']
            for number in range(recent_start, chapter):
                p = chapter_path(root, number, config)
                if p.is_file():
                    recent_full_lines.extend([f'### {str(p.relative_to(root)).replace(chr(92), '/')}', '', read_text(p).strip(), ''])
            recent_versions = ['\n'.join(recent_full_lines)]
        else:
            recent_v0.extend([f'### {str(prev_path.relative_to(root)).replace(chr(92), '/')}（上一章结尾 {min(len(ptext), tail_chars)} 字原文）', '', ptext[-tail_chars:], ''])
            recent_v1.extend([f'### {str(prev_path.relative_to(root)).replace(chr(92), '/')}（上一章结尾 1000 字；完整正文 Read 此文件）', '', ptext[-min(len(ptext), 1000):], ''])
            older = [str(chapter_path(root, n, config).relative_to(root)) for n in range(recent_start, previous) if chapter_path(root, n, config).is_file()]
            if older:
                recent_v0.append(f'> 更早近章全文按需 Read：{'、'.join(older)}\n')
            recent_versions = ['\n'.join(recent_v0), '\n'.join(recent_v1)]
    else:
        recent_versions = [recent_head + '\n\n未找到上一章正文。']
    return (recent_versions, shown_recent_norm)

def _ctx_cards(root, previous, digits, config, full):
    prev_card_path = root / 'memory' / 'chapter_cards' / f'{previous:0{digits}d}.json'
    previous_card = load_json(prev_card_path) if prev_card_path.is_file() else None
    card_window = max(1, int(config.get('recent_card_summaries', 3)))
    card_head = '## 最近数章卡片速览' if not full else '## 最近数章章节卡'
    c_v0: list[str] = [card_head, '> 紧凑格式；完整事件与引文见对应卡片文件或下方相关事件区。', '']
    c_v1: list[str] = [card_head + '（仅概要/未决问题）', '']
    c_v2: list[str] = [card_head, '']
    c_paths: list[str] = []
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
                brief = {'ch': c.get('chapter'), 'title': c.get('title'), 'summary': str(c.get('summary') or '')[:200], 'state_changes': [_short_item(x, 70) for x in (c.get('state_changes') or [])[-3:]], 'open_questions': [_short_item(x, 60) for x in (c.get('open_questions') or [])[:3]]}
                c_v0.append(f'- {compact_json(brief)}')
                c_v1.append(f'- 第{c.get('chapter')}章《{c.get('title', '')}》：{str(c.get('summary') or '')[:180]}' + (f'｜未决：{'；'.join((str(x)[:40] for x in (c.get('open_questions') or [])[:2]))}' if c.get('open_questions') else ''))
    c_v0.append('')
    c_v2.append('- 近章卡片文件：' + '、'.join(c_paths) if c_paths else '- 无近章卡片')
    card_versions = ['\n'.join(c_v0), '\n'.join(c_v1), '\n'.join(c_v2)] if not full else ['\n'.join(c_v0)]
    return (card_versions, previous_card)

def _ctx_snapshots(root, chapter, full):
    snap_versions: list[str] = []
    snapshots: list[tuple[int, Path]] = []
    state_dir = root / 'memory' / 'state'
    if state_dir.is_dir():
        for sp in state_dir.glob('*.json'):
            m = re.fullmatch('(\\d+)', sp.stem)
            if m and int(m.group(1)) < chapter:
                snapshots.append((int(m.group(1)), sp))
    if snapshots:
        _, latest_sp = max(snapshots, key=lambda item: item[0])
        sh = '## 最近世界状态快照'
        if full:
            snap_versions = [sh + f'\n\n来源：{latest_sp.relative_to(root)}\n\n' + read_text(latest_sp).strip()]
        else:
            snap = load_json(latest_sp)
            keep = {k: snap[k] for k in ('chapter', 'time', 'pending_loops') if k in snap}
            if isinstance(snap.get('crisis_facts'), dict):
                keep['crisis_facts'] = {k: _short_item(v, 80) for k, v in list(snap['crisis_facts'].items())[:4]}
            sv0 = sh + f'\n> 来源：{latest_sp.relative_to(root)}（与人物 current_state 重叠部分从略）\n' + compact_json(keep)
            sv1 = sh + f'\n> 本包预算内收起快照正文；完整见 {latest_sp.relative_to(root)}（人物 current_state 与活跃伏笔已覆盖主要状态）。'
            snap_versions = [sv0, sv1]
    return snap_versions

def _ctx_people(root, requested_characters, previous_card, auto_char_ids, keywords, config, full, full_character_history):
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

    def char_priority(rec: dict[str, Any]) -> int:
        cid = str(rec.get('id'))
        nm = str(rec.get('name', ''))
        if cid in explicit_req_ids or cid in {str(x) for x in requested_characters}:
            return 0
        if any((k and (k in nm or nm in k) for k in keywords)):
            return 1
        return 2
    characters = sorted(characters, key=char_priority)
    cap_chars = len(characters) if full or full_character_history else max(int(config.get('max_context_characters', 6)), len(explicit_req_ids))
    cap_chars = max(1, cap_chars)
    p_head = '## 相关人物'
    p_v0: list[str] = [p_head, '> 紧凑视图保留完整 current_state 与近期变化；全档见 memory/characters/<ID>.json。', '']
    for record in characters[:cap_chars]:
        payload = markdown_json(record) if full or full_character_history else compact_json(compact_character(record, keywords))
        p_v0.extend([f'### {record.get('id')} {record.get('name', '')}', payload, ''])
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
            cs = compact_json(record.get('current_state') or {})
            p_v1.append(f'- {cid} {record.get('name', '')}（未展开关系/历史）：{cs[:180]}{('…' if len(cs) > 180 else '')}')
    p_v1.append('')
    p_v2: list[str] = [p_head, '> 预算紧凑：仅保留角色当前位置/伤病/持有物状态，完整档案 Read 对应文件。', '']
    target_pool = characters if characters else all_char_objs[:5]
    for record in target_pool[:12]:
        cs = compact_json(record.get('current_state') or {})
        p_v2.append(f'- `{record.get('id')}` {record.get('name', '')}：{cs[:170]}{('…' if len(cs) > 170 else '')}（档案：memory/characters/{record.get('id')}.json）')
    p_v2.append('')
    if characters:
        people_versions = ['\n'.join(p_v0), '\n'.join(p_v1), '\n'.join(p_v2)]
    else:
        people_versions = [p_head + '\n\n未匹配人物档案；按实际出场人物补充 --character。']
    return (character_ids, char_names, explicit_req_ids, people_versions)

def _ctx_events(root, config, full, full_events, max_events, previous, character_ids, explicit_req_ids, keywords, char_names, outline_text: str=''):
    eff_max_events = (int(config['max_context_events']) if full else min(25, int(config['max_context_events']))) if max_events is None else max(1, max_events)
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
            if full or full_events:
                if not matching_event(event, character_ids, keywords):
                    continue
                score = kw_all * 100.0 + part_hits * 5.0 + max(0, 30 - max(0, previous - ev_ch))
            else:
                eligible = direct or kw_all > 0 or (is_recent and (part_hits > 0 or not character_ids)) or (not kw and part_hits > 0 and (ev_ch >= previous - 8))
                if not eligible:
                    continue
                score = kw_fact * 120.0 + kw_all * 40.0 + req_hits * 25.0 + part_hits * 5.0 + max(0, 24 - max(0, previous - ev_ch))
                if direct and not active:
                    score += 80.0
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
    ev_v0: list[str] = [e_head, '> 单行紧凑；完整字段/引文见 memory/events.jsonl 或加 --full-events。', EVENT_LIFECYCLE_NOTE, '']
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
    l_note = '> `_true_meaning_status` 标“拟定真相/推测”时真相未在正文证实，角色不得当事实说出。完整见 memory/foreshadowing.jsonl。'
    l_v0 = [l_head, l_note, ''] + ['- ' + compact_json(annotate_loop(x[3]) if full else compact_loop(x[3])) for x in loops[:eff_max_loops]] + ['']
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

def build_context(root: Path, chapter: int, requested_characters: list[str], keywords: list[str], outline_lookahead: int | None=None, full_character_history: bool=False, full: bool=False, budget: int | None=None, full_world: bool=False, full_recent: bool=False, full_events: bool=False, only_world: list[str] | None=None, max_events: int | None=None, max_loops: int | None=None, batch_end: int | None=None) -> str:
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
    header = '\n'.join([title_line, '', '> 本包是按预算组装的高信号索引与关键原文，不是事实替代品。事实以正史正文与账本原文为准；未知不得补写为既定事实。', '> 省钱用法铁律：读完本包后不要全量 Read memory/world、memory/characters、manuscript 全部文件；只按本包给出的精确路径与段号定点 Read（Read 用 offset/limit），需要全量包时用 `build-context --full`。', '', '## 写作约束', '', '- 区分 `canon_text`/`author_setting`（既有事实）与 `planned`/`inferred`（拟写/推测）；旧情节回述须有事件ID或正文出处；伏笔 `true_meaning` 标“拟定真相/推测”时角色不得当事实断言。', '- 写前对照‘本章与后续细纲衔接’后续 3—5 章 planned 行核对赛程、名额、伤病恢复、人物位置与知情范围。角色认知不等于客观事实。', '- 对照‘术语与名词首现解释’：本章凡首次写给读者看的设定名词必须在首现同段/就近段自然解释；定稿前用 `terms --draft` 预检并在章节卡 `new_terms` 声明。', ''])
    t_reports, outline_lines, outline_target_text, keywords, auto_char_ids, t_unintro_cands = _ctx_outline_kw(root, config, chapter, end_chapter, lookahead, keywords, is_batch)
    world_lines, terms_versions, target_terms = _ctx_world_terms(root, config, keywords, outline_target_text, t_reports, t_unintro_cands, full, full_world, only_world, chapter, end_chapter, lookahead)
    summary_versions = _ctx_summaries(root, previous, full, config)
    outline_versions = ['\n'.join(outline_lines)]
    recent_versions, shown_recent_norm = _ctx_recent(root, previous, chapter, config, full, full_recent)
    card_versions, previous_card = _ctx_cards(root, previous, digits, config, full)
    snap_versions = _ctx_snapshots(root, chapter, full)
    character_ids, char_names, explicit_req_ids, people_versions = _ctx_people(root, requested_characters, previous_card, auto_char_ids, keywords, config, full, full_character_history)
    event_versions, shown_quotes = _ctx_events(root, config, full, full_events, max_events, previous, character_ids, explicit_req_ids, keywords, char_names, outline_target_text)
    loop_versions = _ctx_loops(root, config, character_ids, keywords, chapter, end_chapter, full, max_loops)
    ex_versions = _ctx_excerpts(root, chapter, keywords, config, full, shown_quotes, shown_recent_norm)
    header_s = header
    todo_s = '\n'.join(['## 写作前待办与回查指引', '', '- 写前对照后续 3—5 章 planned 行排查赛事/名额/伤病/日程跨度（简纲在对话内想清，不落盘简报文件）；回查计划回述原文；新增过去设定交作者拍板。', '- 省 token 回查：只按上方给出的 `路径 + 段号` 定点 Read（Read 传 offset/limit），不要整文件、整目录全量重读；需全量上下文包时重跑 `build-context --full`。', '- 交稿前自动盲审：草稿 check-draft --strict 与 validate 全过后，自动跑 reader-audit 读者盲审→主会话二次裁决修订→复检闭环（最多 3 轮、争取第 2 轮收工，每轮换全新只读子代理，loop 结束清理临时包），无需等作者开口。', ''])
    blocks: list[tuple[str, list[str], int, str]] = [('header', [header_s], 0, 'SKILL.md'), ('world', ['\n'.join(world_lines), '\n'.join(['## 世界规则与写作约束（按本章相关性展开；紧凑额度）', ''] + select_world_lines(root, config | {'world_section_budget_chars': 1100, 'max_world_total_chars': 2600}, keywords, outline_target_text, extra_terms=target_terms, only_world=only_world)), '\n'.join(world_index_only_lines(root))] if not (full or full_world) else ['\n'.join(world_lines)], 4, 'memory/world/'), ('terms', terms_versions, 5, 'memory/terms.jsonl'), ('outline', outline_versions, 2, 'outlines/'), ('summaries', summary_versions, 6, 'memory/summaries/'), ('recent', recent_versions, 3, 'manuscript/chapters/'), ('cards', card_versions, 9, 'memory/chapter_cards/'), ('snapshot', snap_versions, 11, 'memory/state/'), ('people', people_versions, 7, 'memory/characters/'), ('events', event_versions, 4, 'memory/events.jsonl'), ('loops', loop_versions, 5, 'memory/foreshadowing.jsonl'), ('excerpts', ex_versions, 12, 'manuscript/chapters/'), ('todo', [todo_s], 0, 'SKILL.md')]
    body = _fit_blocks_to_budget(blocks, eff_budget)
    sec_sizes = [f'{name[3:12]}={size}' for name, size in _top_level_section_sizes(body)]
    budget_str = '不限' if eff_budget <= 0 else f'{eff_budget} 字'
    footer = '\n'.join(['---', f'> 上下文体积：占位字符（正文 {len(body)} 字 + 本统计行），估算约 {estimate_tokens(body) + 150} tokens；预算上限 {budget_str}。', '> 板块字符速览：' + '、'.join(sec_sizes[:10]), '> 降档说明：预算紧张时按“快照/原文定位→卡片细节→摘要细节→伏笔详情→术语/事件条数→世界规则→人物次要字段”顺序自动切到精简档，核心 current_state、上一章结尾、本章及后续细纲、真实引文指针全部保留。', '> 全量恢复：加 `--full` 恢复全量模式（默认不限预算），或单独用 `--full-world` / `--full-recent` / `--full-events` / `--budget N`。', ''])
    final = body.rstrip() + '\n\n' + footer
    final = final.replace('上下文体积：占位字符', f'上下文体积：{len(final)} 字符')
    return final
