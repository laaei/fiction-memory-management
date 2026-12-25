from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .coined import discover_coined_terms_in_text
from .constants import DIRECTORIES, TRUTH_STATUSES
from .io import _resolve_cached, chapter_path, iter_jsonl, load_config, load_json, parse_outline_rows, read_text_or_none
from .source_check import event_resolution_chapter, validate_event
from .terms import inspect_terms

def _vp_cards_and_events(root, config, errors, warnings):
    for relative in DIRECTORIES:
        if relative == 'memory/character_history':
            continue
        if not (root / relative).is_dir():
            warnings.append(f'缺少目录：{relative}')
    manuscript_dir = root / 'manuscript' / 'chapters'
    manuscript_numbers: set[int] = set()
    if manuscript_dir.is_dir():
        for path in manuscript_dir.glob('*.md'):
            if path.stem.isdigit():
                manuscript_numbers.add(int(path.stem))
    cards_by_chapter: dict[int, dict[str, Any]] = {}
    card_ids: set[str] = set()
    card_dir = root / 'memory' / 'chapter_cards'
    for path in sorted(card_dir.glob('*.json')):
        label = f'chapter_cards/{path.name}'
        try:
            card = load_json(path)
        except json.JSONDecodeError as exc:
            errors.append(f'{label}：JSON错误：{exc}')
            continue
        if not isinstance(card, dict):
            errors.append(f'{label}：章节卡必须是JSON对象')
            continue
        chapter = card.get('chapter')
        if not isinstance(chapter, int) or chapter < 1:
            errors.append(f'{label}：chapter 必须是正整数')
            continue
        if path.stem != f'{chapter:0{int(config['chapter_digits'])}d}':
            errors.append(f'{label}：文件名与 chapter 不一致')
        cards_by_chapter[chapter] = card
        if chapter not in manuscript_numbers:
            errors.append(f'{label}：章节卡对应的正史正文不存在（第{chapter}章）')
        if not isinstance(card.get('summary'), str) or not card.get('summary', '').strip():
            warnings.append(f'{label}：summary 为空')
        events = card.get('events', [])
        if not isinstance(events, list):
            errors.append(f'{label}：events 必须是数组')
            continue
        for index, event in enumerate(events, start=1):
            event_label = f'{label} events[{index}]'
            validate_event(root, event, event_label, config, errors)
            if isinstance(event, dict):
                src = event.get('source')
                if event.get('status') == 'canon_text' and isinstance(src, dict) and (src.get('chapter') != chapter):
                    errors.append(f'{event_label}：card 章节为 {chapter}，但 source.chapter 为 {src.get('chapter')}')
            if isinstance(event, dict) and event.get('id'):
                event_id = str(event['id'])
                if event_id in card_ids:
                    errors.append(f'{event_label}：事件ID在其他章节卡中重复：{event_id}')
                card_ids.add(event_id)
    for missing_ch in sorted(manuscript_numbers - set(cards_by_chapter)):
        warnings.append(f'正史正文缺少对应章节卡：第{missing_ch}章（若尚在分批补建可暂忽略）')
    global_ids: set[str] = set()
    global_events: dict[str, dict[str, Any]] = {}
    events_path = root / 'memory' / 'events.jsonl'
    if events_path.is_file():
        try:
            for line_number, event in iter_jsonl(events_path):
                label = f'events.jsonl:{line_number}'
                validate_event(root, event, label, config, errors)
                if isinstance(event, dict) and event.get('id'):
                    event_id = str(event['id'])
                    if event_id in global_ids:
                        errors.append(f'{label}：重复事件ID：{event_id}')
                    global_ids.add(event_id)
                    global_events[event_id] = event
        except json.JSONDecodeError as exc:
            errors.append(f'events.jsonl：JSON错误：{exc}')
    else:
        warnings.append('缺少 events.jsonl')
    events_by_ch: dict[int, list[tuple[str, dict[str, Any]]]] = {}
    for geid, gevent in global_events.items():
        gsrc = gevent.get('source') or {}
        if isinstance(gsrc, dict) and isinstance(gsrc.get('chapter'), int):
            events_by_ch.setdefault(gsrc['chapter'], []).append((geid, gevent))
    for ch, card in sorted(cards_by_chapter.items()):
        card_event_ids = {str(e.get('id')) for e in card.get('events', []) if isinstance(e, dict) and e.get('id')}
        card_events_list = card.get('events') if isinstance(card.get('events'), list) else []
        for event in card_events_list:
            if not isinstance(event, dict) or not event.get('id'):
                continue
            eid = str(event['id'])
            if eid not in global_events:
                errors.append(f'章节卡事件未同步写入 events.jsonl：{eid}（第{ch}章）')
            else:
                ge = global_events[eid]
                if ge.get('fact') != event.get('fact') or ge.get('source') != event.get('source') or ge.get('status') != event.get('status'):
                    errors.append(f'事件 {eid} 在章节卡与 events.jsonl 中的 status/fact/source 不一致')
            for geid, gevent in events_by_ch.get(ch, ()):
                if gevent.get('status') == 'canon_text' and geid not in card_event_ids:
                    errors.append(f'events.jsonl 中属于第{ch}章的事件未写入该章章节卡：{geid}')
    return (manuscript_numbers, cards_by_chapter, global_ids, global_events)

def _vp_loops_and_chars(root, errors, warnings):
    loops_path = root / 'memory' / 'foreshadowing.jsonl'
    loops: dict[str, dict[str, Any]] = {}
    if loops_path.is_file():
        try:
            for line_number, loop in iter_jsonl(loops_path):
                label = f'foreshadowing.jsonl:{line_number}'
                if not isinstance(loop, dict):
                    errors.append(f'{label}：伏笔必须是JSON对象')
                    continue
                loop_id = loop.get('id')
                if not loop_id:
                    errors.append(f'{label}：缺少伏笔ID')
                    continue
                loop_id = str(loop_id)
                if loop_id in loops:
                    errors.append(f'{label}：重复伏笔ID：{loop_id}')
                    continue
                loops[loop_id] = loop
                if loop.get('status') not in {'open', 'advanced', 'resolved', 'abandoned'}:
                    errors.append(f'{label}：无效伏笔状态：{loop.get('status')}')
                truth_status = loop.get('truth_status')
                if truth_status is not None and truth_status not in TRUTH_STATUSES:
                    errors.append(f'{label}：无效 truth_status：{truth_status}（须为 canon_text/author_setting/planned）')
        except json.JSONDecodeError as exc:
            errors.append(f'foreshadowing.jsonl：JSON错误：{exc}')
    else:
        warnings.append('缺少 foreshadowing.jsonl')
    character_ids: set[str] = set()
    characters: dict[str, dict[str, Any]] = {}
    for path in sorted((root / 'memory' / 'characters').glob('*.json')):
        try:
            character = load_json(path)
        except json.JSONDecodeError as exc:
            errors.append(f'characters/{path.name}：JSON错误：{exc}')
            continue
        character_id = character.get('id') if isinstance(character, dict) else None
        if not character_id:
            errors.append(f'characters/{path.name}：缺少人物ID')
            continue
        character_id = str(character_id)
        if character_id in character_ids:
            errors.append(f'characters/{path.name}：重复人物ID：{character_id}')
            continue
        character_ids.add(character_id)
        from .lifecycle import merge_character_with_cold
        characters[character_id] = merge_character_with_cold(root, character)
    return (loops, character_ids, characters)

def _vp_foreign_keys(cards_by_chapter, loops, characters, character_ids, global_ids, global_events, errors, warnings):
    for eid, event in global_events.items():
        for ref in list(event.get('causes') or []) + list(event.get('consequences') or []):
            if ref not in global_ids:
                errors.append(f'事件 {eid} 引用了不存在的事件ID：{ref}')
        for pid in event.get('participants') or []:
            if isinstance(pid, str) and pid.startswith('CH-') and (pid not in character_ids):
                warnings.append(f'事件 {eid} 参与人 {pid} 没有对应人物档案文件')
    for ch, card in sorted(cards_by_chapter.items()):
        for sc in card.get('state_changes') or []:
            if not isinstance(sc, dict):
                continue
            for ref in sc.get('source_event_ids') or []:
                if ref not in global_ids:
                    errors.append(f'第{ch}章 state_changes 引用不存在的事件ID：{ref}')
        for kc in card.get('knowledge_changes') or []:
            if not isinstance(kc, dict):
                continue
            aid = kc.get('about_event_id')
            if aid and isinstance(aid, str) and (aid not in global_ids):
                errors.append(f'第{ch}章 knowledge_changes 引用不存在的事件ID：{aid}')
            for ref in kc.get('source_event_ids') or []:
                if ref not in global_ids:
                    errors.append(f'第{ch}章 knowledge_changes source_event_ids 引用不存在的事件ID：{ref}')
        for fc in card.get('foreshadowing_changes') or []:
            if isinstance(fc, dict) and fc.get('id') and (str(fc.get('id')) not in loops):
                errors.append(f'第{ch}章 foreshadowing_changes 引用不存在的伏笔ID：{fc.get('id')}')
    for fid, loop in loops.items():
        for eid in list(loop.get('setup_event_ids') or []) + list(loop.get('development_event_ids') or []):
            if eid not in global_ids:
                errors.append(f'伏笔 {fid} 引用了不存在的事件ID：{eid}')
        payoff = loop.get('payoff_event_id')
        if payoff and payoff not in global_ids:
            errors.append(f'伏笔 {fid} 引用了不存在的 payoff_event_id：{payoff}')
        if loop.get('status') == 'resolved' and (not payoff):
            warnings.append(f'伏笔 {fid} 状态为 resolved 但未填 payoff_event_id')
        if loop.get('status') in {'open', 'advanced'} and payoff:
            errors.append(f'伏笔 {fid} 状态为 {loop.get('status')} 却已填写 payoff_event_id（状态冲突）')
    for cid, character in characters.items():
        last_app = character.get('last_appearance')
        if isinstance(last_app, str) and last_app.isdigit():
            last_app = int(last_app)
        hist_chs = [h.get('chapter') for h in character.get('state_history') or [] if isinstance(h, dict) and isinstance(h.get('chapter'), int)]
        ref_chs = [r.get('chapter') for r in character.get('source_refs') or [] if isinstance(r, dict) and isinstance(r.get('chapter'), int)]
        max_seen = max(hist_chs + ref_chs, default=0)
        if isinstance(last_app, int) and last_app > 0 and (last_app < max_seen):
            errors.append(f'人物 {cid} last_appearance={last_app} 落后于 state_history/source_refs 最大章节 {max_seen}（漏更新出场记录）')
        for h in character.get('state_history') or []:
            if isinstance(h, dict):
                for ref in h.get('source_event_ids') or []:
                    if ref not in global_ids:
                        errors.append(f'人物 {cid} state_history 引用不存在的事件ID：{ref}')
        for k in character.get('knowledge') or []:
            if isinstance(k, dict):
                aid = k.get('about_event_id')
                if isinstance(aid, str) and aid.startswith('EV-') and (aid not in global_ids):
                    errors.append(f'人物 {cid} knowledge 引用不存在的事件ID：{aid}')
        for tie in character.get('unresolved_ties') or []:
            if isinstance(tie, str) and (not any((w in tie for w in ('闭合', '已结', '已解', 'resolved')))):
                for m in re.findall('FS-\\d{4,}', tie):
                    if m in loops and loops[m].get('status') == 'resolved':
                        warnings.append(f'人物 {cid} unresolved_ties 仍挂着已闭合伏笔 {m}：{tie[:40]}')

def _vp_snapshots_outline(root, loops, global_events, manuscript_numbers, cards_by_chapter, errors):
    snapshots: list[tuple[int, Path, dict[str, Any]]] = []
    state_dir = root / 'memory' / 'state'
    if state_dir.is_dir():
        for path in sorted(state_dir.glob('*.json')):
            try:
                snap = load_json(path)
            except json.JSONDecodeError as exc:
                errors.append(f'state/{path.name}：JSON错误：{exc}')
                continue
            if not isinstance(snap, dict):
                continue
            snap_ch = snap.get('chapter')
            if isinstance(snap_ch, int):
                snapshots.append((snap_ch, path, snap))
            for lid in snap.get('pending_loops') or []:
                if str(lid) not in loops:
                    errors.append(f'state/{path.name}：pending_loops 引用不存在的伏笔ID：{lid}')
    if snapshots:
        latest_ch = max((s[0] for s in snapshots))
        for snap_ch, path, snap in snapshots:
            if snap_ch != latest_ch:
                continue
            for lid in snap.get('pending_loops') or []:
                loop = loops.get(str(lid))
                if loop and loop.get('status') in {'resolved', 'abandoned'}:
                    res_ch = event_resolution_chapter(loop, global_events)
                    if loop.get('status') == 'abandoned' or res_ch is None or res_ch <= snap_ch:
                        errors.append(f'最新状态快照 {path.name} 的 pending_loops 仍挂有截至第{snap_ch}章已闭合/废弃的伏笔 {lid}')
    outline_rows = parse_outline_rows(root)
    for row in outline_rows:
        rch, rst = (row['chapter'], row['status'])
        if rst == 'canon_text' and rch not in manuscript_numbers:
            errors.append(f'细纲 {row['path']} 将第{rch}章标为 canon_text，但正史正文文件不存在')
        if rch in cards_by_chapter and cards_by_chapter[rch].get('status') == 'canon_text' and (rst != 'canon_text'):
            errors.append(f'细纲 {row['path']} 第{rch}章已有 canon_text 正史与章节卡，但细纲状态仍为 {rst}（漏同步）')

def _vp_terms_coined(root, config, manuscript_numbers, errors, warnings):
    _, term_errors, cand_warnings, _ = inspect_terms(root, config)
    errors.extend(term_errors)
    warnings.extend(cand_warnings)
    coined_gate = str(config.get('coined_term_gate', 'error'))
    if coined_gate != 'off' and manuscript_numbers:
        hard_all: list[str] = []
        _shared: dict[str, Any] = {}
        for ch in sorted(manuscript_numbers):
            cp = chapter_path(root, ch, config)
            cp_text = read_text_or_none(cp)
            if cp_text is None:
                continue
            hard_ch, _ = discover_coined_terms_in_text(root, cp_text, config, exclude_prior_chapter=ch, _shared=_shared)
            for it in hard_ch:
                ex_line = it['examples'][0][1][:45] if it['examples'] else ''
                hard_all.append(f'疑似私造/未登记新名词「{it['word']}」（首现引入于第{ch}章第{it['first_para']}段，设定文档与先前正史均无记录；例句：{ex_line}…）')
        if hard_all:
            if coined_gate == 'error_everywhere':
                errors.extend(('【未登记新名词硬校验】' + m for m in hard_all))
            else:
                for m in hard_all:
                    warnings.append(m + '（新章定稿 promote 默认会硬拦截此类词；请补 terms.jsonl 与正文解释、补入设定文档，或经作者确认后加入 project.json term_discovery_ignore）')

def validate_project(root: Path) -> tuple[list[str], list[str]]:
    root = _resolve_cached(str(root))
    errors: list[str] = []
    warnings: list[str] = []
    try:
        config = load_config(root)
    except (ValueError, json.JSONDecodeError) as exc:
        return ([str(exc)], warnings)
    manuscript_numbers, cards_by_chapter, global_ids, global_events = _vp_cards_and_events(root, config, errors, warnings)
    loops, character_ids, characters = _vp_loops_and_chars(root, errors, warnings)
    _vp_foreign_keys(cards_by_chapter, loops, characters, character_ids, global_ids, global_events, errors, warnings)
    from .lifecycle import validate_lifecycle_extras
    validate_lifecycle_extras(root, character_ids, characters, loops, global_ids, global_events, cards_by_chapter, config, errors, warnings)
    _vp_snapshots_outline(root, loops, global_events, manuscript_numbers, cards_by_chapter, errors)
    _vp_terms_coined(root, config, manuscript_numbers, errors, warnings)
    return (errors, warnings)
