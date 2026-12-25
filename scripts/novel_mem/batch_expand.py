from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .io import (
    chapter_path, iter_jsonl, load_json, normalize_space,
    parse_draft_chapters, quote_in_paragraphs, read_non_empty_lines,
)

_CHAR_DEFAULTS = {
    'aliases': [], 'status': 'canon_text', 'profile': {}, 'speech_style': '', 'speech_example': '',
    'first_appearance': None, 'last_appearance': None, 'current_state': {}, 'state_history': [],
    'relationships': [], 'knowledge': [], 'unresolved_ties': [], 'source_refs': [],
}
_CHAR_RESERVED = {
    'current_state', 'state', 'ties', 'unresolved_ties', 'relationships', 'profile', 'aliases',
    'speech_style', 'speech_example', 'name', 'state_history', 'knowledge', 'source_event_ids',
    'history_note', 'last_appearance', 'first_appearance', 'id',
}
_EVENT_PASS_SKIP = {'fact', 'quote', 'paragraphs', 'source'}


def normalize_space_list(value: Any) -> list[str]:
    return [str(x).strip() for x in value or [] if str(x).strip()]


def locate_quote_range(lines: list[str], quote: str, label: str) -> list[int]:
    """Locate exact non-empty paragraph range [p1, p2] (1-based, heading counts as 1)."""
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError(f'{label}：缺少非空 quote 原文引文')
    nq = normalize_space(quote)
    if '…' in quote or '...' in quote:
        raise ValueError(f'{label}：quote 不得用省略号拼接两处原文：{quote[:40]}')
    norm_lines = [normalize_space(line) for line in lines]
    for idx, nl in enumerate(norm_lines, start=1):
        if nq in nl:
            return [idx, idx]
    n = len(lines)
    for span in range(2, min(n, 20) + 1):
        for start in range(1, n - span + 2):
            if nq in ''.join(norm_lines[start - 1:start - 1 + span]):
                return [start, start + span - 1]
    raise ValueError(f'{label}：引文未在定稿正文中连续找到（禁止凭记忆改写或拼接引文）：{quote[:60]}')


def extract_title(raw_title: str, ch: int) -> str:
    s = str(raw_title or '').lstrip('#').strip()
    m = re.match(r'^第\s*[0-9一二三四五六七八九十百千零两]+\s*章\s*[　\-—–:：·\s]*\s*(.*)$', s)
    if m and m.group(1).strip():
        return m.group(1).strip()
    return s or f'第{ch}章'


def resolve_ev_refs(refs: Any, ch: int, n_events: int, default: list[str]) -> list[str]:
    """Accept local 1-based event ordinals (int or digit str) or full EV-... IDs."""
    if refs is None:
        return list(default)
    if isinstance(refs, (int, str)):
        refs = [refs]
    out: list[str] = []
    for r in refs:
        if isinstance(r, int) or (isinstance(r, str) and r.strip().isdigit()):
            num = int(r)
            if num < 1 or num > n_events:
                raise ValueError(f'第{ch}章事件序号越界：{r}（本章共 {n_events} 条事件，合法序号 1—{n_events}）')
            eid = f'EV-{ch:06d}-{num:02d}'
        else:
            eid = str(r).strip()
        if eid and eid not in out:
            out.append(eid)
    return out


class CharLedger:
    """In-memory character ledger plus name/alias resolution."""

    def __init__(self, root: Path, config: dict[str, Any]) -> None:
        self.root = root
        self.config = config
        self.chars: dict[str, dict[str, Any]] = {}
        self.by_name: dict[str, str] = {}
        self.new_ids: set[str] = set()
        for p in sorted((root / 'memory' / 'characters').glob('*.json')):
            obj = load_json(p)
            if isinstance(obj, dict) and obj.get('id'):
                cid = str(obj['id'])
                merged = {**_CHAR_DEFAULTS, **obj}
                self.chars[cid] = json.loads(json.dumps(merged, ensure_ascii=False))
        for cid, obj in self.chars.items():
            if obj.get('name'):
                self.by_name[str(obj['name']).strip()] = cid
        for cid, obj in self.chars.items():
            for al in obj.get('aliases') or []:
                if isinstance(al, str) and al.strip():
                    self.by_name.setdefault(al.strip(), cid)
        self.max_ties = int(config.get('max_character_ties_warn', 8))

    def allocate_id(self) -> str:
        nums = [int(cid[3:]) for cid in self.chars if re.fullmatch(r'CH-\d+', cid)]
        seq = max(nums, default=0) + 1
        while f'CH-{seq:04d}' in self.chars:
            seq += 1
        return f'CH-{seq:04d}'

    def resolve(self, ref: Any) -> str:
        if isinstance(ref, str):
            key = ref.strip()
            if key in self.chars:
                return key
            if key in self.by_name:
                return self.by_name[key]
        raise ValueError(f'未识别人物「{ref}」：姓名/别名/CH-ID 不在人物账本；新角色请先在 character_profiles 声明，路人或群体请写进 summary 而非 participants')

    def maybe_resolve(self, ref: Any) -> Any:
        if isinstance(ref, str) and (ref.strip() in self.by_name or ref.strip() in self.chars):
            return self.resolve(ref)
        return ref

    def upsert_profile(self, key: str, spec: dict[str, Any]) -> tuple[str, bool]:
        """Create or merge a top-level character_profiles entry. Returns (cid, created)."""
        key = str(key).strip()
        created = False
        if key in self.chars:
            cid = key
        elif key in self.by_name:
            cid = self.by_name[key]
        elif key.startswith('CH-'):
            if not re.fullmatch(r'CH-\d+', key):
                raise ValueError(f'非法人物ID：{key}（格式应如 CH-0018）')
            cid = key
        else:
            cid = self.allocate_id()
        if cid not in self.chars:
            name = str(spec.get('name') or (key if not key.startswith('CH-') else '')).strip()
            if not name:
                raise ValueError(f'新建人物 {cid} 缺少 name（姓名）')
            self.chars[cid] = json.loads(json.dumps({**_CHAR_DEFAULTS, 'id': cid, 'name': name}, ensure_ascii=False))
            self.new_ids.add(cid)
            created = True
        obj = self.chars[cid]
        if isinstance(spec.get('name'), str) and spec['name'].strip():
            obj['name'] = spec['name'].strip()
        for k in ('speech_style', 'speech_example'):
            if k in spec:
                obj[k] = spec[k]
        if isinstance(spec.get('aliases'), list):
            merged_al = list(obj.get('aliases') or [])
            for a in spec['aliases']:
                if isinstance(a, str) and a.strip() and a.strip() not in merged_al and a.strip() != obj['name']:
                    merged_al.append(a.strip())
            obj['aliases'] = merged_al
        for dk in ('profile', 'current_state'):
            if isinstance(spec.get(dk), dict):
                obj[dk] = {**(obj.get(dk) or {}), **spec[dk]}
        if isinstance(spec.get('relationships'), list):
            self._merge_relationships(obj, spec['relationships'])
        ties = spec.get('ties', spec.get('unresolved_ties'))
        if ties is not None:
            obj['unresolved_ties'] = normalize_space_list(ties)
            self._check_ties(obj)
        if spec.get('first_appearance') is not None:
            obj['first_appearance'] = spec['first_appearance']
        self.by_name[str(obj['name']).strip()] = cid
        for al in obj.get('aliases') or []:
            self.by_name.setdefault(str(al).strip(), cid)
        return cid, created

    def _check_ties(self, obj: dict[str, Any]) -> None:
        ties = obj.get('unresolved_ties') or []
        if self.max_ties > 0 and len(ties) > self.max_ties:
            raise ValueError(f"人物 {obj['id']} unresolved_ties 共 {len(ties)} 条（超过 {self.max_ties} 条警告阈值）；请用 ties 键合并精简到 {self.max_ties} 条以内")

    def _merge_relationships(self, obj: dict[str, Any], rels: list[Any]) -> None:
        cur = list(obj.get('relationships') or [])
        for r in rels:
            if not isinstance(r, dict):
                continue
            item = dict(r)
            tgt = item.get('target')
            if isinstance(tgt, str) and (tgt.strip() in self.by_name or tgt.strip() in self.chars):
                item['target'] = self.resolve(tgt)
            key = (item.get('target'), item.get('type') or item.get('relation'))
            replaced = False
            for i, old in enumerate(cur):
                if (old.get('target'), old.get('type') or old.get('relation')) == key:
                    merged = {**old, **item}
                    cur[i] = merged
                    replaced = True
                    break
            if not replaced:
                cur.append(item)
        obj['relationships'] = cur

    def apply_chapter_characters(self, ch: int, upd_map: dict[str, Any], events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], set[str]]:
        """Apply chapter character patches in memory; return synthesized state_changes and touched cids."""
        syn: list[dict[str, Any]] = []
        touched: set[str] = set()
        n_ev = len(events)
        last_eid = events[-1]['id']
        for ckey, raw_upd in (upd_map or {}).items():
            upd = raw_upd if isinstance(raw_upd, dict) else {'history_note': str(raw_upd)}
            try:
                cid = self.resolve(ckey)
            except ValueError:
                if any(k in upd for k in ('profile', 'aliases', 'name')):
                    cid, _ = self.upsert_profile(str(ckey), upd)
                else:
                    raise
            char = self.chars[cid]
            touched.add(cid)
            ev_related = [e['id'] for e in events if cid in (e.get('participants') or [])]
            default_evs = ev_related or [last_eid]
            src_evs = resolve_ev_refs(upd.get('source_event_ids'), ch, n_ev, default_evs)
            cs_patch: dict[str, Any] = {}
            for sk in ('current_state', 'state'):
                if isinstance(upd.get(sk), dict):
                    cs_patch.update(upd[sk])
            for k, v in upd.items():
                if k not in _CHAR_RESERVED:
                    cs_patch[k] = v
            old_cs = dict(char.get('current_state') or {})
            if cs_patch:
                char['current_state'] = {**old_cs, **cs_patch}
                for field, val in cs_patch.items():
                    syn.append({'entity_id': cid, 'field': field, 'before': old_cs.get(field), 'after': val, 'source_event_ids': list(src_evs)})
                    char['state_history'].append({'chapter': ch, 'field': field, 'value': val, 'source_event_ids': list(src_evs)})
            if upd.get('history_note'):
                char['state_history'].append({'chapter': ch, 'field': 'summary', 'value': str(upd['history_note']), 'source_event_ids': list(src_evs)})
            for h in upd.get('state_history') or []:
                if isinstance(h, dict):
                    hh = dict(h)
                    hh['chapter'] = ch
                    hh['source_event_ids'] = resolve_ev_refs(h.get('source_event_ids'), ch, n_ev, src_evs)
                    char['state_history'].append(hh)
            ties = upd.get('ties', upd.get('unresolved_ties'))
            if ties is not None:
                char['unresolved_ties'] = normalize_space_list(ties)
                self._check_ties(char)
            if isinstance(upd.get('relationships'), list):
                self._merge_relationships(char, upd['relationships'])
            if isinstance(upd.get('profile'), dict):
                char['profile'] = {**(char.get('profile') or {}), **upd['profile']}
            if isinstance(upd.get('aliases'), list):
                als = list(char.get('aliases') or [])
                for a in upd['aliases']:
                    if isinstance(a, str) and a.strip() and a.strip() not in als:
                        als.append(a.strip())
                        self.by_name.setdefault(a.strip(), cid)
                char['aliases'] = als
            for k in ('speech_style', 'speech_example'):
                if k in upd:
                    char[k] = upd[k]
        return syn, touched

    def touch_appearance(self, ch: int, cids: list[str], rel_ms: str) -> None:
        for cid in dict.fromkeys(cids):
            char = self.chars[cid]
            la = char.get('last_appearance')
            la_int = int(la) if isinstance(la, str) and la.isdigit() else la
            char['last_appearance'] = max(la_int or 0, ch)
            if cid in self.new_ids and not isinstance(char.get('first_appearance'), int):
                prev = char.get('first_appearance')
                char['first_appearance'] = ch if prev is None else min(int(prev), ch) if str(prev).isdigit() else ch
            refs = [r for r in (char.get('source_refs') or []) if not (isinstance(r, dict) and r.get('chapter') == ch)]
            refs.append({'type': 'canon_text', 'chapter': ch, 'path': rel_ms})
            refs.sort(key=lambda r: r.get('chapter', 0) if isinstance(r, dict) and isinstance(r.get('chapter'), int) else 0)
            char['source_refs'] = refs

    def apply_knowledge(self, ch: int, items: list[dict[str, Any]], n_ev: int) -> tuple[list[dict[str, Any]], set[str]]:
        card_kc: list[dict[str, Any]] = []
        touched: set[str] = set()
        for item in items or []:
            if not isinstance(item, dict):
                continue
            cid = self.resolve(item.get('character_id') or item.get('character'))
            touched.add(cid)
            about_raw = item.get('about_event_id')
            about_id = resolve_ev_refs([about_raw], ch, n_ev, [])[0] if about_raw is not None else None
            src_evs = resolve_ev_refs(item.get('source_event_ids'), ch, n_ev, [about_id] if about_id else [])
            note = item.get('note') or item.get('fact')
            belief = item.get('belief') or 'knows'
            kc_entry: dict[str, Any] = {'character_id': cid, 'belief': belief}
            if about_id:
                kc_entry['about_event_id'] = about_id
            if note:
                kc_entry['note'] = str(note)
            kc_entry['source_event_ids'] = src_evs
            card_kc.append(kc_entry)
            know_list = list(self.chars[cid].get('knowledge') or [])
            knew = {'about_event_id': about_id, 'belief': belief}
            if note:
                knew['note'] = str(note)
            replaced = False
            if about_id:
                for i, old in enumerate(know_list):
                    if isinstance(old, dict) and old.get('about_event_id') == about_id and old.get('belief', 'knows') == belief:
                        know_list[i] = {**old, **knew}
                        replaced = True
                        break
            if not replaced:
                know_list.append(knew)
            self.chars[cid]['knowledge'] = know_list
        return card_kc, touched

    def cleanup_resolved_ties(self, resolved_fids: set[str], dirty_cids: set[str]) -> None:
        if not resolved_fids:
            return
        for cid, char in self.chars.items():
            ties = char.get('unresolved_ties') or []
            new_ties = []
            changed = False
            for t in ties:
                fids = re.findall(r'FS-\d+', str(t)) if isinstance(t, str) else []
                if fids and any(f in resolved_fids for f in fids) and not any(w in str(t) for w in ('闭合', '已结', '已解', 'resolved')):
                    changed = True
                    continue
                new_ties.append(t)
            if changed:
                char['unresolved_ties'] = new_ties
                dirty_cids.add(cid)


def normalize_state_changes(spec_list: Any, syn_list: list[dict[str, Any]], ch: int, n_ev: int, char_ledger: CharLedger, default_eid: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in spec_list or []:
        if not isinstance(item, dict) or not item.get('field'):
            raise ValueError(f'第{ch}章 state_changes 每项须为含 field 的对象')
        cid = char_ledger.resolve(item.get('entity_id') or item.get('character'))
        sc = {k: v for k, v in item.items() if k not in ('character', 'entity_id', 'field', 'source_event_ids', 'before', 'after')}
        sc.update({
            'entity_id': cid, 'field': item['field'],
            'before': item.get('before'),
            'after': item.get('after'),
            'source_event_ids': resolve_ev_refs(item.get('source_event_ids'), ch, n_ev, [default_eid]),
        })
        out.append(sc)
        seen.add((cid, str(item['field'])))
    for sc in syn_list:
        if (sc['entity_id'], str(sc['field'])) not in seen:
            out.append(sc)
            seen.add((sc['entity_id'], str(sc['field'])))
    return out


def apply_foreshadowing_delta(loops_list: list[dict[str, Any]], loops_map: dict[str, dict[str, Any]], ch: int, spec: dict[str, Any], events: list[dict[str, Any]], max_notes: int) -> tuple[list[dict[str, Any]], set[str]]:
    raw_items: list[dict[str, Any]] = []
    for fc in spec.get('foreshadowing_changes') or []:
        if isinstance(fc, dict):
            raw_items.append(fc)
    fs_map = spec.get('foreshadowing') or {}
    if not isinstance(fs_map, dict):
        raise ValueError('foreshadowing 须为对象，形如 {"FS-0006": "推进结论"} 或 {"FS-0006": {"note": "...", "events": [3]}}')
    for fid, val in fs_map.items():
        if isinstance(val, dict):
            item = dict(val)
            item['id'] = str(fid)
        else:
            item = {'id': str(fid), 'note': str(val)}
        raw_items.append(item)
    card_fc: list[dict[str, Any]] = []
    resolved_now: set[str] = set()
    n_ev = len(events)
    default_ev = next((e['id'] for e in reversed(events) if e.get('durability') != 'episodic'), events[-1]['id'])
    for fc in raw_items:
        fid = str(fc.get('id') or '').strip()
        if fid not in loops_map:
            raise ValueError(f'第{ch}章 foreshadowing 引用不存在的伏笔ID：{fid}')
        loop = loops_map[fid]
        note = fc.get('note', fc.get('notes'))
        if note is not None:
            note = str(note).strip()
            if max_notes > 0 and len(note) > max_notes:
                raise ValueError(f'伏笔 {fid} 的 note 长达 {len(note)} 字（超过 {max_notes} 字警告阈值）；请只写最新有效结论（≤{max_notes}字），历史由 development_event_ids 追溯')
            loop['notes'] = note
        dev_ids = list(loop.get('development_event_ids') or [])
        refs = fc.get('events', fc.get('event_ids'))
        for eid in resolve_ev_refs(refs, ch, n_ev, [default_ev]):
            if eid not in dev_ids:
                dev_ids.append(eid)
        loop['development_event_ids'] = dev_ids
        prev_status = loop.get('status')
        if 'payoff_event_id' in fc and fc['payoff_event_id'] is not None:
            loop['payoff_event_id'] = resolve_ev_refs([fc['payoff_event_id']], ch, n_ev, [])[0]
        new_status = fc.get('status')
        if new_status is not None and new_status not in {'open', 'advanced', 'resolved', 'abandoned'}:
            raise ValueError(f'伏笔 {fid} 无效 status：{new_status}')
        if new_status:
            loop['status'] = new_status
        elif loop.get('payoff_event_id') and prev_status not in {'resolved', 'abandoned'}:
            loop['status'] = 'resolved'
        elif prev_status == 'open':
            loop['status'] = 'advanced'
        if loop['status'] in {'open', 'advanced'} and loop.get('payoff_event_id'):
            raise ValueError(f'伏笔 {fid} 状态为 {loop["status"]} 但已填 payoff_event_id；若已回收请将 status 设为 resolved')
        if loop['status'] == 'resolved':
            if not loop.get('payoff_event_id'):
                raise ValueError(f'伏笔 {fid} 标为 resolved 但未提供 payoff_event_id（可用本章事件序号整数，如 "payoff_event_id": 4）')
            if prev_status != 'resolved':
                resolved_now.add(fid)
        for k in ('truth_status', 'due_start', 'due_end', 'surface_meaning', 'true_meaning', 'type', 'related_entities'):
            if k in fc:
                loop[k] = fc[k]
        entry: dict[str, Any] = {'id': fid, 'status': loop['status']}
        if note:
            entry['note'] = note
        card_fc.append(entry)
    return card_fc, resolved_now


def normalize_new_terms(spec_terms: Any, ch: int, lines_resolver: Any) -> list[Any]:
    """Build new_terms entries with verified explanation paragraphs via lines_resolver(ch) -> (lines, rel_ms)."""
    out: list[Any] = []
    for item in spec_terms or []:
        if isinstance(item, str):
            if item.strip():
                out.append(item.strip())
            continue
        if not isinstance(item, dict) or not str(item.get('term') or '').strip():
            raise ValueError(f'第{ch}章 new_terms 元素须为术语名字符串或含 term 的对象')
        entry = {k: v for k, v in item.items() if k not in ('quote', 'explanation_mode', 'paragraphs', 'explanation', 'author_approved', 'explain_by_chapter')}
        term = str(item['term']).strip()
        entry['term'] = term
        exp_in = item.get('explanation')
        exp_quote = item.get('quote')
        mode = item.get('explanation_mode') or 'same_scene'
        exp_paras = item.get('paragraphs')
        exp_ch = ch
        extra_exp: dict[str, Any] = {k: item[k] for k in ('author_approved', 'explain_by_chapter') if k in item}
        if isinstance(exp_in, str):
            exp_quote = exp_in
        elif isinstance(exp_in, dict):
            exp_quote = exp_in.get('quote') or exp_quote
            mode = exp_in.get('mode') or mode
            exp_paras = exp_in.get('paragraphs') or exp_paras
            exp_ch = int(exp_in.get('chapter') or ch)
            extra_exp = {k: v for k, v in exp_in.items() if k not in ('quote', 'mode', 'paragraphs', 'chapter', 'path')}
        if entry.get('explain_required', True) is not False and mode != 'deferred':
            if not str(entry.get('reader_definition') or '').strip():
                raise ValueError(f'新术语「{term}」缺少 reader_definition（写给读者的一句话通俗定义）')
            if exp_ch != ch and mode in {'same_scene', 'inline', 'contextual'}:
                exp_ch = ch  # same-scene explanation must stay in first-appearance chapter
            lines_t, rel_t = lines_resolver(exp_ch)
            if not exp_quote or len(normalize_space(str(exp_quote))) < 8:
                raise ValueError(f'新术语「{term}」的 explanation quote 须为正文连续原文且至少 8 字（不能只写术语名）')
            if exp_paras is not None:
                full_text = '\n'.join(lines_t) + '\n'
                if not quote_in_paragraphs(full_text, exp_paras, exp_quote):
                    raise ValueError(f'新术语「{term}」explanation 引文不在给定 paragraphs {exp_paras} 内')
                paras = list(exp_paras) if len(exp_paras) == 2 else [exp_paras[0], exp_paras[0]]
            else:
                paras = locate_quote_range(lines_t, exp_quote, f'新术语「{term}」explanation')
            exp_obj: dict[str, Any] = {'mode': mode, 'chapter': exp_ch, 'path': rel_t, 'paragraphs': paras, 'quote': exp_quote}
            exp_obj.update(extra_exp)
            entry['explanation'] = exp_obj
        elif mode == 'deferred':
            exp_obj = {'mode': 'deferred'}
            exp_obj.update(extra_exp)
            entry['explanation'] = exp_obj
        elif isinstance(exp_in, dict):
            entry['explanation'] = exp_in
        out.append(entry)
    return out
