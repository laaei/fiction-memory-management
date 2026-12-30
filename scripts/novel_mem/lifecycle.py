from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .constants import EVENT_CURRENCY_VALUES, EVENT_DURABILITY_VALUES
from .io import load_config, load_json, write_json

HISTORY_KEYS = ('state_history', 'knowledge', 'source_refs')
EVENT_LIFECYCLE_NOTE = '> 默认仅检索当前有效（current）且跨章持久（persistent）事件；被覆盖/闭合（superseded/closed）或单章过程（episodic）事件仅在细纲/关键词明确回指第N章或 EV-ID 时召回。'

def event_currency(event: dict[str, Any]) -> str:
    val = event.get('currency')
    return str(val) if val else 'current'

def event_durability(event: dict[str, Any]) -> str:
    val = event.get('durability')
    return str(val) if val else 'persistent'

def event_active_default(event: dict[str, Any]) -> bool:
    return event_currency(event) == 'current' and event_durability(event) != 'episodic'

def validate_event_lifecycle(event: dict[str, Any], label: str, errors: list[str]) -> None:
    dur = event.get('durability')
    if dur is not None and dur not in EVENT_DURABILITY_VALUES:
        errors.append(f'{label}：无效 durability：{dur}（须为 persistent 或 episodic）')
    cur = event.get('currency')
    if cur is not None and cur not in EVENT_CURRENCY_VALUES:
        errors.append(f'{label}：无效 currency：{cur}（须为 current、superseded 或 closed）')
    sup = event.get('supersedes')
    if sup is not None and (not isinstance(sup, list) or not all((isinstance(x, str) and x.strip() for x in sup))):
        errors.append(f'{label}：supersedes 必须是非空事件ID字符串数组')

def cold_history_path(root: Path, character_id: str) -> Path:
    return Path(root) / 'memory' / 'character_history' / f'{character_id}.json'

def _item_key(item: Any) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True)

def _dedup_items(items: list[Any]) -> list[Any]:
    seen: set[str] = set()
    out: list[Any] = []
    for it in items:
        k = _item_key(it)
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out

def _sort_by_chapter(items: list[Any]) -> list[Any]:
    def ch_of(it: Any) -> int:
        if isinstance(it, dict) and isinstance(it.get('chapter'), int):
            return int(it['chapter'])
        return 0
    return sorted(items, key=ch_of)

def _empty_cold(cid: str) -> dict[str, Any]:
    return {'character_id': cid, 'state_history': [], 'knowledge': [], 'source_refs': []}

def merge_character_with_cold(root: Path, character: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(character, dict) or not character.get('id'):
        return character
    cp = cold_history_path(root, str(character['id']))
    if not cp.is_file():
        return character
    try:
        cold = load_json(cp)
    except (OSError, ValueError):
        return character
    if not isinstance(cold, dict):
        return character
    out = dict(character)
    for k in HISTORY_KEYS:
        main_l = character.get(k) if isinstance(character.get(k), list) else []
        cold_l = cold.get(k) if isinstance(cold.get(k), list) else []
        out[k] = _dedup_items(cold_l + main_l) if cold_l else list(main_l)
    return out

def maintain_character(root: Path, char_path: Path, keep_hist: int, keep_know: int, keep_refs: int, dry_run: bool=False) -> dict[str, Any] | None:
    main = load_json(char_path)
    if not isinstance(main, dict) or not main.get('id'):
        return None
    cid = str(main['id'])
    cp = cold_history_path(root, cid)
    cold_existed = cp.is_file()
    cold: dict[str, Any] = _empty_cold(cid)
    if cold_existed:
        loaded = load_json(cp)
        if not isinstance(loaded, dict):
            raise ValueError(f'人物冷库文件不是JSON对象：{cp}')
        for k in HISTORY_KEYS:
            if isinstance(loaded.get(k), list):
                cold[k] = list(loaded[k])
    keeps = {'state_history': keep_hist, 'knowledge': keep_know, 'source_refs': keep_refs}
    new_cold = _empty_cold(cid)
    moved = {'state_history': 0, 'knowledge': 0, 'source_refs': 0}
    dirty_main = False
    dirty_cold = False
    for k, keep in keeps.items():
        main_l = list(main.get(k) or []) if isinstance(main.get(k), list) else []
        combined = _sort_by_chapter(_dedup_items(cold[k] + main_l))
        cut = max(0, len(combined) - keep)
        overflow, kept = combined[:cut], combined[cut:]
        new_cold[k] = overflow
        ov_keys = {_item_key(x) for x in overflow}
        moved[k] = sum((1 for x in main_l if _item_key(x) in ov_keys))
        if main.get(k) != kept:
            main[k] = kept
            dirty_main = True
        if cold[k] != overflow or (not cold_existed and overflow):
            dirty_cold = True
    if not dry_run:
        if dirty_cold and (any(new_cold[k] for k in HISTORY_KEYS) or cold_existed):
            cp.parent.mkdir(parents=True, exist_ok=True)
            write_json(cp, new_cold)
        if dirty_main:
            write_json(char_path, main)
    touched = any(moved[k] for k in HISTORY_KEYS) or (dirty_cold and not cold_existed)
    if not touched and not dirty_main and not dirty_cold:
        return None
    return {'character_id': cid, 'moved': moved, 'dirty_main': dirty_main}

def apply_supersedes(retained: list[dict[str, Any]], full_events: list[dict[str, Any]], card_supersedes: Any=None) -> None:
    for obj in retained + full_events:
        if isinstance(obj, dict):
            obj.setdefault('durability', 'persistent')
            obj.setdefault('currency', 'current')
            obj.setdefault('supersedes', [])
    by_id: dict[str, dict[str, Any]] = {}
    for obj in retained + full_events:
        if isinstance(obj.get('id'), str) and obj['id']:
            by_id[obj['id']] = obj
    new_ids = {str(e['id']) for e in full_events if e.get('id')}

    def mark(tid: str, origin_eid: str | None) -> None:
        if origin_eid is not None and tid == origin_eid:
            raise ValueError(f'事件 {origin_eid} 的 supersedes 不能指向自身')
        if origin_eid is None and tid in new_ids:
            raise ValueError(f'章节卡顶层 supersedes 用于退役旧事件，不能指向本章新事件：{tid}；同章内替代请写在对应事件的 supersedes 字段')
        target = by_id.get(tid)
        if target is None:
            raise ValueError(f'supersedes 引用了不存在的事件ID：{tid}（由 {origin_eid or '章节卡'} 提出）；事务未写入，请核对ID')
        target['currency'] = 'superseded'
        if origin_eid:
            sby = list(target.get('superseded_by') or [])
            if origin_eid not in sby:
                sby.append(origin_eid)
            target['superseded_by'] = sby

    for ev in full_events:
        sup = ev.get('supersedes')
        if sup is None:
            continue
        if not isinstance(sup, list) or not all((isinstance(x, str) and x.strip() for x in sup)):
            raise ValueError(f'事件 {ev.get('id')} 的 supersedes 必须是非空事件ID字符串数组')
        for tid in sup:
            mark(tid.strip(), str(ev.get('id')))
    if card_supersedes is not None:
        if not isinstance(card_supersedes, list) or not all((isinstance(x, str) and x.strip() for x in card_supersedes)):
            raise ValueError('章节卡顶层 supersedes 必须是事件ID字符串数组')
        for tid in card_supersedes:
            mark(tid.strip(), None)

def parse_event_recalls(outline_text: str, keywords: list[str]) -> tuple[set[str], set[int]]:
    hay = (outline_text or '') + '\n' + ' '.join((str(k) for k in keywords or [] if k))
    ref_ids = set(re.findall('EV-\\d+(?:-\\d+)?', hay))
    ref_chs: set[int] = set()
    for m in re.finditer('第\\s*(\\d{1,4})(?:\\s*[—\\-~至]\\s*(\\d{1,4}))?\\s*章', hay):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if b < a:
            a, b = b, a
        if b - a <= 40:
            ref_chs.update(range(a, b + 1))
    return (ref_ids, ref_chs)

def summary_nav_line(root: Path, main_path: Path | None=None, max_items: int=60) -> str | None:
    sdir = Path(root) / 'memory' / 'summaries'
    found: dict[tuple[int, int], str] = {}
    if sdir.is_dir():
        for p in sdir.glob('*.md'):
            m = re.fullmatch('(\\d+)-(\\d+)', p.stem)
            if m:
                found.setdefault((int(m.group(1)), int(m.group(2))), p.stem)
    if not found:
        return None
    keys = sorted(found.keys(), reverse=True)[:max_items]
    keys.sort()
    tags = [found[k] + ('*' if main_path and found[k] == main_path.stem else '') for k in keys]
    prefix = f'> 全书区间摘要索引（文件均为 memory/summaries/<区间>.md；* 为本包已展开区间，其余按需定点 Read 单个文件，共 {len(found)} 个区间'
    suffix = f'，仅列最近 {max_items} 个' if len(found) > max_items else ''
    return prefix + suffix + '）：' + '、'.join(tags)

def validate_lifecycle_extras(root: Path, character_ids: set[str], characters: dict[str, dict[str, Any]], loops: dict[str, dict[str, Any]], global_ids: set[str], global_events: dict[str, dict[str, Any]], cards_by_chapter: dict[int, dict[str, Any]], config: dict[str, Any], errors: list[str], warnings: list[str]) -> None:
    cold_dir = Path(root) / 'memory' / 'character_history'
    if cold_dir.is_dir():
        for cf in sorted(cold_dir.glob('*.json')):
            label = f'character_history/{cf.name}'
            try:
                obj = load_json(cf)
            except (OSError, ValueError) as exc:
                errors.append(f'{label}：JSON错误：{exc}')
                continue
            if not isinstance(obj, dict) or any((k in obj and not isinstance(obj.get(k), list) for k in HISTORY_KEYS)):
                errors.append(f'{label}：人物冷库必须是含数组型 state_history/knowledge/source_refs 的对象')
                continue
            if cf.stem not in character_ids:
                errors.append(f'{label}：冷库文件没有对应的主人物档案 memory/characters/{cf.stem}.json')
            cid_in = obj.get('character_id')
            if cid_in is not None and str(cid_in) != cf.stem:
                warnings.append(f'{label}：character_id={cid_in} 与文件名 {cf.stem} 不一致（按文件名 {cf.stem} 归并校验）')
    for eid, ev in global_events.items():
        for tid in ev.get('supersedes') or []:
            if isinstance(tid, str) and tid not in global_ids:
                errors.append(f'事件 {eid} 的 supersedes 引用了不存在的事件ID：{tid}')
            elif isinstance(tid, str) and tid == eid:
                errors.append(f'事件 {eid} 的 supersedes 不能指向自身')
    for ch, card in sorted(cards_by_chapter.items()):
        card_ids = {str(e.get('id')) for e in card.get('events') or [] if isinstance(e, dict) and e.get('id')}
        for tid in card.get('supersedes') or []:
            if isinstance(tid, str) and (tid not in global_ids or tid in card_ids):
                errors.append(f'第{ch}章卡片顶层 supersedes 指向无效或本章内事件ID：{tid}')
    max_ties = int(config.get('max_character_ties_warn', 8))
    if max_ties > 0:
        for cid, ch_obj in characters.items():
            ties = ch_obj.get('unresolved_ties') or []
            if isinstance(ties, list) and len(ties) > max_ties:
                warnings.append(f'人物 {cid} unresolved_ties 共 {len(ties)} 条（超过 {max_ties} 条阈值），会挤掉 compact 视图尾部最新牵挂；请合并或移除已失效项')
    max_notes = int(config.get('max_loop_notes_chars_warn', 300))
    if max_notes > 0:
        for fid, loop in loops.items():
            notes = loop.get('notes')
            if isinstance(notes, str) and len(notes) > max_notes:
                warnings.append(f'伏笔 {fid} notes 长达 {len(notes)} 字（超过 {max_notes} 字阈值），建议只留最新有效结论，历史推进过程由 development_event_ids 追溯')

def maintain_project(root: Path, keep: int | None=None, keep_refs: int | None=None, dry_run: bool=False, character_ids: list[str] | None=None) -> list[str]:
    root = Path(root).resolve()
    config = load_config(root)
    keep_hist = int(keep) if keep is not None else int(config.get('character_history_keep', 20))
    keep_kn = keep_hist
    keep_rf = int(keep_refs) if keep_refs is not None else int(config.get('character_source_refs_keep', 30))
    if keep_hist < 1 or keep_rf < 1:
        raise ValueError('maintain 的 --keep 与 --keep-refs 必须 >= 1')
    wanted = {str(x) for x in character_ids or [] if x}
    results: list[dict[str, Any]] = []
    scanned = 0
    for char_path in sorted((root / 'memory' / 'characters').glob('*.json')):
        if wanted and char_path.stem not in wanted:
            continue
        scanned += 1
        r = maintain_character(root, char_path, keep_hist, keep_kn, keep_rf, dry_run=dry_run)
        if r is not None:
            results.append(r)
    tag = '【dry-run 预演，未写盘】' if dry_run else ''
    msgs = [f'{tag}maintain 扫描 {scanned} 个人物档案，{len(results)} 个发生超窗外置/归并；主档窗口 state_history/knowledge={keep_hist}、source_refs={keep_rf}，冷库位于 memory/character_history/。']
    for r in results:
        mv = r['moved']
        if any(mv.values()):
            msgs.append(f"- {r['character_id']}：外置超窗 state_history {mv['state_history']} 条、knowledge {mv['knowledge']} 条、source_refs {mv['source_refs']} 条。")
    for cid in sorted(wanted - {p.stem for p in (root / 'memory' / 'characters').glob('*.json')}):
        msgs.append(f'提示：指定人物 {cid} 没有档案文件，已跳过。')
    max_ties = int(config.get('max_character_ties_warn', 8))
    for ch_path in sorted((root / 'memory' / 'characters').glob('*.json')):
        cobj = load_json(ch_path)
        ties = cobj.get('unresolved_ties') if isinstance(cobj, dict) else []
        if max_ties > 0 and isinstance(ties, list) and len(ties) > max_ties:
            msgs.append(f'提示：人物 {ch_path.stem} unresolved_ties 有 {len(ties)} 条（>{max_ties}），maintain 不自动删字符串防误删，请人工合并/移除已闭合项。')
    max_notes = int(config.get('max_loop_notes_chars_warn', 300))
    from .io import iter_jsonl
    for _, loop in iter_jsonl(root / 'memory' / 'foreshadowing.jsonl'):
        if isinstance(loop, dict) and max_notes > 0 and isinstance(loop.get('notes'), str) and len(loop['notes']) > max_notes:
            msgs.append(f"提示：伏笔 {loop.get('id')} notes {len(loop['notes'])} 字（>{max_notes}），建议精简为最新有效结论。")
    return msgs
