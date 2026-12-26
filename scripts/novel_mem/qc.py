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
        qc_score -= 6
    elif dlg_ratio > 0.55:
        qc_score -= 8
    if ai_total > 3:
        qc_score -= min(30, (ai_total - 3) * 4)
    if long_ratio > 0.15:
        qc_score -= 10
    if per_payoff > 800:
        qc_score -= 4
    qc_score = max(0, min(100, qc_score))
    fl_hits: list[str] = []
    fl_hit_locs: list[str] = []
    from bisect import bisect_right
    para_entries: list[tuple[int, int]] = []
    _pos = 0
    _src_lines = lines[1:] if lines and lines[0].startswith('#') else lines
    _base_i = 2 if lines and lines[0].startswith('#') else 1
    for _oi, _ln in enumerate(_src_lines):
        para_entries.append((_pos, _base_i + _oi))
        _pos += len(_ln) + 2
    _starts = [x[0] for x in para_entries]
    fl_weight = 0
    for pat, kind, weight in _FLAVOR_RULES:
        matches = list(re.finditer(pat, body_text, re.M))
        for m in matches:
            fl_hits.append(f'{kind}:{m.group(0)[:24]}')
            _mi = m.start(2) if kind == '超长段落' and m.lastindex and m.lastindex >= 2 else m.start()
            _bi = max(0, bisect_right(_starts, _mi) - 1)
            _pidx = para_entries[_bi][1] if para_entries else 1
            fl_hit_locs.append(f'段{_pidx} {kind}:「{m.group(0).strip()[:30]}」')
        fl_weight += sum((weight for _ in matches))
    fl_dlg = 0
    for line in body_text.split('\n'):
        if any((re.search(dp, line, re.M) for dp in _FLAVOR_DLG_RULES)):
            fl_dlg += 1
    n_paras = max(1, len(paras))
    penalty = fl_weight + fl_dlg * 2
    flavor_score = round(max(0.0, min(100.0, 100 - penalty * 3)), 1)
    clean = re.sub('[#*>`_~\\-]{1,}', ' ', body_text)
    clean = re.sub('\\s+', ' ', clean).strip()
    htail = clean[-200:] if len(clean) > 200 else clean
    h_stars = 0
    for stars, kws in _HD_HOOK_TYPES:
        n_st = stars.count('★')
        if any((kw in htail for kw in kws)) and n_st > h_stars:
            h_stars = n_st
    pay_n = sum((clean.count(kw) for kw in _HD_PAYOFF_KEYWORDS))
    pay_tail = sum((htail.count(kw) for kw in _HD_PAYOFF_KEYWORDS))
    hp_paras = [p for p in re.split('\\n\\s*\\n', body_text) if p.strip()]

    def strip_len(s: str) -> int:
        return len(re.sub('\\s+', ' ', re.sub('[#*>`_~\\-]{1,}', ' ', s)).strip())
    longest_par = max((strip_len(p) for p in hp_paras), default=0)
    h_dialogs = len(re.findall('[“\\"][^”\\"]{1,60}[”\\"]', body_text))
    h_ai_cnt = sum((1 for p in _HD_AI_PATTERNS if re.search(p, clean)))
    hook_score = min(h_stars, 5) * 1.2 + min(pay_tail, 1) * 1.0 + (0.5 if longest_par <= 200 else 0.0) + (0.5 if h_dialogs >= 3 else 0.0) - 0.3 * h_ai_cnt
    hook_score = round(max(0.0, min(10.0, hook_score)), 1)
    longest_hz = max((_cn_count(l) for l in lines), default=0)
    return {'chars': body_cn, 'chars_with_title': all_cn, 'title_chars': all_cn - body_cn, 'dialog_ratio': round(dlg_ratio, 4), 'qc_score': qc_score, 'qc_ai_total': ai_total, 'qc_ai_hits': ai_hits, 'hook_end_signals': hook_types, 'long_para_ratio': round(long_ratio, 4), 'long_para_count': len(long_paras), 'flavor_score': flavor_score, 'flavor_penalty': penalty, 'flavor_hits': fl_hits, 'flavor_hit_locs': fl_hit_locs, 'flavor_dlg': fl_dlg, 'hook_stars': h_stars, 'hook_score': hook_score, 'hook_payoffs': pay_n, 'hook_tail_payoffs': pay_tail, 'hook_longest_par': longest_par, 'longest_para_hz': longest_hz}

_DIALOG_RULE_WORDS = ('积分', '种子位', '种子', '净胜', '直通', '序列', '排名', '适用边界', '模型', '胜率', '附加池', '名额', '资格')

def dialog_style_hints(lines: list[str], per_chapter_cap: int = 14) -> list[str]:
    """Non-blocking soft hints for robotic/AI-flavored dialogue (comma-chain parallelism, rule recital, stiff greeting)."""
    out: list[str] = []
    seen: set[tuple[int, str]] = set()

    def add(idx: int, kind: str, frag: str) -> None:
        key = (idx, kind)
        if key in seen:
            return
        seen.add(key)
        snip = frag if len(frag) <= 34 else frag[:32] + '…'
        out.append(f'段{idx}「{kind}」：“{snip}”')

    for idx, l in enumerate(lines, 1):
        if l.startswith('#'):
            continue
        for m in re.finditer('“([^”]+)”', l):
            qtext = m.group(1)
            if re.match('^(你好|您好)[。！]?', qtext) and len(qtext) > 14:
                add(idx, '客套开场+说明汇报，熟人交谈罕见', qtext)
            for sent in re.split('[。！？!?]', qtext):
                cs = [c.strip() for c in re.split('[，,；;]', sent) if c.strip()]
                if len(cs) >= 4 and all(len(c) <= 11 for c in cs):
                    add(idx, '四连逗号短分句排比链，切得过碎（合为自然句读，勿为压句号字数硬切）', sent)
                    break
                if len(cs) == 3:
                    ls = [len(re.findall('[\\u4e00-\\u9fff]', c)) for c in cs]
                    if all(4 <= n <= 9 for n in ls) and max(ls) - min(ls) <= 3 and (max(ls) - min(ls) <= 2 or re.search('[一二三四五六七八九十两0-9]', cs[0])):
                        add(idx, '三连等长分句，句式过工整', sent)
                        break
            hits = sorted({w for w in _DIALOG_RULE_WORDS if w in qtext})
            if len(hits) >= 2 and '？' not in qtext and not any(k in l for k in ('扩音器', '哨声', '裁判', '秩序册')):
                add(idx, '单句塞入多项赛制数据词（' + '/'.join(hits[:3]) + '），像替旁白念说明书', qtext)
        if any(k in l for k in ('从善如流', '不置可否地', '意味深长地')):
            add(idx, '提示语AI套话', '从善如流/不置可否/意味深长')
    if len(out) > per_chapter_cap:
        extra = len(out) - per_chapter_cap
        out = out[:per_chapter_cap] + [f'…另有 {extra} 条对白提示省略（先改已列项）']
    return out

def draft_redline_issues(lines: list[str], config: dict[str, Any], max_dialog_chars: int) -> list[str]:
    issues: list[str] = []
    body_items = [(i, l) for i, l in enumerate(lines, 1) if not (i == 1 and l.startswith('#')) and (not l.startswith('#'))]
    meta_det = [(i, m.group(0)) for i, l in body_items for m in [_META_DISCOURSE_RE.search(l)] if m]
    meta_paras = sorted({i for i, _ in meta_det})
    if meta_paras:
        prev = '、'.join(f'段{i}「{w}」' for i, w in meta_det[:6])
        issues.append(f'元话语 {len(meta_det)} 处（{prev}）')
    banned = list(DEFAULT_DRAFT_BANNED_PHRASES) + [w for w in config.get('banned_phrases') or [] if w and w not in DEFAULT_DRAFT_BANNED_PHRASES]
    b_hits: list[str] = []
    for b in banned:
        ps = [i for i, l in body_items if b in l]
        c = sum((l.count(b) for _, l in body_items))
        if c:
            ps_s = ','.join(str(x) for x in ps[:4]) + ('…' if len(ps) > 4 else '')
            b_hits.append(f'{b}×{c}[段{ps_s}]')
    if b_hits:
        issues.append(f'禁词命中：{'、'.join(b_hits[:10])}')
    ren_hits: list[str] = []
    for idx, l in body_items:
        for m in _REN_AI_RE.finditer(l):
            s = max(0, m.start() - 6)
            ren_hits.append(f'段{idx}:{l[s:m.end() + 4]}')
    if ren_hits:
        issues.append(f'AI“认”字表态腔 {len(ren_hits)} 处（改用点头/放话/张榜/具体动作）：{'；'.join(ren_hits[:8])}')
    lat_items = [f'段{idx}:{m.group(0)}' for idx, l in body_items for m in re.finditer('[A-Za-z]+', l)] if config.get('ban_latin_in_body', False) else []
    if lat_items:
        issues.append(f'拉丁字母 {len(lat_items)} 处（{'、'.join(lat_items[:10])}）')
    sep_ps = [idx for idx, l in body_items if re.match('^\\s*[-—]{3,}\\s*$', l)]
    if sep_ps:
        issues.append(f'异常分隔线 {len(sep_ps)} 处（段号 {sep_ps[:10]}）')
    long_sents: list[str] = []
    for idx, l in body_items:
        for m in re.finditer('“([^”]+)”', l):
            for s in re.split('[。！？!?]', m.group(1)):
                st = s.strip()
                if len(st) > max_dialog_chars:
                    snip = st if len(st) <= 64 else st[:58] + '…'
                    long_sents.append(f'段{idx}「{snip}」({len(st)}字)')
    if long_sents:
        issues.append(f'对话单句超{max_dialog_chars}字 {len(long_sents)} 句（前8句，全量见下方定位清单）：{'；'.join(long_sents[:8])}')
    return issues


def draft_fix_items(lines: list[str], config: dict[str, Any], max_dialog_chars: int, metrics: dict[str, Any], per_chapter_cap: int = 45) -> list[str]:
    """Exhaustive compact per-location items (段号 + 精确原文片段) so model can Edit without re-reading draft."""
    out: list[str] = []
    body_items = [(i, l) for i, l in enumerate(lines, 1) if not (i == 1 and l.startswith('#')) and (not l.startswith('#'))]
    for idx, l in body_items:
        for m in _META_DISCOURSE_RE.finditer(l):
            out.append(f'段{idx} 元话语「{m.group(0)}」')
    banned = list(DEFAULT_DRAFT_BANNED_PHRASES) + [w for w in config.get('banned_phrases') or [] if w and w not in DEFAULT_DRAFT_BANNED_PHRASES]
    for idx, l in body_items:
        for b in banned:
            c = l.count(b)
            if c:
                out.append(f'段{idx} 禁词「{b}」' + (f'×{c}' if c > 1 else ''))
    for idx, l in body_items:
        for m in _REN_AI_RE.finditer(l):
            s = max(0, m.start() - 6)
            out.append(f'段{idx} “认”字腔「{l[s:m.end() + 4]}」')
    if config.get('ban_latin_in_body', False):
        for idx, l in body_items:
            for m in re.finditer('[A-Za-z]+', l):
                out.append(f'段{idx} 拉丁字母「{m.group(0)}」')
    for idx, l in body_items:
        if re.match('^\\s*[-—]{3,}\\s*$', l):
            out.append(f'段{idx} 异常分隔线')
    for idx, l in body_items:
        for m in re.finditer('“([^”]+)”', l):
            for s in re.split('[。！？!?]', m.group(1)):
                st = s.strip()
                if len(st) > max_dialog_chars:
                    snip = st if len(st) <= 78 else st[:72] + '…'
                    out.append(f'段{idx} 超{max_dialog_chars}字对话：“{snip}”（{len(st)}字）')
    for loc in metrics.get('flavor_hit_locs') or []:
        out.append('去味 ' + loc)
    if len(out) > per_chapter_cap:
        extra = len(out) - per_chapter_cap
        out = out[:per_chapter_cap] + [f'…本章另有 {extra} 条同类定位项省略（先改上方已列项再复检一次）']
    return out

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
