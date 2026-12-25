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
TOP_SECTION_RE = re.compile('(?m)^## (?:写作约束|世界规则与写作约束|术语与名词首现解释|本章与后续细纲衔接|分层摘要|最近定稿正文|最近数章|最近世界状态快照|相关人物|相关事件|活跃伏笔|关键词原文定位|写作前待办)')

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
        compact['speech_style'] = record['speech_style'][:50]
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

def _short_item(item: Any, max_str: int=100) -> Any:
    if isinstance(item, dict):
        out = dict(item)
        for k, v in list(out.items()):
            if isinstance(v, str) and len(v) > max_str and (k not in ('id', 'status')):
                out[k] = v[:max_str] + '…'
        return out
    if isinstance(item, str) and len(item) > max_str + 20:
        return item[:max_str + 20] + '…'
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

def select_world_lines(root: Path, config: dict[str, Any], keywords: list[str], outline_target: str, extra_terms: list[str], full_world: bool=False, only_world: list[str] | None=None) -> list[str]:
    """Relevance-selected world sections with directory index + exact file pointers (or full text)."""
    world_files = sorted((root / 'memory' / 'world').glob('*.md')) if (root / 'memory' / 'world').is_dir() else []
    lines: list[str] = []
    if only_world:
        wanted = {w.strip().removesuffix('.md') for w in only_world if w.strip()}
        world_files = [wf for wf in world_files if wf.stem in wanted or wf.name in only_world]
    if not world_files:
        return ['未匹配 memory/world 设定文件（如指定 --world 请核对文件名）。']
    terms = {k.strip() for k in keywords if k and len(k.strip()) >= 2}
    terms.update((t for t in extra_terms if t and len(t) >= 2))
    terms.update(re.findall('\\d{1,2}月\\d{1,2}日|D\\d+', outline_target))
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
    file_meta: list[tuple[str, str, int, list[tuple[int, int, str, str]]]] = []
    candidates: list[tuple[int, str, int, str, str]] = []
    for wf in world_files:
        rel = str(wf.relative_to(root)).replace('\\', '/')
        content = read_text(wf).strip()
        secs = _split_md_sections(content)
        scored: list[tuple[int, int, str, str]] = []
        for idx, (heading, body) in enumerate(secs):
            score = 0
            for t in term_set:
                cnt = body.count(t)
                if cnt:
                    score += cnt + (6 if t in heading else 0)
            scored.append((score, idx, heading, body))
            if score > 0 and len(content) > 700:
                candidates.append((score, rel, idx, heading, body))
        file_meta.append((rel, content, len(secs), scored))
    picked: dict[str, set[int]] = {}
    file_used: dict[str, int] = {}
    used = 0
    for rel, content, _, _ in file_meta:
        if len(content) <= 700 and used + len(content) <= total_cap:
            picked[rel] = {-1}
            file_used[rel] = len(content)
            used += len(content)
    for score, rel, idx, heading, body in sorted(candidates, key=lambda x: (-x[0], x[1], x[2])):
        if rel in picked and -1 in picked[rel]:
            continue
        f_u = file_used.get(rel, 0)
        header_overhead = 50
        if f_u + len(body) + header_overhead > cap_per or used + len(body) + header_overhead > total_cap:
            continue
        picked.setdefault(rel, set()).add(idx)
        file_used[rel] = f_u + len(body) + header_overhead
        used += len(body) + header_overhead
    unpicked: list[str] = []
    for rel, content, n_secs, scored in file_meta:
        sel = picked.get(rel)
        if not sel:
            titles = [h.lstrip('#').strip()[:16] for _, _, h, _ in scored if not h.startswith('（')][:4]
            unpicked.append(f'`{rel}`（{'/'.join(titles)}）')
            continue
        lines.append(f'### {rel}')
        lines.append('')
        if -1 in sel:
            lines.extend([content, ''])
        else:
            chosen = [s for s in scored if s[1] in sel]
            chosen.sort(key=lambda x: x[1])
            for _, _, _, body in chosen:
                lines.extend([body, ''])
    if unpicked:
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

def _fit_blocks_to_budget(blocks: list[tuple[str, list[str], int, str]], budget: int, footer_reserve: int=520) -> str:
    """Assemble pre-rendered lossless versions (richest -> leanest) per block under budget.

    Each block tuple is (key, versions, priority, hint). priority 0 blocks are never downgraded.
    Downgrades step from lowest-value (highest priority number) blocks first, one clean level at a time.
    """

    def assemble() -> str:
        return '\n'.join((blocks[i][1][choices[i]].strip() for i in range(len(blocks)) if blocks[i][1])) + '\n'
    choices = [0 for _ in blocks]
    text = assemble()
    if budget <= 0:
        return text
    order = sorted(range(len(blocks)), key=lambda i: (-blocks[i][2], i))
    for _ in range(2000):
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
                break
        if not stepped:
            break
    return text
