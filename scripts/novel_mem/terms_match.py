from __future__ import annotations
from typing import Any
from pathlib import Path
import json
from functools import lru_cache
import re
from .constants import TERM_CANDIDATE_STOPWORDS
from .io import _para_bounds, _resolve_cached, read_non_empty_lines, read_text_or_none

def norm_para_range(paragraphs: Any) -> tuple[int, int] | None:
    b = _para_bounds(paragraphs)
    return b if b is not None and 1 <= b[0] <= b[1] else None

def _match_spans_in_line(line: str, needles: list[str], compiled_excludes: list[re.Pattern[str]]) -> list[tuple[int, int, str]]:
    excl_spans = [m.span() for rx in compiled_excludes for m in rx.finditer(line)]
    raw: list[tuple[int, int, str]] = []
    for needle in needles:
        if not needle:
            continue
        start = 0
        while True:
            pos = line.find(needle, start)
            if pos < 0:
                break
            raw.append((pos, pos + len(needle), needle))
            start = pos + 1
    raw.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    kept: list[tuple[int, int, str]] = []
    for s, e, needle in raw:
        if any((s < ke and ks < e for ks, ke in excl_spans)):
            continue
        if any((s < ke and ks < e for ks, ke, _ in kept)):
            continue
        kept.append((s, e, needle))
    return kept

def find_first_in_lines(lines: list[str], term: str, aliases: list[str] | None=None, compiled_excludes: list[re.Pattern[str]] | None=None) -> tuple[int, str] | None:
    """Return 1-based non-empty line index (including '#' heading) and matched word, or None."""
    needles = sorted({t for t in [term] + list(aliases or []) if isinstance(t, str) and t}, key=len, reverse=True)
    if not needles:
        return None
    excl = compiled_excludes or []
    single = needles[0] if len(needles) == 1 else None
    for idx, line in enumerate(lines, start=1):
        if single is not None:
            if single not in line:
                continue
        elif not any((n in line for n in needles)):
            continue
        raw: list[tuple[int, int, str]] = []
        for nd in needles:
            start = 0
            while True:
                pos = line.find(nd, start)
                if pos < 0:
                    break
                raw.append((pos, pos + len(nd), nd))
                start = pos + 1
        raw.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        excl_spans = [m.span() for rx in excl for m in rx.finditer(line)] if excl else []
        for s, e, nd in raw:
            if not any((s < ke and ks < e for ks, ke in excl_spans)):
                return (idx, nd)
    return None

def _compile_excludes(patterns: Any, label: str, errors: list[str]) -> list[re.Pattern[str]]:
    if patterns is None:
        return []
    if not isinstance(patterns, list):
        errors.append(f'{label}：exclude_patterns 必须是字符串正则数组')
        return []
    out: list[re.Pattern[str]] = []
    for pat in patterns:
        if not isinstance(pat, str) or not pat:
            errors.append(f'{label}：exclude_patterns 含非法正则：{pat!r}')
            continue
        try:
            out.append(re.compile(pat))
        except re.error as exc:
            errors.append(f'{label}：exclude_patterns 正则编译失败 {pat!r}：{exc}')
    return out

def try_compile_excludes(patterns: Any) -> list[re.Pattern[str]]:
    out: list[re.Pattern[str]] = []
    for pat in patterns or []:
        try:
            out.append(re.compile(pat))
        except re.error:
            pass
    return out

def first_canon_hit(root: Path, term: str, aliases: list[str], excl: list[re.Pattern[str]]) -> tuple[int, int, str] | None:
    ms_dir = Path(root) / 'manuscript' / 'chapters'
    for p in sorted(ms_dir.glob('*.md')) if ms_dir.is_dir() else []:
        if p.stem.isdigit():
            hit = find_first_in_lines(read_non_empty_lines(p), term, aliases, excl)
            if hit is not None:
                return (int(p.stem), hit[0], hit[1])
    return None

def _world_paths(root: Path) -> list[Path]:
    out: list[Path] = []
    for sub, pat in (('memory/characters', '*.json'), ('memory/world', '*.md')):
        d = root / sub
        if d.is_dir():
            out.extend(sorted(d.glob(pat)))
    return out

@lru_cache(maxsize=512)
def _char_names_from_text(text: str) -> frozenset[str]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return frozenset()
    names: set[str] = set()
    if isinstance(obj, dict):
        nm = obj.get('name')
        if isinstance(nm, str) and nm.strip():
            names.add(nm.strip())
        for al in obj.get('aliases') or []:
            if isinstance(al, str) and al.strip():
                names.add(al.strip())
    return frozenset(names)

_META_CANDIDATE_PARTS = ('正史', '锚点', '口径', '千分位', '为何', '什么是', '只能提供')

@lru_cache(maxsize=512)
def _clean_world_tokens(text: str) -> tuple[str, ...]:
    strip_chars = ' \t「」“”‘’"\'《》〈〉：:，,、。．（）()【】[]—-·'
    title_suffixes = ('医生', '老师', '教官', '校长', '主任')
    out: set[str] = set()
    for tok in re.findall('\\*\\*([^*\\n]{2,16})\\*\\*', text) + re.findall('`([^`\\n]{2,20})`', text):
        raw_tok = tok.strip()
        clean = raw_tok.strip(strip_chars)
        if not re.fullmatch('[\\u4e00-\\u9fff]{2,8}', clean):
            m = re.match('^([\\u4e00-\\u9fff]{2,8})(?:[（(][^）)\\n]{1,12}[）)]|[：:][\\u4e00-\\u9fff]{1,12})$', raw_tok)
            clean = m.group(1) if m else ''
        if any(part in clean for part in _META_CANDIDATE_PARTS) or clean.endswith('逗号'):
            continue
        if clean and (not (len(clean) >= 3 and clean.endswith(title_suffixes))):
            out.add(clean)
    return tuple(out)

def extract_world_term_candidates(root: Path, extra_stopwords: list[str] | None=None) -> list[str]:
    """High-signal candidates from world docs: **bold** and `backtick` tokens (2-8 Chinese chars)."""
    root = _resolve_cached(str(root))
    stopwords = set(TERM_CANDIDATE_STOPWORDS) | {s for s in extra_stopwords or [] if isinstance(s, str)}
    person_names: set[str] = set()
    paths = _world_paths(root)
    world_dir = root / 'memory' / 'world'
    found: set[str] = set()
    for p in paths:
        txt = read_text_or_none(p)
        if txt is None:
            continue
        if p.suffix == '.json':
            person_names |= _char_names_from_text(txt)
        else:
            found.update(_clean_world_tokens(txt))
    return sorted((t for t in found if t not in stopwords and t not in person_names)) if world_dir.is_dir() else []
