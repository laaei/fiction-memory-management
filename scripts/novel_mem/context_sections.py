from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .io import load_json, read_text

def matching_event(event: dict[str, Any], characters: set[str], keywords: list[str]) -> bool:
    participants = set(event.get('participants') or [])
    if characters and participants.intersection(characters):
        return True
    haystack = json.dumps(event, ensure_ascii=False).casefold()
    return any((keyword.casefold() in haystack for keyword in keywords if keyword))

def resolve_characters(root: Path, requested_characters: list[str], previous_card: dict[str, Any] | None) -> tuple[set[str], list[dict[str, Any]]]:
    ids: set[str] = set()
    for item in requested_characters or []:
        if item:
            ids.add(str(item))
    if previous_card:
        for p in previous_card.get('participants') or []:
            ids.add(str(p))
        pov = previous_card.get('pov')
        if isinstance(pov, str):
            if pov:
                ids.add(pov)
        elif isinstance(pov, list):
            for p in pov:
                if p:
                    ids.add(str(p))
    records: list[dict[str, Any]] = []
    for path in sorted((root / 'memory' / 'characters').glob('*.json')):
        try:
            record = load_json(path)
        except json.JSONDecodeError:
            continue
        names = {str(record.get('id', '')), str(record.get('name', ''))}
        names.update((str(value) for value in record.get('aliases', [])))
        if ids.intersection(names):
            records.append(record)
    resolved = {str(record.get('id')) for record in records if record.get('id')}
    return (resolved, records)

def source_excerpts(root: Path, chapter: int, keywords: list[str], limit: int, pad: int=120) -> list[tuple[str, str, str]]:
    excerpts: list[tuple[str, str, str]] = []
    if not keywords or limit <= 0:
        return excerpts
    candidates: list[tuple[int, Path]] = []
    for path in (root / 'manuscript' / 'chapters').glob('*.md'):
        try:
            number = int(path.stem)
        except ValueError:
            continue
        if number < chapter:
            candidates.append((number, path))
    for number, path in sorted(candidates, key=lambda item: item[0], reverse=True):
        text = read_text(path)
        folded = text.casefold()
        for keyword in keywords:
            if not keyword:
                continue
            position = folded.find(keyword.casefold())
            if position < 0:
                continue
            start = max(0, position - pad)
            end = min(len(text), position + len(keyword) + pad)
            excerpt = text[start:end].strip().replace('\n', ' ')
            excerpts.append((str(path.relative_to(root)), keyword, excerpt))
            if len(excerpts) >= limit:
                return excerpts
    return excerpts
TOP_SECTION_RE = re.compile('(?m)^## (?:写作约束|角色对话风格|本批章节与后续细纲衔接|本章与后续细纲衔接|世界规则与写作约束|术语与名词首现解释|分层摘要|最近定稿正文|最近数章|最近世界状态快照|相关人物|相关事件|活跃伏笔|关键词原文定位|写作前待办)')

def _top_level_section_sizes(text: str) -> list[tuple[str, int]]:
    matches = list(TOP_SECTION_RE.finditer(text))
    out: list[tuple[str, int]] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        title = m.group(0).strip()
        out.append((title, end - m.start()))
    return out

def compact_character(record: dict[str, Any], keywords: list[str] | None=None) -> dict[str, Any]:
    """Compact context view: current_state intact, brief recent tails of history/relationships."""
    compact: dict[str, Any] = {}
    for key in ('id', 'name', 'status', 'last_appearance', 'current_state'):
        if key in record:
            compact[key] = record[key]
    if isinstance(record.get('speech_style'), str) and record['speech_style'].strip():
        compact['speech_style'] = _short_plain(record['speech_style'], 110)
    if isinstance(record.get('speech_example'), str) and record['speech_example'].strip():
        compact['speech_example'] = _short_plain(record['speech_example'], 60)
    rel = record.get('relationships')
    if isinstance(rel, list) and rel:
        kws = [k for k in keywords or [] if len(k) >= 2]
        if kws:
            rel = sorted(rel, key=lambda x: 0 if any((k in json.dumps(x, ensure_ascii=False) for k in kws)) else 1)
        compact['relationships'] = [_short_item(x, 65) for x in rel[:3]]
    ties = record.get('unresolved_ties')
    if isinstance(ties, list) and ties:
        compact['unresolved_ties'] = [_short_item(x, 75) for x in ties[-3:]]
    hist = record.get('state_history') or []
    know = record.get('knowledge') or []
    if isinstance(hist, list) and hist:
        compact['recent_state_history'] = [_short_item(x, 70) for x in hist[-4:]]
    if isinstance(know, list) and know:
        compact['recent_knowledge'] = [_short_item(x, 70) for x in know[-2:]]
    return compact

def speech_brief(record: dict[str, Any], style_n: int = 48, ex_n: int = 36) -> str:
    parts: list[str] = []
    style = record.get('speech_style')
    ex = record.get('speech_example')
    if isinstance(style, str) and style.strip():
        parts.append('口吻：' + _short_plain(style, style_n))
    if isinstance(ex, str) and ex.strip():
        parts.append('例句：' + _short_plain(ex, ex_n))
    return '；'.join(parts) + ('；' if parts else '')


def _short_item(item: Any, max_str: int=100) -> Any:
    if isinstance(item, dict):
        out = dict(item)
        for k, v in list(out.items()):
            if isinstance(v, str) and len(v) > max_str and (k not in ('id', 'status')):
                out[k] = _short_plain(v, max_str)
        return out
    if isinstance(item, str) and len(item) > max_str + 20:
        return _short_plain(item, max_str + 20)
    return item

def _split_md_sections(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in re.split('(?m)(?=^#{1,3}\\s)', text):
        part = part.strip()
        if not part:
            continue
        first = part.splitlines()[0].strip()
        heading = first if first.startswith('#') else '（引言/前言）'
        out.append((heading, part))
    return out

def _short_plain(value: Any, max_chars: int = 80) -> str:
    if isinstance(value, list):
        raw = '、'.join(str(x) for x in value if x not in (None, ''))
    elif isinstance(value, dict):
        raw = '、'.join(f'{k}:{_short_plain(v, 30)}' for k, v in list(value.items())[:4])
    else:
        raw = str(value or '')
    raw = raw.strip()
    if len(raw) <= max_chars:
        return raw
    cut = max(raw.rfind(p, 0, max_chars) for p in ('。', '；', '，', '、'))
    if cut < max_chars // 2:
        cut = max(raw.rfind(p, 0, max_chars) for p in ('。', '；', '，', '、', '：', '）', '”'))
    if cut < max_chars // 3:
        cut = max_chars
    return raw[:cut].rstrip('，、；： ') + '…'

def _summary_excerpt(value: Any, max_chars: int = 260) -> str:
    """Card summary excerpt that keeps complete opening sentences and the closing outcome/hook."""
    raw = str(value or '').strip()
    if len(raw) <= max_chars:
        return raw
    segs = [s for s in re.split('(?<=[。！？；])', raw) if s.strip()]
    if len(segs) >= 2:
        tail = segs[-1]
        clauses = [c for c in re.split('(?<=[，,])', raw) if c.strip()]
        if len(tail) > max_chars // 2:
            if len(clauses) >= 2 and len(clauses[-1]) <= max_chars // 2:
                tail = clauses[-1]
        close_pos, open_pos = tail.find('”'), tail.find('“')
        if close_pos != -1 and (open_pos == -1 or close_pos < open_pos):
            clean_tail = tail[close_pos + 1:].lstrip('，、；： ')
            if clean_tail:
                tail = clean_tail
        tail_start = raw.rfind(tail)
        head_budget = max_chars - len(tail) - 2
        if head_budget >= 30:
            head = ''
            head_segs = [s for s in re.split('(?<=[。！？；])', raw[:tail_start]) if s.strip()]
            for s in head_segs:
                if len(head) + len(s) > head_budget:
                    break
                head += s
            if head:
                return head.rstrip('；，、 ') + '……' + tail
    return _short_plain(raw, max_chars)

def compact_value_map(mapping: Any, per_value: int = 100, max_keys: int = 8) -> dict[str, str]:
    if not isinstance(mapping, dict):
        return {}
    out: dict[str, str] = {}
    for k in list(mapping.keys())[:max_keys]:
        v = mapping.get(k)
        if v in (None, '', [], {}):
            continue
        out[str(k)] = _short_plain(v, per_value)
    return out

def state_summary_line(state: Any, max_keys: int = 6, per_value: int = 42) -> str:
    if not isinstance(state, dict):
        return '状态详见档案'
    pref = ('location', 'injury', 'physical', 'match_status', 'star_gift_reserve', 'immediate_situation', 'goal', 'current_cases', 'mental_state', 'note')
    keys = [k for k in pref if k in state] + [k for k in state if k not in pref]
    parts = []
    for k in keys:
        v = state.get(k)
        if v in (None, '', [], {}):
            continue
        parts.append(f'{k}：{_short_plain(v, per_value)}')
        if len(parts) >= max_keys:
            break
    return '；'.join(parts) if parts else '状态详见档案'

def char_sort_key(rec: dict[str, Any], explicit_ids: set[str], req_list: list[str], keywords: list[str]) -> tuple[int, int, str]:
    cid = str(rec.get('id'))
    nm = str(rec.get('name', ''))
    la = rec.get('last_appearance')
    m = re.search(r'\d+', str(la if la is not None else '0'))
    last_ch = int(m.group(0)) if m else 0
    req_set = {str(x) for x in req_list if x}
    if cid in explicit_ids or cid in req_set:
        tier = 0
    elif any((k and (k in nm or nm in k) for k in keywords)):
        tier = 1
    else:
        tier = 2
    return (tier, -last_ch, cid)

def _pin_specs(config: dict[str, Any]) -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    for raw in config.get('pinned_world_sections') or []:
        if not isinstance(raw, str) or '#' not in raw:
            continue
        fname, sub = raw.split('#', 1)
        fname = fname.strip().removesuffix('.md')
        sub = sub.strip()
        if fname and sub:
            specs.append((fname, sub))
    return specs

def _render_world_chunk(heading: str, body: str, parent_h2: str) -> str:
    if heading == '（引言/前言）':
        return body.strip()
    clean = heading.lstrip('#').strip()
    rest = '\n'.join(body.splitlines()[1:]).strip()
    crumb = f'{parent_h2} › {clean}' if parent_h2 and parent_h2 != clean else clean
    return f'#### {crumb}\n\n{rest}'.rstrip()

def _demote_small_full(text: str) -> str:
    return re.sub(r'(?m)^#{1,3}\s+', '#### ', text).strip()

def _score_world_secs(secs: list[tuple[str, str]], term_set: list[str], content_len: int) -> tuple[list[tuple[int, int, str, str]], dict[int, str], list[tuple[int, str, int]]]:
    scored: list[tuple[int, int, str, str]] = []
    parents: dict[int, str] = {}
    cands: list[tuple[int, str, int]] = []
    cur_h2 = ''
    rel_key = ''
    for idx, (heading, body) in enumerate(secs):
        if heading.startswith('## ') and not heading.startswith('### '):
            cur_h2 = heading[3:].strip()
            parents[idx] = ''
        elif heading.startswith('### '):
            parents[idx] = cur_h2
        else:
            parents[idx] = ''
        score = 0
        for t in term_set:
            cnt = body.count(t)
            if cnt:
                score += cnt + (6 if t in heading else 0)
        scored.append((score, idx, heading, body))
        if score > 0 and content_len > 700 and not heading.startswith('# ') and heading != '（引言/前言）':
            cands.append((score, '', idx))
    return scored, parents, cands

def collect_cover_summaries(root: Path, previous: int) -> tuple[list[tuple[int, int, Path]], bool]:
    summaries: list[tuple[int, int, Path]] = []
    closed_prev: list[tuple[int, int, Path]] = []
    for path in (root / 'memory' / 'summaries').glob('*.md'):
        match = re.fullmatch(r'(\d+)-(\d+)', path.stem)
        if match:
            s_n, e_n = int(match.group(1)), int(match.group(2))
            if s_n <= previous <= e_n:
                summaries.append((s_n, e_n, path))
            elif e_n < previous:
                closed_prev.append((s_n, e_n, path))
    summaries.sort(key=lambda x: (x[1] - x[0], -x[1]))
    if summaries:
        return summaries, True
    closed_prev.sort(key=lambda x: (-x[1], x[1] - x[0]))
    return closed_prev[:1], False


def select_world_lines(root: Path, config: dict[str, Any], keywords: list[str], outline_target: str, extra_terms: list[str], full_world: bool=False, only_world: list[str] | None=None, pinned_only: bool=False) -> list[str]:
    """Relevance-selected world sections with pinned core rules, breadcrumbs and clean heading levels."""
    world_files = sorted((root / 'memory' / 'world').glob('*.md')) if (root / 'memory' / 'world').is_dir() else []
    lines: list[str] = []
    if only_world:
        wanted = {w.strip().removesuffix('.md') for w in only_world if w.strip()}
        world_files = [wf for wf in world_files if wf.stem in wanted or wf.name in only_world]
    if not world_files:
        return ['未匹配 memory/world 设定文件（如指定 --world 请核对文件名）。']
    terms = {k.strip() for k in keywords if k and len(k.strip()) >= 2}
    terms.update((t for t in extra_terms if t and len(t) >= 2))
    terms.update(re.findall(r'\d{1,2}月\d{1,2}日|D\d+', outline_target))
    term_set = sorted(terms, key=len, reverse=True)
    if full_world:
        cap = int(config.get('max_world_chars_per_file', 15000))
        for wf in world_files:
            content = read_text(wf).strip()
            if cap > 0 and len(content) > cap:
                content = content[:cap] + f'\n\n[超 {cap} 字截断；完整见 {wf.relative_to(root)}]'
            lines.extend([f'### {wf.relative_to(root)}', '', content, ''])
        return lines
    cap_per = max(400, int(config.get('world_section_budget_chars', 1800)))
    total_cap = max(1000, int(config.get('max_world_total_chars', 5200)))
    pins = _pin_specs(config)
    file_meta: list[dict[str, Any]] = []
    candidates: list[tuple[int, str, int]] = []
    for wf in world_files:
        rel = str(wf.relative_to(root)).replace('\\', '/')
        content = read_text(wf).strip()
        secs = _split_md_sections(content)
        scored, parents, cands = _score_world_secs(secs, term_set, len(content))
        candidates.extend((sc, rel, ix) for sc, _, ix in cands)
        file_meta.append({'rel': rel, 'content': content, 'scored': scored, 'parents': parents, 'stem': wf.stem})
    picked: dict[str, set[int]] = {}
    file_used: dict[str, int] = {}
    used = 0

    def _add_pick(rel: str, idx: int, body: str) -> None:
        nonlocal used
        sel = picked.setdefault(rel, set())
        if idx in sel:
            return
        sel.add(idx)
        file_used[rel] = file_used.get(rel, 0) + len(body) + 50
        used += len(body) + 50

    for fm in file_meta:
        rel = fm['rel']
        for _, idx, heading, body in fm['scored']:
            if any((fm['stem'] == f and sub in heading) for f, sub in pins):
                _add_pick(rel, idx, body)
    if not pinned_only:
        for fm in file_meta:
            rel, content = fm['rel'], fm['content']
            if len(content) <= 700 and rel not in picked and used + len(content) <= total_cap:
                picked[rel] = {-1}
                file_used[rel] = len(content)
                used += len(content)
        scored_by_key = {(fm['rel'], idx): body for fm in file_meta for _, idx, _, body in fm['scored']}
        for score, rel, idx in sorted(candidates, key=lambda x: (-x[0], x[1], x[2])):
            if rel in picked and -1 in picked[rel]:
                continue
            body = scored_by_key[(rel, idx)]
            if file_used.get(rel, 0) + len(body) + 50 > cap_per or used + len(body) + 50 > total_cap:
                continue
            _add_pick(rel, idx, body)
    unpicked: list[str] = []
    for fm in file_meta:
        rel, content, scored = fm['rel'], fm['content'], fm['scored']
        sel = picked.get(rel)
        if not sel:
            if not pinned_only:
                titles = [h.lstrip('#').strip()[:16] for _, _, h, _ in scored if not h.startswith('（') and not h.startswith('# ') and not h.startswith('### ')][:4]
                unpicked.append(f'`{rel}`（{'/'.join(titles)}）')
            continue
        lines.append(f'### {rel}')
        lines.append('')
        if -1 in sel:
            lines.extend([_demote_small_full(content), ''])
        else:
            chosen = [s for s in scored if s[1] in sel]
            chosen.sort(key=lambda x: x[1])
            for _, idx, heading, body in chosen:
                lines.extend([_render_world_chunk(heading, body, fm['parents'].get(idx, '')), ''])
    if unpicked and not pinned_only:
        lines.append('> 其余世界设定小节未展开（按需定点 Read，勿整篇盲读）：' + '；'.join(unpicked[:8]) + '\n')
    return lines

def world_index_only_lines(root: Path) -> list[str]:
    lines = ['## 世界规则与写作约束（索引模式：仅列文件与小节标题，需要哪节按路径定点 Read）', '']
    world_files = sorted((root / 'memory' / 'world').glob('*.md')) if (root / 'memory' / 'world').is_dir() else []
    for wf in world_files:
        rel = str(wf.relative_to(root)).replace('\\', '/')
        secs = _split_md_sections(read_text(wf).strip())
        titles = [h.lstrip('#').strip()[:20] for h, _ in secs if not h.startswith('（')][:8]
        lines.append(f'- `{rel}`：{' / '.join(titles)}')
    lines.append('')
    return lines

def format_event_compact(event: dict[str, Any], char_names: dict[str, str]) -> str:
    src = event.get('source') or {}
    ch = src.get('chapter')
    ps = src.get('paragraphs')
    path = src.get('path') or (f'manuscript/chapters/{ch:06d}.md' if isinstance(ch, int) else 'memory/events.jsonl')
    fact = (event.get('fact') or '').replace('\n', ' ').strip()
    if len(fact) > 145:
        fact = fact[:145] + '…'
    quote = (src.get('quote') or '').replace('\n', '').strip()
    if len(quote) > 36:
        quote = quote[:36] + '…'
    names = [char_names.get(str(p), str(p)) for p in event.get('participants') or []][:4]
    pstr = '、'.join(names)
    return f'- {event.get('id')}（{path} 段{ps}）｜{fact}' + (f'｜{pstr}' if pstr else '') + (f'｜原句：“{quote}”' if quote else '')

def compact_loop(loop: dict[str, Any]) -> dict[str, Any]:
    ann = annotate_loop(loop)
    out: dict[str, Any] = {}
    for k in ('id', 'status', 'surface_meaning', 'true_meaning', '_true_meaning_status', 'due_start', 'due_end', 'related_entities'):
        if k in ann and ann[k] is not None:
            v = ann[k]
            if k == 'true_meaning' and isinstance(v, str) and (len(v) > 160):
                v = v[:160] + '…'
            if k == 'related_entities' and isinstance(v, list):
                v = v[:5]
            out[k] = v
    return out

def annotate_loop(loop: dict[str, Any]) -> dict[str, Any]:
    item = dict(loop)
    if item.get('true_meaning'):
        ts = item.get('truth_status')
        if ts in {'canon_text', 'author_setting'}:
            item['_true_meaning_status'] = '正文/作者设定已确认（仍需结合对应正文理解）'
        else:
            item['_true_meaning_status'] = '拟定真相/推测（truth_status 未标 canon_text 或 author_setting）：非正文已证事实，角色不得当作已知真相断言或回述'
    return item

def _fit_blocks_to_budget(blocks: list[tuple[str, list[str], int, str]], budget: int, footer_reserve: int=1200) -> str:
    """Assemble versions under budget via priority-ordered round-robin degradation.

    Each pass steps every still-downgradable block by one clean level (highest priority number
    first) instead of exhausting one block down to its empty skeleton before touching others.
    priority 0 blocks are never downgraded.
    """

    def assemble() -> str:
        return '\n'.join((blocks[i][1][choices[i]].strip() for i in range(len(blocks)) if blocks[i][1])) + '\n'
    choices = [0 for _ in blocks]
    text = assemble()
    if budget <= 0:
        return text
    order = sorted(range(len(blocks)), key=lambda i: (-blocks[i][2], i))
    for _ in range(500):
        if len(text) + footer_reserve <= budget:
            return text
        stepped = False
        for idx in order:
            if blocks[idx][2] == 0:
                continue
            if choices[idx] + 1 < len(blocks[idx][1]):
                choices[idx] += 1
                text = assemble()
                stepped = True
                if len(text) + footer_reserve <= budget:
                    return text
        if not stepped:
            break
    return text
