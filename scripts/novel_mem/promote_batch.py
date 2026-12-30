from __future__ import annotations
from typing import Any
from pathlib import Path
import copy
import json
import re
import tempfile
from .io import chapter_path, iter_jsonl, load_config, load_json, parse_draft_chapters, quote_in_paragraphs, read_non_empty_lines, read_text, write_json
from .terms import autofill_first_appearance
from .lifecycle import maintain_project
from .validate import validate_project
from .audit import audit_project
from .context_build import build_context
from .promote import promote_chapter
from .batch_expand import CharLedger, apply_foreshadowing_delta, extract_title, locate_quote_range, normalize_new_terms, normalize_state_changes, resolve_ev_refs

_CARD_INPUT_ONLY = {'chapter_file', 'characters', 'foreshadowing'}


class _ProjectBackup:
    """In-memory byte backup for full rollback across memory, outlines, context, drafts and target manuscripts."""

    def __init__(self, root: Path, extra_paths: list[Path]) -> None:
        self.root = root
        self.base_dirs = [root / d for d in ('memory', 'outlines', 'context', 'drafts')]
        self.extra = [Path(p) for p in extra_paths]
        self.files: dict[Path, bytes] = {}
        for d in self.base_dirs:
            if d.is_dir():
                for p in d.rglob('*'):
                    if p.is_file():
                        self.files[p] = p.read_bytes()
        for p in self.extra:
            if p.is_file():
                self.files[p] = p.read_bytes()

    def restore(self) -> None:
        tracked_now: set[Path] = set()
        for d in self.base_dirs:
            if d.is_dir():
                for p in d.rglob('*'):
                    if p.is_file():
                        tracked_now.add(p)
        for p in self.extra:
            if p.is_file():
                tracked_now.add(p)
        for p in tracked_now - set(self.files):
            try:
                p.unlink()
            except OSError:
                pass
        for p, data in self.files.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists() or p.read_bytes() != data:
                p.write_bytes(data)
        _prune_empty_draft_dirs(self.root)


def _prune_empty_draft_dirs(root: Path) -> None:
    ddir = root / 'drafts'
    if not ddir.is_dir():
        return
    subdirs = [p for p in ddir.rglob('*') if p.is_dir()]
    for p in sorted(subdirs, key=lambda x: len(x.parts), reverse=True):
        try:
            if not any(p.iterdir()):
                p.rmdir()
        except OSError:
            pass


def _resolve_drafts(root: Path, items: list[dict[str, Any]], tmp_dir: Path) -> tuple[dict[int, dict[str, Any]], dict[Path, set[int]]]:
    explicit_paths: set[Path] = set()
    for it in items:
        cf = it.get('chapter_file')
        if cf:
            p = Path(cf)
            explicit_paths.add(p.resolve() if p.is_absolute() else (root / p).resolve())
    candidates = set(explicit_paths)
    ddir = root / 'drafts'
    if ddir.is_dir():
        candidates.update(p.resolve() for p in ddir.rglob('*.md') if p.is_file())
    if not candidates:
        raise ValueError('未找到任何草稿 .md 文件；请提供 chapter_file 或在 drafts/ 中放置草稿')
    parsed = parse_draft_chapters(sorted(candidates))
    file_chs: dict[Path, set[int]] = {}
    for e in parsed:
        file_chs.setdefault(Path(e['path']).resolve(), set()).add(int(e['chapter']))
    by_pair = {(Path(e['path']).resolve(), int(e['chapter'])): e for e in parsed}
    ch_map: dict[int, list[dict[str, Any]]] = {}
    for e in parsed:
        ch_map.setdefault(int(e['chapter']), []).append(e)
    out: dict[int, dict[str, Any]] = {}
    for it in items:
        ch = int(it['chapter'])
        if it.get('chapter_file'):
            p = Path(it['chapter_file'])
            rp = p.resolve() if p.is_absolute() else (root / p).resolve()
            if rp not in explicit_paths or not rp.is_file():
                raise ValueError(f'草稿文件不存在：{it["chapter_file"]}')
            entry = by_pair.get((rp, ch))
            if entry is None:
                raise ValueError(f'文件 {it["chapter_file"]} 中未找到第 {ch} 章（注意 # 第X章 标题章号须与 chapter 字段一致）')
        else:
            cands = ch_map.get(ch) or []
            if len(cands) != 1:
                raise ValueError(f'第 {ch} 章未指定 chapter_file 且在 drafts/ 下定位不唯一（候选 {len(cands)} 个）；请显式写 chapter_file')
            entry = cands[0]
        text = '\n\n'.join(entry['lines']) + '\n'
        single = (tmp_dir / f'draft_{ch:06d}.md').resolve()
        single.write_text(text, encoding='utf-8')
        out[ch] = {
            'text': text, 'lines': [l for l in text.splitlines() if l.strip()],
            'single_file': single, 'src_file': Path(entry['path']).resolve(),
            'raw_title': entry.get('title') or '', 'file_chs': file_chs,
        }
    return out, file_chs


def _expand_events(ch: int, ch_spec: dict[str, Any], lines: list[str], text: str, rel_ms: str, participants: list[str], ledger: CharLedger) -> list[dict[str, Any]]:
    raw_evs = ch_spec.get('events')
    if not isinstance(raw_evs, list) or not raw_evs:
        raise ValueError(f'第{ch}章 events 不能为空（每章 2—5 条跨章约束事件，含 fact 与连续原文 quote）')
    out: list[dict[str, Any]] = []
    for seq, ev in enumerate(raw_evs, start=1):
        if not isinstance(ev, dict) or not str(ev.get('fact') or '').strip():
            raise ValueError(f'第{ch}章 events[{seq}] 缺少非空 fact（跨章约束事实描述）')
        quote = ev.get('quote')
        if ev.get('paragraphs') is not None:
            paras_in = ev['paragraphs']
            if not quote_in_paragraphs(text, paras_in, quote or ''):
                raise ValueError(f'第{ch}章事件#{seq} 引文不在指定段落 {paras_in} 内：{str(quote)[:50]}')
            p_list = [int(paras_in[0]), int(paras_in[-1])] if isinstance(paras_in, list) else [int(paras_in[0])]
        else:
            p_list = locate_quote_range(lines, quote, f'第{ch}章事件#{seq}')
        eid = str(ev.get('id') or f'EV-{ch:06d}-{seq:02d}')
        ev_part = [ledger.resolve(x) for x in ev['participants']] if ev.get('participants') is not None else list(participants)
        src_extra = {k: v for k, v in (ev.get('source') or {}).items() if k not in ('chapter', 'path', 'paragraphs', 'quote')} if isinstance(ev.get('source'), dict) else {}
        src = {**src_extra, 'chapter': ch, 'path': rel_ms, 'paragraphs': p_list, 'quote': quote}
        full_ev: dict[str, Any] = {
            'status': 'canon_text', 'time_start': ev.get('time_start', ch_spec.get('time_start')),
            'time_end': ev.get('time_end', ch_spec.get('time_end')), 'location_id': ev.get('location_id'),
            'participants': ev_part, 'causes': resolve_ev_refs(ev.get('causes'), ch, len(raw_evs), []),
            'consequences': resolve_ev_refs(ev.get('consequences'), ch, len(raw_evs), []),
            'tags': list(ev.get('tags') or []),
        }
        for k, v in ev.items():
            if k not in _EVENT_RESERVED and k not in full_ev and k != 'supersedes':
                full_ev[k] = v
        full_ev.setdefault('durability', 'persistent')
        full_ev.setdefault('currency', 'current')
        full_ev.setdefault('supersedes', [])
        if ev.get('supersedes'):
            full_ev['supersedes'] = resolve_ev_refs(ev['supersedes'], ch, len(raw_evs), [])
        full_ev.update({'id': eid, 'fact': str(ev['fact']).strip(), 'participants': ev_part, 'source': src})
        out.append(full_ev)
    return out


_EVENT_RESERVED = {'id', 'fact', 'quote', 'paragraphs', 'source'}


def _auto_participants(lines: list[str], ledger: CharLedger) -> list[str]:
    body = '\n'.join(lines[1:]) if lines and lines[0].startswith('#') else '\n'.join(lines)
    found: list[str] = []
    for cid in sorted(ledger.chars):
        obj = ledger.chars[cid]
        names = [str(obj.get('name') or '').strip()]
        needles = names + [str(a).strip() for a in (obj.get('aliases') or []) if isinstance(a, str) and len(a.strip()) >= 2]
        if any(n and n in body for n in needles):
            found.append(cid)
    return found


def _expand_batch(root: Path, spec: dict[str, Any], config: dict[str, Any], tmp_dir: Path) -> dict[str, Any]:
    raw_items = spec.get('chapters')
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError('promote-batch 输入必须含非空 chapters 数组')
    ch_seen: set[int] = set()
    for it in raw_items:
        if not isinstance(it, dict) or not isinstance(it.get('chapter'), int) or it['chapter'] < 1:
            raise ValueError('chapters 每项须为含正整数 chapter 的对象')
        if it['chapter'] in ch_seen:
            raise ValueError(f'输入 chapters 中第 {it["chapter"]} 章重复')
        ch_seen.add(it['chapter'])
    sorted_items = sorted(raw_items, key=lambda x: x['chapter'])
    drafts_map, file_chs = _resolve_drafts(root, sorted_items, tmp_dir)
    ledger = CharLedger(root, config)
    for pk in ('character_profiles', 'new_characters'):
        for key, pspec in (spec.get(pk) or {}).items():
            if isinstance(pspec, dict):
                ledger.upsert_profile(str(key), pspec)
    loops_list = [copy.deepcopy(l) for _, l in iter_jsonl(root / 'memory' / 'foreshadowing.jsonl') if isinstance(l, dict)]
    loops_map = {str(l['id']): l for l in loops_list if l.get('id')}
    max_notes = int(config.get('max_loop_notes_chars_warn', 300))
    ms_lines_cache: dict[int, tuple[list[str], str]] = {}

    def lines_resolver(qch: int) -> tuple[list[str], str]:
        if qch in drafts_map:
            info = drafts_map[qch]
            p = chapter_path(root, qch, config)
            return info['lines'], str(p.relative_to(root)).replace('\\', '/')
        if qch not in ms_lines_cache:
            p = chapter_path(root, qch, config)
            if not p.is_file():
                raise ValueError(f'术语解释或引文引用第 {qch} 章，但该章正文与草稿均不存在')
            ms_lines_cache[qch] = (read_non_empty_lines(p), str(p.relative_to(root)).replace('\\', '/'))
        return ms_lines_cache[qch]

    plans: list[dict[str, Any]] = []
    created_names: dict[str, str] = {}
    for cid in sorted(ledger.new_ids):
        created_names[str(ledger.chars[cid]['name'])] = cid
    for item in sorted_items:
        ch = int(item['chapter'])
        dinfo = drafts_map[ch]
        ms_p = chapter_path(root, ch, config)
        rel_ms = str(ms_p.relative_to(root)).replace('\\', '/')
        raw_part = item.get('participants')
        if raw_part is not None:
            part: list[str] = []
            for x in raw_part:
                cid = ledger.resolve(x)
                if cid not in part:
                    part.append(cid)
        else:
            part = _auto_participants(dinfo['lines'], ledger)
        events = _expand_events(ch, item, dinfo['lines'], dinfo['text'], rel_ms, part, ledger)
        syn_sc, t_chars = ledger.apply_chapter_characters(ch, item.get('characters') or {}, events)
        kc_card, t_know = ledger.apply_knowledge(ch, item.get('knowledge_changes') or [], len(events))
        fc_card, resolved_now = apply_foreshadowing_delta(loops_list, loops_map, ch, item, events, max_notes)
        ev_part_all = [pid for e in events for pid in (e.get('participants') or []) if isinstance(pid, str) and pid.startswith('CH-')]
        seen_cids = list(dict.fromkeys(part + sorted(t_chars) + ev_part_all + sorted(t_know)))
        ledger.touch_appearance(ch, seen_cids, rel_ms)
        dirty_cids = set(seen_cids)
        ledger.cleanup_resolved_ties(resolved_now, dirty_cids)
        state_changes = normalize_state_changes(item.get('state_changes'), syn_sc, ch, len(events), ledger, events[-1]['id'])
        new_terms = normalize_new_terms(item.get('new_terms'), ch, lines_resolver)
        summary = str(item.get('summary') or '').strip() or '；'.join(e['fact'] for e in events)
        pov_raw = item.get('pov')
        pov = [ledger.maybe_resolve(x) for x in pov_raw] if isinstance(pov_raw, list) else ledger.maybe_resolve(pov_raw) if pov_raw is not None else []
        card: dict[str, Any] = {
            'chapter': ch, 'title': extract_title(item['title'], ch) if item.get('title') else extract_title(dinfo['raw_title'], ch),
            'status': 'canon_text', 'summary': summary, 'pov': pov,
            'time_start': item.get('time_start'), 'time_end': item.get('time_end'), 'location': item.get('location') or [],
            'participants': part, 'events': events, 'state_changes': state_changes,
            'knowledge_changes': kc_card, 'foreshadowing_changes': fc_card, 'new_terms': new_terms,
            'open_questions': list(item.get('open_questions') or []),
        }
        for k, v in item.items():
            if k not in _CARD_INPUT_ONLY and k not in card and k not in ('summary', 'title', 'pov', 'time_start', 'time_end', 'location', 'open_questions'):
                card[k] = v
        for cid in dirty_cids:
            char_obj = ledger.chars[cid]
            la = char_obj.get('last_appearance')
            if isinstance(la, int) and la < ch:
                char_obj['last_appearance'] = ch
        plans.append({
            'chapter': ch, 'card': card, 'text': dinfo['text'], 'chapter_file': dinfo['single_file'],
            'src_file': dinfo['src_file'], 'chars_snapshot': {cid: copy.deepcopy(ledger.chars[cid]) for cid in dirty_cids},
            'loops_snapshot': copy.deepcopy(loops_list), 'ms_path': ms_p,
        })
    return {'plans': plans, 'file_chs': file_chs, 'created': created_names}


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')


def _deep_merge(base: Any, patch: Any) -> Any:
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return copy.deepcopy(patch)
    out = dict(base)
    for k, v in patch.items():
        out[k] = _deep_merge(out[k], v) if k in out else copy.deepcopy(v)
    return out


def _short_val(v: Any, cap: int) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = ' '.join(s.split())
    return s if len(s) <= cap else s[:cap - 1] + '…'


def _write_snapshot(root: Path, config: dict[str, Any], latest_canon: int, snapshot_spec: Any) -> Path:
    state_dir = root / 'memory' / 'state'
    state_dir.mkdir(parents=True, exist_ok=True)
    existing: list[tuple[int, Path]] = []
    for p in state_dir.glob('*.json'):
        try:
            obj = load_json(p)
            if isinstance(obj, dict) and isinstance(obj.get('chapter'), int):
                existing.append((int(obj['chapter']), p))
        except (OSError, ValueError):
            continue
    snap: dict[str, Any] = {}
    if existing:
        _, newest_p = max(existing, key=lambda x: (x[0], x[1].name))
        loaded = load_json(newest_p)
        if isinstance(loaded, dict):
            snap = copy.deepcopy(loaded)
    if isinstance(snapshot_spec, dict):
        if isinstance(snapshot_spec.get('patch'), dict):
            snap = _deep_merge(snap, snapshot_spec['patch'])
        for k, v in snapshot_spec.items():
            if k not in ('chapter', 'status', 'pending_loops', 'patch'):
                snap = _deep_merge(snap, {k: v})
    digits = int(config['chapter_digits'])
    last_card = load_json(root / 'memory' / 'chapter_cards' / f'{latest_canon:0{digits}d}.json')
    snap['chapter'] = latest_canon
    snap['status'] = 'canon_text'
    if not snapshot_spec or (isinstance(snapshot_spec, dict) and not snapshot_spec.get('time')):
        t_val = (last_card.get('time_end') or last_card.get('time_start')) if isinstance(last_card, dict) else None
        if t_val:
            snap['time'] = t_val
    pending = [str(l['id']) for _, l in iter_jsonl(root / 'memory' / 'foreshadowing.jsonl') if isinstance(l, dict) and l.get('status') in {'open', 'advanced'} and l.get('id')]
    snap['pending_loops'] = sorted(set(pending))
    target = state_dir / f'{latest_canon:0{digits}d}.json'
    write_json(target, snap)
    return target


def _write_interval_summary(root: Path, config: dict[str, Any], latest_canon: int, summary_note: str | None) -> Path:
    digits = int(config['chapter_digits'])
    start = ((latest_canon - 1) // 10) * 10 + 1
    end_full = start + 9
    end = min(latest_canon, end_full)
    is_full = end == end_full
    tag = '标准十章闭区间' if is_full else '临时摘要，真实覆盖区间，满十章后合并删除'
    sdir = root / 'memory' / 'summaries'
    sdir.mkdir(parents=True, exist_ok=True)
    target_name = f'{start:06d}-{end:06d}.md'
    lines = [
        f'# 区间摘要 {start:06d}-{end:06d}（{tag}）', '',
        f'- **覆盖范围**：第 {start}—{end} 章（真实闭区间 {start:06d}—{end:06d}，全部 canon_text）',
        f'- **来源章节**：`manuscript/chapters/{start:06d}.md`—`manuscript/chapters/{end:06d}.md`',
        '- **生成说明**：由 promote-batch 依据定稿章节卡与当前账本自动汇总；事实以正史原文与章节卡为准',
    ]
    if summary_note and str(summary_note).strip():
        lines.append(f'- **区间主线**：{str(summary_note).strip()}')
    lines.extend(['', '## 一、章节概要与关键因果', ''])
    freq: dict[str, int] = {}
    for ch in range(start, end + 1):
        cp = root / 'memory' / 'chapter_cards' / f'{ch:0{digits}d}.json'
        if not cp.is_file():
            continue
        card = load_json(cp)
        ev_ids = '、'.join(str(e.get('id')) for e in card.get('events') or [] if isinstance(e, dict) and e.get('id'))
        oq = card.get('open_questions') or []
        oq_s = f'｜待核：{_short_val(oq[0], 40)}' if oq else ''
        lines.append(f'- **第{ch}章《{card.get("title", "")}》**：{card.get("summary", "")}（{ev_ids}）{oq_s}')
        for p in card.get('participants') or []:
            if isinstance(p, str) and p.startswith('CH-'):
                freq[p] = freq.get(p, 0) + 1
    lines.extend(['', f'## 二、截至第{end}章末主要人物状态', ''])
    cands = []
    for cid in freq:
        cp = root / 'memory' / 'characters' / f'{cid}.json'
        if cp.is_file():
            obj = load_json(cp)
            la = obj.get('last_appearance')
            la_i = int(la) if isinstance(la, str) and la.isdigit() else la if isinstance(la, int) else 0
            cands.append((la_i, freq[cid], cid, obj))
    cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
    for _, _, cid, obj in cands[:12]:
        cs_parts = [f'{k}={_short_val(v, 55)}' for k, v in (obj.get('current_state') or {}).items() if v is not None]
        cs_text = _short_val('；'.join(cs_parts), 280) or '—'
        ties = [str(t) for t in (obj.get('unresolved_ties') or [])][-2:]
        tie_s = f'｜牵挂：{_short_val("；".join(ties), 90)}' if ties else ''
        lines.append(f'- **{obj.get("name", cid)}（{cid}）**：{cs_text}{tie_s}')
    active, closed = [], []
    for _, loop in iter_jsonl(root / 'memory' / 'foreshadowing.jsonl'):
        if not isinstance(loop, dict) or not loop.get('id'):
            continue
        fid = str(loop['id'])
        if loop.get('status') in {'open', 'advanced'}:
            surf = _short_val(loop.get('surface_meaning') or loop.get('true_meaning') or '', 60)
            notes = _short_val(loop.get('notes') or '', 150)
            active.append(f'- `{fid}`（{loop.get("status")}，truth_status={loop.get("truth_status", "planned")}）：{surf}' + (f'｜{notes}' if notes else ''))
        elif loop.get('status') in {'resolved', 'abandoned'}:
            closed.append(f'{fid}({loop.get("status")})')
    lines.extend(['', '## 三、活跃伏笔清单（与 foreshadowing.jsonl 同步，仅含 open/advanced）', ''])
    lines.extend(active or ['- 当前无 open/advanced 状态伏笔'])
    if closed:
        lines.extend(['', '- 已闭合/废弃伏笔（不再作未结悬念）：' + '、'.join(closed)])
    for old_p in sdir.glob(f'{start:06d}-*.md'):
        if old_p.name != target_name and re.fullmatch(r'\d{6}-\d{6}\.md', old_p.name):
            old_p.unlink()
    target = sdir / target_name
    target.write_text('\n'.join(lines).rstrip() + '\n', encoding='utf-8')
    return target


def _refresh_context(root: Path, next_ch: int, build_next: bool, keep_context: bool, ctx_chars: list[str], ctx_keywords: list[str], context_span: int = 3) -> tuple[Path | None, int, int]:
    cdir = root / 'context'
    cdir.mkdir(parents=True, exist_ok=True)
    if not keep_context:
        for p in cdir.glob('*.md'):
            if '基础上下文' in p.name or p.name.startswith('盲读审校包_'):
                p.unlink()
    span = max(1, int(context_span or 1))
    if not build_next:
        return None, 0, span
    if span > 1:
        end_n = next_ch + span - 1
        content = build_context(root, next_ch, ctx_chars, ctx_keywords, batch_end=end_n)
        fname = f'第{next_ch}-{end_n}章_基础上下文.md'
    else:
        content = build_context(root, next_ch, ctx_chars, ctx_keywords)
        fname = f'第{next_ch}章_基础上下文.md'
    out = cdir / fname
    out.write_text(content, encoding='utf-8')
    return out, len(content), span


def promote_batch(root: Path, input_path: Path | str | dict[str, Any], keep_drafts: bool=False, keep_input: bool=False, keep_context: bool=False, build_next_context: bool=True, update_outline: bool=True, allow_coined_terms: list[str] | None=None, strict_warnings: bool=True, context_span: int | None=None) -> dict[str, Any]:
    """One-command batch finalize: expand compact JSON -> per-chapter ledger delta + native promote_chapter -> full closeout.

    Any error (quote/coined-term/character/new-term/validate/warning) rolls back every file to pre-call bytes.
    """
    root = Path(root).resolve()
    config = load_config(root)
    input_file = None if isinstance(input_path, dict) else Path(input_path).resolve()
    spec = load_json(input_file) if input_file is not None else input_path
    if not isinstance(spec, dict):
        raise ValueError('promote-batch 输入 JSON 顶层必须是对象')
    _, pre_warnings = validate_project(root)
    pre_warn_set = set(pre_warnings)
    with tempfile.TemporaryDirectory(prefix='nm_promote_batch_') as tmp_s:
        tmp_dir = Path(tmp_s)
        expanded = _expand_batch(root, spec, config, tmp_dir)
        plans: list[dict[str, Any]] = expanded['plans']
        batch_chs = {p['chapter'] for p in plans}
        extra = [p['ms_path'] for p in plans]
        if input_file is not None:
            extra.append(input_file)
        backup = _ProjectBackup(root, extra)
        try:
            total_events = 0
            for plan in plans:
                for cid, cobj in plan['chars_snapshot'].items():
                    write_json(root / 'memory' / 'characters' / f'{cid}.json', cobj)
                if plan['loops_snapshot'] or (root / 'memory' / 'foreshadowing.jsonl').is_file():
                    _write_jsonl(root / 'memory' / 'foreshadowing.jsonl', plan['loops_snapshot'])
                ch = plan['chapter']
                card_p = tmp_dir / f'card_{ch:06d}.json'
                write_json(card_p, plan['card'])
                promote_chapter(root, card_p, plan['chapter_file'], update_outline=update_outline, allow_unupdated_characters=False, allow_coined_terms=allow_coined_terms)
                if read_text(plan['ms_path']).strip() != plan['text'].strip():
                    raise RuntimeError(f'第{ch}章正史写入后与定稿草稿不一致，已整批回滚')
                total_events += len(plan['card']['events'])
            autofill_first_appearance(root)
            drafts_deleted: list[str] = []
            if not keep_drafts:
                src_files = {p['src_file'] for p in plans}
                for sf in sorted(src_files, key=str):
                    fchs = expanded['file_chs'].get(sf, set())
                    drafts_root = (root / 'drafts').resolve()
                    if sf.is_file() and sf.is_relative_to(drafts_root) and fchs and fchs <= batch_chs:
                        sf.unlink()
                        drafts_deleted.append(sf.name)
                _prune_empty_draft_dirs(root)
            ms_nums = [int(p.stem) for p in (root / 'manuscript' / 'chapters').glob('*.md') if p.stem.isdigit()]
            latest_canon = max(ms_nums) if ms_nums else max(batch_chs)
            snap_p = _write_snapshot(root, config, latest_canon, spec.get('snapshot'))
            sum_p = _write_interval_summary(root, config, latest_canon, spec.get('summary_note') or spec.get('summary_notes'))
            ctx_chars = [str(x) for x in spec.get('context_characters') or []]
            span_in = context_span if context_span is not None else spec.get('context_span', config.get('next_context_span', 3))
            ctx_p, ctx_chars_len, used_span = _refresh_context(root, latest_canon + 1, build_next_context, keep_context, ctx_chars, [str(x) for x in spec.get('context_keywords') or []], int(span_in))
            maintain_msgs = maintain_project(root)
            errors, warnings = validate_project(root)
            a_err, _, advisories = audit_project(root)
            new_warnings = [w for w in warnings if w not in pre_warn_set]
            if errors or a_err:
                raise ValueError('收尾 validate/audit 未通过，已整批回滚：' + (errors or a_err)[0] + f'（共{len(errors or a_err)}条错误）')
            if strict_warnings and new_warnings:
                raise ValueError('promote-batch 新增校验警告，已整批回滚：' + new_warnings[0][:180] + f'（共{len(new_warnings)}条新警告）')
        except Exception:
            backup.restore()
            raise
    if input_file is not None and not keep_input and input_file.is_file():
        input_file.unlink()
    return {
        'promoted': [p['chapter'] for p in plans], 'events': total_events,
        'created_characters': expanded['created'], 'drafts_deleted': drafts_deleted,
        'snapshot': snap_p.relative_to(root).as_posix(), 'summary': sum_p.relative_to(root).as_posix(),
        'context': ctx_p.relative_to(root).as_posix() if ctx_p else None, 'context_chars': ctx_chars_len,
        'context_span': used_span if ctx_p else 0,
        'validate_errors': len(errors), 'validate_warnings': len(warnings), 'new_warnings': len(new_warnings),
        'maintain_summary': maintain_msgs[0] if maintain_msgs else '', 'advisories': advisories,
    }


def format_promote_batch_report(res: dict[str, Any], max_advisories: int=14) -> list[str]:
    """Render compact terminal report (keeps model stdout token cost small)."""
    out = [
        f"批量定稿完成：第 {', '.join(str(c) for c in res['promoted'])} 章已入正史（{res['events']} 条事件），validate {res['validate_errors']} 错 {res['validate_warnings']} 警（新增警告 {res['new_warnings']}）。",
        f"快照：{res['snapshot']}｜区间摘要：{res['summary']}",
        f"上下文缓存：{res['context'] or '未生成'}" + (f"（预生成未来 {res['context_span']} 章共享包，{res['context_chars']} 字符；续写下一批直接 Read 此包，勿重复跑 build-context）" if res['context'] else '') + f"｜删除已定稿草稿文件 {len(res['drafts_deleted'])} 个。",
    ]
    if res['created_characters']:
        pairs = '、'.join(f'{n}={cid}' for n, cid in res['created_characters'].items())
        out.append(f'新建人物ID映射：{pairs}')
    out.append(f'maintain：{res["maintain_summary"]}')
    adv = res['advisories']
    if adv:
        out.append(f'audit 审校提示 {len(adv)} 条（前 {min(len(adv), max_advisories)} 条，请人工核对后续 planned 细纲防撞）：')
        out.extend(f'  · {a}' for a in adv[:max_advisories])
    return out
