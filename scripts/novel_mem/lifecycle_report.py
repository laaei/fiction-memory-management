from __future__ import annotations
from typing import Any
from pathlib import Path
import json
from .io import iter_jsonl, load_config, load_json

EVENT_LIFECYCLE_KEYS = ('durability', 'currency', 'supersedes')


def event_chapter(event: dict[str, Any]) -> int:
    src = event.get('source')
    ch = src.get('chapter') if isinstance(src, dict) else None
    return int(ch) if isinstance(ch, int) else 0


def iter_chapter_events(root: Path, chapter: int) -> list[dict[str, Any]]:
    """All canonical events belonging to one chapter, from events.jsonl or the chapter card fallback."""
    root = Path(root)
    out: list[dict[str, Any]] = []
    ep = root / 'memory' / 'events.jsonl'
    if ep.is_file():
        for _, ev in iter_jsonl(ep):
            if isinstance(ev, dict) and event_chapter(ev) == chapter:
                out.append(ev)
    if out:
        return out
    digits = int(load_config(root).get('chapter_digits', 6))
    cp = root / 'memory' / 'chapter_cards' / f'{chapter:0{digits}d}.json'
    if cp.is_file():
        try:
            card = load_json(cp)
        except (OSError, ValueError):
            card = None
        if isinstance(card, dict):
            for ev in card.get('events') or []:
                if isinstance(ev, dict) and event_chapter(ev) == chapter:
                    out.append(ev)
    return out


def _summarize_ids(ids: list[str], limit: int=6) -> str:
    if len(ids) <= limit:
        return '、'.join(ids)
    return '、'.join(ids[:limit]) + f' 等 {len(ids)} 条'


def _lifecycle_state(events: list[dict[str, Any]]) -> tuple[list[int], list[int]]:
    by_ch: dict[int, list[dict[str, Any]]] = {}
    for ev in events:
        if isinstance(ev, dict):
            by_ch.setdefault(event_chapter(ev), []).append(ev)
    full = sorted(ch for ch, es in by_ch.items() if ch >= 1 and es and all(any(k in e for k in EVENT_LIFECYCLE_KEYS) for e in es))
    missing = sorted(ch for ch, es in by_ch.items() if ch >= 1 and es and not any(any(k in e for k in EVENT_LIFECYCLE_KEYS) for e in es))
    return full, missing


def lifecycle_hygiene_advisories(root: Path, events: list[dict[str, Any]], config: dict[str, Any]) -> list[str]:
    """Informational audit reminders: episodic/closed counts and chapters lacking lifecycle fields."""
    if not events:
        return []
    full, missing = _lifecycle_state(events)
    out: list[str] = []
    min_ch = int(config.get('lifecycle_advisory_min_chapter', 25))
    ep_ids = [str(e.get('id')) for e in events if isinstance(e, dict) and str(e.get('durability') or '') == 'episodic']
    if ep_ids:
        out.append(f'episodic 单章过程事件共 {len(ep_ids)} 条（{_summarize_ids(ep_ids)}）：默认不进 build-context 候选池，需回看时用 `build-context --keyword 第N章` 或 `EV-ID` 定向召回。')
    closed_ids = [str(e.get('id')) for e in events if isinstance(e, dict) and str(e.get('currency') or '') in {'closed', 'superseded'}]
    if closed_ids:
        out.append(f'已闭合/被覆盖事件（currency=closed/superseded）共 {len(closed_ids)} 条（{_summarize_ids(closed_ids)}）：默认不回上下文；新状态再覆盖旧状态时，在新事件写 `supersedes: [旧EV-ID]` 自动退役。')
    if full:
        out.append(f'已显式写入生命周期字段的事件：{len(full)} 章（durability/currency/supersedes 齐全，如第 {_summarize_ids([str(c) for c in full], 8)} 章）。')
    old_missing = [c for c in missing if c >= min_ch]
    if old_missing:
        out.append(f'第 {_summarize_ids([str(c) for c in old_missing], 8)} 章事件整章缺 durability/currency/supersedes 字段（旧写法）：默认按 persistent/current 检索，若其中有单章动作流水或被覆盖状态请补标 episodic/closed/superseded。')
    return out


def _ordered_event(ev: dict[str, Any]) -> dict[str, Any]:
    ordered: dict[str, Any] = {}
    for k in ('id', 'status', 'durability', 'currency', 'supersedes', 'fact'):
        if k in ev:
            ordered[k] = ev[k]
    for k, v in ev.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


def _apply_annotations(rows: list[dict[str, Any]], annotate: dict[str, dict[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    by_id = {str(ev['id']): ev for ev in rows if isinstance(ev, dict) and ev.get('id')}
    unknown = sorted(set(annotate) - set(by_id))
    if unknown:
        raise ValueError(f'annotate 引用了不存在的事件 ID：{"、".join(unknown)}')
    changed: list[str] = []
    episodic: list[str] = []
    closed: list[str] = []
    for ev in rows:
        eid = str(ev.get('id') or '')
        if not eid:
            continue
        patch = annotate.get(eid) or {}
        dur = patch.get('durability', ev.get('durability', 'persistent'))
        cur = patch.get('currency', ev.get('currency', 'current'))
        sup = patch.get('supersedes', ev.get('supersedes', []))
        if dur not in {'persistent', 'episodic'}:
            raise ValueError(f'事件 {eid} durability 取值非法：{dur}')
        if cur not in {'current', 'superseded', 'closed'}:
            raise ValueError(f'事件 {eid} currency 取值非法：{cur}')
        if not isinstance(sup, list) or not all(isinstance(x, str) and x.strip() for x in sup):
            raise ValueError(f'事件 {eid} 的 supersedes 必须是非空事件ID字符串数组')
        new_vals = {'durability': dur, 'currency': cur, 'supersedes': [x.strip() for x in sup]}
        touched = False
        for k, v in new_vals.items():
            if ev.get(k) != v:
                ev[k] = v
                touched = True
        if touched:
            changed.append(eid)
            if dur == 'episodic':
                episodic.append(eid)
            if cur in {'closed', 'superseded'}:
                closed.append(eid)
    for eid, patch in annotate.items():
        if eid not in by_id:
            continue
        source = by_id[eid]
        sup = patch.get('supersedes')
        if not sup:
            continue
        if isinstance(sup, str):
            sup = [sup]
        if not isinstance(sup, list) or not all(isinstance(x, str) and x.strip() for x in sup):
            raise ValueError(f'事件 {eid} 的 annotate.supersedes 必须是事件 ID 字符串数组')
        cleaned = [x.strip() for x in sup]
        if source.get('supersedes') != cleaned:
            source['supersedes'] = cleaned
            if eid not in changed:
                changed.append(eid)
        for tid in cleaned:
            if tid == eid:
                raise ValueError(f'事件 {eid} 的 supersedes 不能指向自身')
            target = by_id.get(tid)
            if target is None:
                raise ValueError(f'事件 {eid} 的 annotate.supersedes 引用了不存在的事件 ID：{tid}')
            if target.get('currency') != 'superseded':
                target['currency'] = 'superseded'
                changed.append(tid)
                closed.append(tid)
            sby = list(target.get('superseded_by') or [])
            if eid not in sby:
                sby.append(eid)
                target['superseded_by'] = sby
    for idx, ev in enumerate(rows):
        rows[idx] = _ordered_event(ev)
    return changed, episodic, closed


def _sync_cards(cards_dir: Path, digits: int, rows: list[dict[str, Any]]) -> dict[Path, dict[str, Any]]:
    ev_by_id = {str(e.get('id')): e for e in rows if isinstance(e, dict) and e.get('id')}
    updates: dict[Path, dict[str, Any]] = {}
    for cp in sorted(cards_dir.glob('*.json')):
        if not cp.stem.isdigit():
            continue
        try:
            card = load_json(cp)
        except (OSError, ValueError):
            continue
        if not isinstance(card, dict) or not isinstance(card.get('events'), list):
            continue
        dirty = False
        for ce in card['events']:
            if not isinstance(ce, dict):
                continue
            src_ev = ev_by_id.get(str(ce.get('id')))
            if src_ev is None:
                continue
            for k in EVENT_LIFECYCLE_KEYS + ('superseded_by',):
                if k in src_ev and ce.get(k) != src_ev[k]:
                    ce[k] = src_ev[k]
                    dirty = True
        if dirty:
            updates[cp] = card
    return updates


def backfill_lifecycle(root: Path, annotate: dict[str, dict[str, Any]] | None=None, dry_run: bool=False, only_chapters: list[int] | None=None) -> list[str]:
    """Write explicit lifecycle fields for old events without touching fact/status/source.

    annotate: {"EV-000012-01": {"durability": "episodic"} | {"currency": "closed"} | {...}}
    Unannotated events get the normative defaults: durability=persistent, currency=current, supersedes=[].
    """
    root = Path(root)
    events_path = root / 'memory' / 'events.jsonl'
    if not events_path.is_file():
        return ['memory/events.jsonl 不存在，未执行生命周期回填。']
    config = load_config(root)
    digits = int(config.get('chapter_digits', 6))
    annotate = {str(k).strip(): v for k, v in (annotate or {}).items() if isinstance(v, dict)}
    wanted_ch = {int(c) for c in (only_chapters or [])}
    rows: list[dict[str, Any]] = []
    for _, ev in iter_jsonl(events_path):
        if isinstance(ev, dict):
            rows.append(ev)
    if wanted_ch:
        subset = [ev for ev in rows if event_chapter(ev) in wanted_ch]
        scoped_ids = {str(ev.get('id')) for ev in subset if ev.get('id')}
        annotate = {k: v for k, v in annotate.items() if k in scoped_ids}
        changed, episodic, closed = _apply_annotations(subset, annotate)
        rows = [ev for ev in rows if event_chapter(ev) not in wanted_ch] + subset
        rows.sort(key=lambda e: (event_chapter(e), str(e.get('id'))))
    else:
        changed, episodic, closed = _apply_annotations(rows, annotate)
    tag = '【dry-run 预演，未写盘】' if dry_run else ''
    msgs = [f'{tag}生命周期回填：扫描 {len(rows)} 条事件，{len(changed)} 条补写/更新 durability/currency/supersedes（其中 episodic {len(episodic)} 条、closed/superseded {len(closed)} 条）；fact/status/source 未改动。']
    cards_dir = root / 'memory' / 'chapter_cards'
    card_updates = _sync_cards(cards_dir, digits, rows) if cards_dir.is_dir() else {}
    if not dry_run and changed:
        events_path.write_text(''.join((json.dumps(r, ensure_ascii=False) + '\n' for r in rows)), encoding='utf-8')
        for cp, card in card_updates.items():
            cp.write_text(json.dumps(card, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return msgs
