from __future__ import annotations
from typing import Any
from collections import Counter
from pathlib import Path
from functools import lru_cache
import re
from .constants import DEFAULT_COINED_SUFFIXES, _COINED_BAD_FIRST_CHARS, _COINED_BOUNDARY_CHARS, _COINED_GENERIC_STOP, _COINED_NAME_RES, _COINED_RIGHT_VERB_CHARS, _COINED_STRIP_LEFT_CHARS
from .io import _resolve_cached, iter_jsonl, read_text
from .terms_match import extract_world_term_candidates

@lru_cache(maxsize=256)
def _cached_pattern(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)

def _setting_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for sub in ('memory/world', 'outlines'):
        d = root / sub
        if d.is_dir():
            files.extend(sorted(d.rglob('*.md')))
    files.extend(sorted(root.glob('*.md')))
    return files

def collect_setting_corpus(root: Path, _files: list[Path] | None=None) -> str:
    parts: list[str] = []
    for p in _setting_files(root) if _files is None else _files:
        try:
            parts.append(read_text(p))
        except OSError:
            continue
    return '\n'.join(parts)

@lru_cache(maxsize=256)
def _prefix_parts(prefix2: str, setting_corpus: str) -> tuple[str, ...]:
    b_re = _cached_pattern('[' + re.escape(''.join(sorted(_COINED_BOUNDARY_CHARS))) + ']')
    out: list[str] = []
    for mm in re.finditer('(?=(' + re.escape(prefix2) + '[\\u4e00-\\u9fff]{0,4}))', setting_corpus):
        part = b_re.split(mm.group(1))[0]
        if 2 <= len(part) <= 8:
            out.append(part)
    return tuple(out)

def _prior_canon_text(canon_files: list[tuple[int, Path]]) -> str:
    return '\n'.join((read_text(p) for _, p in canon_files))

def extract_coined_candidates(text: str, config: dict[str, Any] | None=None) -> list[dict[str, Any]]:
    """Discover unknown proper-noun candidates from prose without jieba or external models.

    Uses conservative boundary splitting + high-purity coined-noun suffixes + explicit naming clauses.
    Designed for high precision on setting nouns (e.g. 淬体液, 筑基丹, 太虚诀, 聚灵符, 破空梭).
    """
    config = config or {}
    suffix_set = set(DEFAULT_COINED_SUFFIXES)
    for x in config.get('coined_term_suffixes') or []:
        if isinstance(x, str) and len(x) == 1:
            suffix_set.add(x)
    for x in config.get('coined_term_extra_suffixes') or []:
        if isinstance(x, str) and len(x) == 1:
            suffix_set.add(x)
    boundary = set(_COINED_BOUNDARY_CHARS)
    for c in config.get('term_discovery_extra_cut_chars') or []:
        if isinstance(c, str):
            boundary.update(c)
    boundary_re = _cached_pattern('[' + re.escape(''.join(sorted(boundary))) + ']')
    seg_re = _cached_pattern('[，。！？；：、“”‘’（）《》—…·\\s#0-9A-Za-z]+')
    generic_stop = set(_COINED_GENERIC_STOP)
    for g in config.get('term_discovery_extra_generic_stop') or []:
        if isinstance(g, str) and g.strip():
            generic_stop.add(g.strip())
    counts: Counter[str] = Counter()
    examples: dict[str, list[tuple[int, str]]] = {}
    first_para: dict[str, int] = {}

    def add_word(w: str, line_idx: int, line: str) -> None:
        w = w.strip()
        while len(w) > 2 and w[0] in _COINED_STRIP_LEFT_CHARS:
            w = w[1:]
        if len(w) < 2 or w[0] in _COINED_BAD_FIRST_CHARS:
            return
        counts[w] += 1
        examples.setdefault(w, [])
        if len(examples[w]) < 3:
            examples[w].append((line_idx, line))
        first_para.setdefault(w, line_idx)
    lines = [l for l in text.splitlines() if l.strip()]
    for line_idx, line in enumerate(lines, start=1):
        for rx in _COINED_NAME_RES:
            for m in rx.finditer(line):
                raw_w = m.group(1)
                cut_m = re.search('[是乃则也]', raw_w)
                if cut_m and cut_m.start() >= 2:
                    raw_w = raw_w[:cut_m.start()]
                add_word(raw_w, line_idx, line)
        for seg in seg_re.split(line):
            if not seg:
                continue
            for piece in boundary_re.split(seg):
                if not piece:
                    continue
                for i, ch_c in enumerate(piece):
                    if ch_c in suffix_set and i >= 1:
                        if i + 1 == len(piece) or piece[i + 1] in _COINED_RIGHT_VERB_CHARS:
                            max_l = min(8, i + 1)
                            chosen = piece[i + 1 - 2:i + 1]
                            for L in range(3, max_l + 1):
                                cand = piece[i + 1 - L:i + 1]
                                if cand[0] in _COINED_STRIP_LEFT_CHARS:
                                    continue
                                chosen = cand
                            add_word(chosen, line_idx, line)
    words = sorted(counts.keys(), key=lambda w: (-len(w), -counts[w], w))
    kept: list[str] = []
    for w in words:
        if w in generic_stop:
            continue
        if any((w != k and w in k and (counts[w] <= counts[k]) for k in kept)):
            continue
        kept.append(w)
    kept.sort(key=lambda w: (first_para.get(w, 999999), w))
    return [{'word': w, 'count': counts[w], 'first_para': first_para.get(w, 1), 'examples': examples.get(w, [])} for w in kept]

def find_similar_registered_terms(word: str, registered_needles: list[str]) -> list[str]:
    """Suggest existing similar terms (e.g. 淬体液 vs 淬体境/淬体剂) to catch accidental coinages."""
    out: list[str] = []
    for n in registered_needles:
        if not n or len(n) < 2:
            continue
        common = 0
        for a, b in zip(word, n):
            if a == b:
                common += 1
            else:
                break
        if common >= 2 or n in word or (word in n and len(word) >= 2):
            if n not in out:
                out.append(n)
    return out[:5]

def discover_coined_terms_in_text(root: Path, text: str, config: dict[str, Any], extra_registered: list[str] | None=None, allow_words: list[str] | None=None, exclude_prior_chapter: int | None=None, strict_all_canon_first: bool=False, _shared: dict[str, Any] | None=None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (hard_unknown_coined, setting_doc_only_candidates) against prior canon and setting docs."""
    root = _resolve_cached(str(root))
    raw_cands = extract_coined_candidates(text, config)
    reg_needles: set[str] = set(extra_registered or [])
    ms_dir = root / 'manuscript' / 'chapters'
    if _shared is not None and 'reg_base' in _shared:
        reg_needles |= _shared['reg_base']
    else:
        base_reg: set[str] = set()
        tp = root / 'memory' / 'terms.jsonl'
        try:
            for _, obj in iter_jsonl(tp):
                if isinstance(obj, dict):
                    if isinstance(obj.get('term'), str) and obj['term'].strip():
                        base_reg.add(obj['term'].strip())
                    for a in obj.get('aliases') or []:
                        if isinstance(a, str) and a.strip():
                            base_reg.add(a.strip())
        except Exception:
            pass
        reg_needles |= base_reg
        if _shared is not None:
            _shared['reg_base'] = base_reg
    ignore_set = {w.strip() for w in config.get('term_discovery_ignore') or [] if isinstance(w, str) and w.strip()}
    ignore_set.update((w.strip() for w in allow_words or [] if isinstance(w, str) and w.strip()))
    if _shared is not None:
        all_canon = _shared.get('all_canon')
        if all_canon is None:
            all_canon = [(int(p.stem), p) for p in sorted(ms_dir.glob('*.md')) if p.stem.isdigit()] if ms_dir.is_dir() else []
            _shared['all_canon'] = all_canon
        canon_files = [(ch, p) for ch, p in all_canon if exclude_prior_chapter is None or ch < exclude_prior_chapter]
    else:
        canon_files = []
        if ms_dir.is_dir():
            for p in sorted(ms_dir.glob('*.md')):
                if p.stem.isdigit():
                    ch = int(p.stem)
                    if exclude_prior_chapter is None or ch < exclude_prior_chapter:
                        canon_files.append((ch, p))
    canon_text_all = _prior_canon_text(canon_files)
    if _shared is not None and 'setting_corpus' in _shared:
        setting_corpus = _shared['setting_corpus']
    else:
        setting_corpus = collect_setting_corpus(root)
        if _shared is not None:
            _shared['setting_corpus'] = setting_corpus
    wkey = tuple(config.get('term_candidate_stopwords') or [])
    if _shared is not None and _shared.get('wkey') == wkey and ('wcands' in _shared):
        world_cands = _shared['wcands']
    else:
        world_cands = extract_world_term_candidates(root, config.get('term_candidate_stopwords') or [])
        if _shared is not None:
            _shared['wkey'] = wkey
            _shared['wcands'] = world_cands
    sim_pool = sorted(reg_needles | set(world_cands))
    formal = set(sim_pool)
    sim_cache: dict[str, list[str]] = {}

    def similar_for(w: str) -> list[str]:
        if w in sim_cache:
            return sim_cache[w]
        pool = list(sim_pool)
        if len(w) >= 2 and setting_corpus:
            for part in _prefix_parts(w[:2], setting_corpus):
                if part != w and part not in pool:
                    pool.append(part)
        filtered = [p for p in pool if p in formal or (len(p) == len(w) and (not any((bad in p for bad in ('最', '很', '恢', '极', '训')))))]
        ordered = sorted(filtered, key=lambda p: (0 if p in formal else 1, -(len(w) - len(set(w) ^ set(p)))))
        res = find_similar_registered_terms(w, ordered)[:4]
        sim_cache[w] = res
        return res
    hard_unknown: list[dict[str, Any]] = []
    setting_only: list[dict[str, Any]] = []
    for item in raw_cands:
        w = item['word']
        if w in reg_needles or w in ignore_set or w in canon_text_all:
            continue
        item2 = dict(item)
        item2['similar_registered'] = similar_for(w)
        if w in setting_corpus:
            setting_only.append(item2)
        else:
            hard_unknown.append(item2)
    return (hard_unknown, setting_only)

def format_coined_candidates_lines(hard_unknown: list[dict[str, Any]], setting_only: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    if hard_unknown:
        lines.append('### 【疑似临场新造名词——设定文档、既有正史与 terms.jsonl 中均无记录】')
        lines.append('')
        lines.append('> 这类词没有设定出处背书，AI 写起来往往觉得很合理（如“淬体液”），读者却没见过解释。必须处理或经作者确认豁免，不得忽略。')
        lines.append('')
        for it in hard_unknown:
            w = it['word']
            sim = f'｜近似已有术语（确认是否笔误/私造）：{'、'.join(it['similar_registered'])}' if it.get('similar_registered') else ''
            lines.append(f'- **{w}**（本章出现 {it['count']} 次，首见第 {it['first_para']} 非空段{sim}）')
            for p_idx, line_txt in it.get('examples', [])[:2]:
                lines.append(f'  - 例句 [{p_idx}]：{line_txt[:90]}')
        lines.append('')
    if setting_only:
        lines.append('### 设定文档中有依据、但未在正史与 terms.jsonl 登记过的候选词（请确认是否需解释或入账登记）')
        lines.append('')
        for it in setting_only[:10]:
            lines.append(f'- {it['word']}（本章出现 {it['count']} 次，首见第 {it['first_para']} 非空段）')
        lines.append('')
    return lines
