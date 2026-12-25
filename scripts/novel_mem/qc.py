from __future__ import annotations
from typing import Any
from itertools import combinations
import re
from .constants import DEFAULT_DRAFT_BANNED_PHRASES, TERM_EXPLAIN_CUE_RE, _FLAVOR_DLG_RULES, _FLAVOR_RULES, _HD_AI_PATTERNS, _HD_HOOK_TYPES, _HD_PAYOFF_KEYWORDS, _META_DISCOURSE_RE, _QC_AI_PATTERNS, _QC_HOOK_SIGNALS, _QC_PAYOFF_WORDS, _REN_AI_RE, _STRONG_EXPLAIN_CUE_RE
from .io import quote_in_paragraphs
from .terms_match import find_first_in_lines

def _cn_count(text: str) -> int:
    return len(re.findall('[\\u4e00-\\u9fa5]', text))

def chapter_qc_metrics(lines: list[str], min_chars: int, max_chars: int) -> dict[str, Any]:
    text = '\n\n'.join(lines)
    body_text = '\n\n'.join(lines[1:]) if lines and lines[0].startswith('#') else text
    paras = [p.strip() for p in re.split('\\n\\s*\\n|\\n', body_text) if p.strip()]
    body_cn = _cn_count(body_text)
    all_cn = _cn_count(text)
    quotes = re.findall('[“\\"]([^”\\"]{1,200})[”\\"]', body_text)
    dlg = sum((len(q) for q in quotes))
    dlg_ratio = dlg / all_cn if all_cn else 0.0
    ai_hits: list[tuple[str, int]] = []
    for name, pat in _QC_AI_PATTERNS:
        n = len(re.findall(pat, body_text))
        if n:
            ai_hits.append((name, n))
    ai_total = sum((n for _, n in ai_hits))
    long_paras = [p for p in paras if _cn_count(p) > 120]
    long_ratio = len(long_paras) / len(paras) if paras else 0.0
    tail = body_text.strip()[-80:] if body_text.strip() else ''
    hook_types = [desc for pat, desc in _QC_HOOK_SIGNALS if re.search(pat, tail, re.M)]
    payoff_hits = sum((body_text.count(w) for w in _QC_PAYOFF_WORDS))
    per_payoff = body_cn / payoff_hits if payoff_hits else 999999.0
    qc_score = 100
    if all_cn < min_chars:
        qc_score -= 15
    if dlg_ratio < 0.2:
        qc_score -= 15
    elif dlg_ratio > 0.55:
        qc_score -= 8
    if ai_total > 3:
        qc_score -= min(30, (ai_total - 3) * 4)
    if long_ratio > 0.15:
        qc_score -= 10
    if not hook_types:
        qc_score -= 20
    if per_payoff > 800:
        qc_score -= 10
    qc_score = max(0, min(100, qc_score))
    fl_hits: list[str] = []
    fl_weight = 0
    for pat, kind, weight in _FLAVOR_RULES:
        matches = list(re.finditer(pat, body_text, re.M))
        for m in matches:
            fl_hits.append(f'{kind}:{m.group(0)[:24]}')
        fl_weight += sum((weight for _ in matches))
    fl_dlg = 0
    for line in body_text.split('\n'):
        if any((re.search(dp, line, re.M) for dp in _FLAVOR_DLG_RULES)):
            fl_dlg += 1
    n_paras = max(1, len(paras))
    penalty = fl_weight + fl_dlg * 2
    flavor_score = round(max(0.0, min(100.0, 100 - penalty * 100 / max(20, n_paras))), 1)
    clean = re.sub('[#*>`_~\\-]{1,}', ' ', body_text)
    clean = re.sub('\\s+', ' ', clean).strip()
    htail = clean[-200:] if len(clean) > 200 else clean
    h_stars = 0
    for stars, kws in _HD_HOOK_TYPES:
        n_st = stars.count('★')
        if any((kw in htail for kw in kws)) and n_st > h_stars:
            h_stars = n_st
    pay_n = sum((clean.count(kw) for kw in _HD_PAYOFF_KEYWORDS))
    hp_paras = [p for p in re.split('\\n\\s*\\n', body_text) if p.strip()]

    def strip_len(s: str) -> int:
        return len(re.sub('\\s+', ' ', re.sub('[#*>`_~\\-]{1,}', ' ', s)).strip())
    longest_par = max((strip_len(p) for p in hp_paras), default=0)
    h_dialogs = len(re.findall('[“\\"][^”\\"]{1,60}[”\\"]', body_text))
    h_ai_cnt = sum((1 for p in _HD_AI_PATTERNS if re.search(p, clean)))
    hook_score = min(h_stars, 5) * 1.4 + min(pay_n, 2) * 1.0 + (0.5 if longest_par <= 200 else 0.0) + (0.5 if h_dialogs >= 3 else 0.0) - 0.3 * h_ai_cnt
    hook_score = round(max(0.0, min(10.0, hook_score)), 1)
    longest_hz = max((_cn_count(l) for l in lines), default=0)
    return {'chars': body_cn, 'chars_with_title': all_cn, 'title_chars': all_cn - body_cn, 'dialog_ratio': round(dlg_ratio, 4), 'qc_score': qc_score, 'qc_ai_total': ai_total, 'qc_ai_hits': ai_hits, 'hook_end_signals': hook_types, 'long_para_ratio': round(long_ratio, 4), 'long_para_count': len(long_paras), 'flavor_score': flavor_score, 'flavor_hits': fl_hits, 'flavor_dlg': fl_dlg, 'hook_stars': h_stars, 'hook_score': hook_score, 'hook_payoffs': pay_n, 'hook_longest_par': longest_par, 'longest_para_hz': longest_hz}

def draft_redline_issues(lines: list[str], config: dict[str, Any], max_dialog_chars: int) -> list[str]:
    issues: list[str] = []
    body_items = [(i, l) for i, l in enumerate(lines, 1) if not (i == 1 and l.startswith('#')) and (not l.startswith('#'))]
    meta_hits = [i for i, l in body_items if _META_DISCOURSE_RE.search(l)]
    if meta_hits:
        issues.append(f'元话语 {len(meta_hits)} 处（段号 {meta_hits[:5]}）')
    banned = list(DEFAULT_DRAFT_BANNED_PHRASES) + [w for w in config.get('banned_phrases') or [] if w and w not in DEFAULT_DRAFT_BANNED_PHRASES]
    b_hits: list[str] = []
    for b in banned:
        c = sum((l.count(b) for _, l in body_items))
        if c:
            b_hits.append(f'{b}×{c}')
    if b_hits:
        issues.append(f'禁词命中：{'、'.join(b_hits[:10])}')
    ren_hits: list[str] = []
    for idx, l in body_items:
        for m in _REN_AI_RE.finditer(l):
            s = max(0, m.start() - 6)
            ren_hits.append(f'段{idx}:{l[s:m.end() + 4]}')
    if ren_hits:
        issues.append(f'AI“认”字表态腔 {len(ren_hits)} 处（改用点头/放话/张榜/具体动作）：{'；'.join(ren_hits[:4])}')
    if config.get('ban_latin_in_body', False):
        lat = re.findall('[A-Za-z]+', '\n'.join((l for _, l in body_items)))
        if lat:
            issues.append(f'拉丁字母 {len(lat)} 处（示例 {lat[:5]}）')
    sep_cnt = sum((1 for _, l in body_items if re.match('^\\s*[-—]{3,}\\s*$', l)))
    if sep_cnt:
        issues.append(f'异常分隔线 {sep_cnt} 处')
    long_sents: list[str] = []
    for idx, l in body_items:
        for m in re.finditer('“([^”]+)”', l):
            for s in re.split('[。！？!?]', m.group(1)):
                if len(s.strip()) > max_dialog_chars:
                    long_sents.append(f'段{idx}:{s.strip()[:24]}…({len(s.strip())}字)')
    if long_sents:
        issues.append(f'对话单句超{max_dialog_chars}字 {len(long_sents)} 句：{'；'.join(long_sents[:3])}')
    return issues

def _extract_explain_sentences(line_text: str) -> list[str]:
    """Contiguous sentence substrings of original line (no character insertion/deletion inside)."""
    out: list[str] = []
    for piece in re.split('(?<=[。！？!?])', line_text):
        q = piece.strip().strip('“”"')
        if len(q) >= 8 and '？' not in q and ('?' not in q):
            out.append(q)
    return out

def find_best_term_explanation(lines: list[str], term: str, aliases: list[str], first_p: int, max_lag: int, chapter: int) -> dict[str, Any] | None:
    full_text = '\n'.join(lines)
    max_lag = max(0, int(max_lag))
    p_hi = min(len(lines), first_p + max_lag)

    def collect(need_term_in_quote: bool) -> tuple[float, dict[str, Any]] | None:
        best: tuple[float, dict[str, Any]] | None = None
        for qpara in range(max(1, first_p), p_hi + 1):
            l = lines[qpara - 1]
            prange = [first_p] if qpara == first_p else [first_p, qpara]
            wtext = '\n'.join(lines[prange[0] - 1:prange[-1]])
            if term not in wtext and (not any((a in wtext for a in aliases))):
                continue
            for q in _extract_explain_sentences(l):
                has_term = term in q or any((a in q for a in aliases))
                if need_term_in_quote and (not has_term):
                    continue
                has_strong = bool(_STRONG_EXPLAIN_CUE_RE.search(q))
                has_weak = bool(TERM_EXPLAIN_CUE_RE.search(q))
                has_def_kw = any((w in q for w in ('分为', '包括', '档位', '初始资源', '普通序列', '核心序列', '通道', '循环')))
                if not (has_strong or has_weak or has_def_kw):
                    continue
                if not need_term_in_quote:
                    tail_chars = {c for c in term[-2:]} | {c for c in term[:2]}
                    overlap = sum((1 for c in set(q[:14]) if c in tail_chars))
                    if overlap == 0 or qpara <= first_p:
                        continue
                if quote_in_paragraphs(full_text, prange, q) is not True:
                    continue
                score = 0.0
                score += 100.0 if has_strong else 50.0 if has_weak else 35.0
                score -= (qpara - first_p) * 6.0
                score -= abs(len(q) - 30.0) * 0.25
                mode = 'inline' if qpara == first_p else 'same_scene' if qpara - first_p <= 3 else 'contextual'
                obj = {'mode': mode, 'chapter': chapter, 'paragraphs': prange, 'quote': q}
                if best is None or score > best[0]:
                    best = (score, obj)
        return best
    got = collect(True)
    if got is not None:
        return got[1]
    got2 = collect(False)
    return got2[1] if got2 else None

def auto_term_excludes(term: str, draft_lines: list[str], prior_lines: list[str], max_lag: int, chapter: int, aliases: list[str] | None=None) -> tuple[list[str], tuple[int, str] | None, dict[str, Any] | None]:
    """Auto find exclude_patterns skipping prior compound/heading false hits so draft first hit has explanation.

    Also handles a term appearing in the chapter heading itself (e.g. title 谁动了星门 contains 星门)
    by excluding that specific heading phrase, never hiding genuine standalone prior occurrences.
    """
    al = list(aliases or [])
    d_raw_hits: list[int] = []
    for idx, l in enumerate(draft_lines, 1):
        if term in l or any((a in l for a in al)):
            d_raw_hits.append(idx)
    if not d_raw_hits:
        return ([], None, None)

    def patterns_excluding(upto_draft_p: int) -> list[str]:
        freq: dict[str, int] = {}
        src_lines = list(prior_lines) + [draft_lines[i - 1] for i in d_raw_hits if i < upto_draft_p]
        needles = [term] + al
        for l in src_lines:
            for nd in needles:
                start_k = 0
                while True:
                    k = l.find(nd, start_k)
                    if k < 0:
                        break
                    for back in (1, 2, 3, 4):
                        s_idx = max(0, k - back)
                        frag = l[s_idx:k + len(nd)]
                        if s_idx < k and '一' <= l[s_idx] <= '龥':
                            freq[frag] = freq.get(frag, 0) + (8 - back if back >= 1 else 1)
                    start_k = k + len(nd)
        ranked = sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))
        return [k for k, _ in ranked[:10]]
    target_candidates: list[tuple[int, int, Any, int]] = []
    for target_p in d_raw_hits:
        e0 = find_best_term_explanation(draft_lines, term, al, target_p, max_lag, chapter)
        if e0 is None:
            continue
        is_heading = 1 if draft_lines[target_p - 1].startswith('#') else 0
        lag0 = e0['paragraphs'][-1] - target_p
        target_candidates.append((is_heading, lag0, target_p, e0))
    target_candidates.sort(key=lambda x: (x[0], x[1]))
    for _h, _lag, target_p, exp in target_candidates:
        if not any((term in l or any((a in l for a in al)) for l in prior_lines)) and d_raw_hits[0] == target_p:
            return ([], (target_p, term), exp)
        pats = patterns_excluding(target_p)
        cand_lists: list[list[str]] = []
        cand_lists.extend([[p] for p in pats])
        cand_lists.extend([list(c) for c in combinations(pats, 2)])
        cand_lists.extend([list(c) for c in combinations(pats[:6], 3)])
        cand_lists.sort(key=lambda lst: (len(lst), sum((len(x) for x in lst))))
        for excl_list in cand_lists[:220]:
            try:
                comp = [re.compile(re.escape(x)) for x in excl_list]
            except re.error:
                continue
            if find_first_in_lines(prior_lines, term, al, comp) is not None:
                continue
            hit = find_first_in_lines(draft_lines, term, al, comp)
            if hit is None or hit[0] != target_p:
                continue
            return (excl_list, hit, exp)
    return ([], None, None)

def auto_reader_definition(term: str, exp: dict[str, Any]) -> str:
    q = exp.get('quote', '')
    m = re.search(re.escape(term) + '就是([^。！？；\\"]+)', q)
    if m:
        return m.group(1).strip(' ，，“”')
    q = q.lstrip('而所以并且，。 ')
    if q.startswith(term) and len(q) > len(term) + 4:
        return q.rstrip('。！？')[:70]
    m2 = re.search(re.escape(term) + '(是[^。！？；]{4,50})', q)
    if m2:
        return m2.group(1).rstrip('，')
    return q.rstrip('。！？')[:60]
