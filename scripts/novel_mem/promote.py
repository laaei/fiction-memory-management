from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .coined import discover_coined_terms_in_text
from .io import _resolve_cached, chapter_path, iter_jsonl, load_config, load_json, parse_outline_rows, read_text
from .terms import inspect_terms
from .validate import validate_project

def _promote_prepare_stage(root, card_path, chapter_file, update_outline):
    root = root.resolve()
    config = load_config(root)
    card = load_json(card_path)
    if not isinstance(card, dict) or not isinstance(card.get('chapter'), int) or card['chapter'] < 1:
        raise ValueError('章节卡缺少有效 chapter（正整数）')
    chapter = int(card['chapter'])
    if not isinstance(card.get('summary'), str) or not card['summary'].strip():
        raise ValueError('章节卡 summary 不能为空')
    card_events = card.get('events')
    if not isinstance(card_events, list) or not card_events:
        raise ValueError('章节卡 events 不能为空（promote 需要带 source 与原文引文的事件）')
    full_events: list[dict[str, Any]] = []
    for idx, ce in enumerate(card_events, start=1):
        if not isinstance(ce, dict):
            raise ValueError(f'events[{idx}] 必须是对象')
        src = ce.get('source')
        if not isinstance(src, dict) or src.get('chapter') != chapter:
            raise ValueError(f'事件 {ce.get('id', idx)} 的 source.chapter 必须等于 {chapter}')
        full_ev: dict[str, Any] = {'status': 'canon_text', 'time_start': None, 'time_end': None, 'location_id': None, 'participants': ce.get('participants') or card.get('participants') or [], 'causes': [], 'consequences': [], 'tags': []}
        full_ev.update(ce)
        full_ev.setdefault('durability', 'persistent')
        full_ev.setdefault('currency', 'current')
        full_ev.setdefault('supersedes', [])
        ordered_ev: dict[str, Any] = {}
        for k in ('id', 'status', 'durability', 'currency', 'supersedes', 'fact'):
            if k in full_ev:
                ordered_ev[k] = full_ev[k]
        for k, v in full_ev.items():
            if k not in ordered_ev:
                ordered_ev[k] = v
        full_events.append(ordered_ev)
    stored_card = dict(card)
    stored_card['status'] = 'canon_text'
    stored_card['events'] = full_events
    target_ms = chapter_path(root, chapter, config)
    if chapter_file is not None:
        text = read_text(chapter_file).strip()
        if not text:
            raise ValueError(f'chapter-file 为空：{chapter_file}')
        heading_count = len(re.findall('(?m)^#\\s*第[^\\n]+', text))
        if heading_count > 1:
            raise ValueError('chapter-file 包含多个章标题；请先拆出单章正文，避免把整批草稿误写进一章')
        new_ms_text = text + '\n'
    else:
        if not target_ms.is_file():
            raise ValueError(f'未提供 --chapter-file，且正史正文不存在：{target_ms}')
        new_ms_text = read_text(target_ms)
    old_events: list[dict[str, Any]] = []
    for _, e in iter_jsonl(root / 'memory' / 'events.jsonl'):
        if isinstance(e, dict):
            old_events.append(e)
    new_event_ids = {e['id'] for e in full_events if e.get('id')}
    retained = [e for e in old_events if (e.get('source') or {}).get('chapter') != chapter and str(e.get('id')) not in new_event_ids]
    from .lifecycle import apply_supersedes
    apply_supersedes(retained, full_events, card.get('supersedes'))
    all_events = retained + full_events
    staged_contents: list[tuple[Path, str]] = [(target_ms, new_ms_text), (root / 'memory' / 'chapter_cards' / f'{chapter:0{int(config['chapter_digits'])}d}.json', json.dumps(stored_card, ensure_ascii=False, indent=2) + '\n'), (root / 'memory' / 'events.jsonl', ''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in all_events)))]
    if update_outline:
        outline_files = sorted({r['file'] for r in parse_outline_rows(root)})
        for ofile in outline_files:
            lines = read_text(ofile).splitlines()
            changed = False
            new_lines: list[str] = []
            for line in lines:
                m = re.match('^(\\|\\s*' + str(chapter) + '\\s*\\|.*\\|)\\s*([^|]+?)\\s*(\\|\\s*)$', line)
                if m:
                    status_cell = m.group(2).strip().strip('`')
                    if status_cell in {'draft', 'planned'}:
                        new_lines.append(f'{m.group(1)} `canon_text` {m.group(3)}')
                        changed = True
                        continue
                new_lines.append(line)
            if changed:
                staged_contents.append((ofile, '\n'.join(new_lines) + '\n'))
    return (config, card, chapter, full_events, new_ms_text, staged_contents)

def _promote_stage_terms(root, card, staged_contents):
    new_terms_spec = card.get('new_terms', [])
    if not isinstance(new_terms_spec, list):
        raise ValueError('章节卡 new_terms 必须是数组（元素为术语名字符串，或含 term/reader_definition/explanation 的对象）')
    terms_file = root / 'memory' / 'terms.jsonl'
    merged_terms: list[dict[str, Any]] = []
    if terms_file.is_file():
        for _, t in iter_jsonl(terms_file):
            if isinstance(t, dict):
                merged_terms.append(t)
    declared_new_names: list[str] = []
    dirty_terms = not terms_file.is_file()
    for item in new_terms_spec:
        if isinstance(item, str):
            name = item.strip()
            if not name:
                raise ValueError('章节卡 new_terms 含空字符串')
            declared_new_names.append(name)
        elif isinstance(item, dict):
            name = item.get('term')
            if not isinstance(name, str) or not name.strip():
                raise ValueError('章节卡 new_terms 对象项必须含非空 term')
            name = name.strip()
            declared_new_names.append(name)
            existing_idx = next((i for i, t in enumerate(merged_terms) if t.get('term') == name), None)
            payload = dict(item)
            payload.pop('term', None)
            if existing_idx is not None:
                base = dict(merged_terms[existing_idx])
                base.update(payload)
                base['term'] = name
                merged_terms[existing_idx] = base
            else:
                used_ids = {t.get('id') for t in merged_terms}
                new_id = payload.get('id')
                if not isinstance(new_id, str) or not new_id or new_id in used_ids:
                    seq = len(merged_terms) + 1
                    while f'TERM-{seq:04d}' in used_ids:
                        seq += 1
                    new_id = f'TERM-{seq:04d}'
                new_entry: dict[str, Any] = {'id': new_id, 'term': name, 'aliases': [], 'status': 'active', 'explain_required': True, 'reader_definition': '', 'exclude_patterns': [], 'first_appearance': None, 'explanation': None, 'notes': ''}
                new_entry.update(payload)
                new_entry['id'] = new_id
                new_entry['term'] = name
                merged_terms.append(new_entry)
            dirty_terms = True
        else:
            raise ValueError('章节卡 new_terms 元素只能是字符串或对象')
    if dirty_terms:
        staged_contents.append((terms_file, ''.join((json.dumps(t, ensure_ascii=False) + '\n' for t in merged_terms))))
    return (dirty_terms, declared_new_names, new_terms_spec, terms_file)

def _promote_apply_verify(root, config, card, full_events, new_ms_text, staged_contents, chapter, declared_new_names, new_terms_spec, terms_file, allow_unupdated_characters, allow_coined_terms):
    touched: dict[Path, str | None] = {}
    try:
        for path, content in staged_contents:
            if path not in touched:
                touched[path] = read_text(path) if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        stale_chars: list[str] = []
        if not allow_unupdated_characters:
            participant_ids = {p for obj in [card] + full_events for p in obj.get('participants') or [] if isinstance(p, str) and p.startswith('CH-')}
            for cid in sorted(participant_ids):
                cp = root / 'memory' / 'characters' / f'{cid}.json'
                if not cp.is_file():
                    stale_chars.append(f'{cid}（无人物档案）')
                    continue
                cobj = load_json(cp)
                la = cobj.get('last_appearance')
                if isinstance(la, str) and la.isdigit():
                    la = int(la)
                if not isinstance(la, int) or la < chapter:
                    stale_chars.append(f'{cid}（last_appearance={cobj.get('last_appearance')} < {chapter}）')
        if stale_chars:
            raise ValueError('以下出场角色档案尚未更新到本章末，已回滚本次入账：' + '、'.join(stale_chars))
        if declared_new_names:
            staged_terms_now = [t for _, t in iter_jsonl(terms_file) if isinstance(t, dict)]
            unresolved_new: list[str] = []
            for nm in declared_new_names:
                found = any((t.get('term') == nm or nm in [a for a in t.get('aliases') or [] if isinstance(a, str)] for t in staged_terms_now))
                if not found:
                    unresolved_new.append(nm)
            if unresolved_new:
                raise ValueError('章节卡 new_terms 声明的新术语未在 memory/terms.jsonl 登记，已回滚本次入账：' + '、'.join(unresolved_new) + '。请在 new_terms 中直接给出含 term/reader_definition/explanation 的对象，或先写入 terms.jsonl。')
        coined_gate = str(config.get('coined_term_gate', 'error'))
        allowed_coined_this_time = sorted({w.strip() for w in allow_coined_terms or [] if isinstance(w, str) and w.strip()})
        if coined_gate in {'error', 'error_everywhere'}:
            card_extra_terms: list[str] = []
            for item in new_terms_spec:
                if isinstance(item, str):
                    card_extra_terms.append(item.strip())
                elif isinstance(item, dict) and isinstance(item.get('term'), str):
                    card_extra_terms.append(item['term'].strip())
                    for al in item.get('aliases') or []:
                        if isinstance(al, str):
                            card_extra_terms.append(al.strip())
            hard_coin, _ = discover_coined_terms_in_text(root, new_ms_text, load_config(root), extra_registered=card_extra_terms, allow_words=allowed_coined_this_time, exclude_prior_chapter=chapter)
            if hard_coin:
                detail = '、'.join((f'「{it['word']}」（首见第{it['first_para']}非空段{('，近似已有：' + '/'.join(it['similar_registered']) if it.get('similar_registered') else '')}，例句：{(it['examples'][0][1][:40] if it['examples'] else '')}…）' for it in hard_coin))
                raise ValueError('本章检出疑似临场私造/未登记新名词（在设定文档、先前正史与 terms.jsonl 中均无记录），已回滚本次入账：' + detail + '。处理方式三选一：①确为设定新名词——补进设定文档/terms.jsonl 并在正文首现处向读者解释（可写进本章卡 new_terms 对象）；' + '②只是普通物品或一次性比喻、非设定专名——经作者确认后加入 project.json 的 term_discovery_ignore（或本次加 --allow-coined-terms 临时放行，严禁模型为绕过校验自行豁免真设定）；' + '③本想用设定已有词（注意上方近似术语提示）——改正文用回设定原词。')
        errors, _ = validate_project(root)
        if errors:
            raise ValueError('入账后 validate 未通过，已回滚。首条错误：' + errors[0] + f'（共{len(errors)}条错误）')
    except Exception:
        for path, original in touched.items():
            if original is None:
                if path.exists():
                    path.unlink()
            else:
                path.write_text(original, encoding='utf-8')
        raise
    return allowed_coined_this_time

def promote_chapter(root: Path, card_path: Path, chapter_file: Path | None=None, update_outline: bool=False, allow_unupdated_characters: bool=False, allow_coined_terms: list[str] | None=None) -> list[str]:
    """Atomically write chapter text + chapter card + events.jsonl (+ outline status).

    Rolls back every touched file if character updates are missing or validation fails.
    """
    root = _resolve_cached(str(root))
    config, card, chapter, full_events, new_ms_text, staged_contents = _promote_prepare_stage(root, card_path, chapter_file, update_outline)
    dirty_terms, declared_new_names, new_terms_spec, terms_file = _promote_stage_terms(root, card, staged_contents)
    allowed_coined_this_time = _promote_apply_verify(root, config, card, full_events, new_ms_text, staged_contents, chapter, declared_new_names, new_terms_spec, terms_file, allow_unupdated_characters, allow_coined_terms)
    _, final_warnings = validate_project(root)
    messages = [f'已事务式入账第 {chapter} 章：正文、章节卡、{len(full_events)} 条事件已原子同步。', f'validate 通过（0 错误，{len(final_warnings)} 警告）。']
    if update_outline:
        messages.append('细纲对应行状态已同步为 canon_text（若该章存在细纲表行）。')
    messages.extend(['后续必做确认：①更新并写回当前出场人物 current_state / unresolved_ties / 认知（last_appearance 仅为底线检查）；②每满十章闭区间或修订旧章后重建受影响摘要与快照；③清理或重建引用本章的 context/ 旧上下文缓存；④运行 maintain 外置超窗人物历史（定期或每章均可，幂等），并用 audit 核对伏笔窗口与后续细纲漂移。', '事件保鲜提醒：每章 events 只写后文有约束力的跨章事实（一般2—5条）；单章打斗动作/场面流水写进 summary 与正文、或标 durability: episodic；被本章新状态覆盖的旧事件用新事件 supersedes 数组或卡顶层 supersedes 标记退役（只改 currency，不删ID与外键）。'])
    if dirty_terms or declared_new_names:
        messages.append(f'术语账本已同步：章节卡声明 new_terms {len(declared_new_names)} 项均已核验解释引文通过。可用 `terms --autofill` 补齐缺失的客观 first_appearance。')
    if allowed_coined_this_time:
        messages.append('本次经 --allow-coined-terms 显式豁免入账的候选词（仅限本次，未长期豁免）：' + '、'.join(allowed_coined_this_time) + '——请确认它们不是漏登记的真设定名词。')
    _, _, _, unintro_cands = inspect_terms(root, load_config(root))
    new_ch_cands = [c for c in unintro_cands if c in new_ms_text]
    if new_ch_cands:
        messages.append('提醒：本章出现以下设定文档候选词但尚未登记进 terms.jsonl，请确认首现解释是否到位：' + '、'.join(new_ch_cands[:20]))
    return messages
