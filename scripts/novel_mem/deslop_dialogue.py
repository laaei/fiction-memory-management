from __future__ import annotations

import re
from typing import Any

from .deslop import _cn_count, _overlaps, _snip

_Q_SPAN_RE = re.compile(r'“[^”]+”|「[^」]+」')
_ESSAY_CONN_RE = re.compile(r'然而|此外|因此|与此同时|总而言之|不仅如此|事实上|毫无疑问|显而易见|换句话说|综上所述')
_EXPLAIN_FEEL_RE = re.compile(r'我(?:真的|其实)?(?:很|非常|十分|特别)?(?:生气|难过|伤心|害怕|失望|开心|感动|愤怒|痛苦|内疚|嫉妒)[，,]\s*因为')
_AI_FILLER_RE = re.compile(r'你知道吗[？?，,]|相信我[，,。！!]|听着[，,！!]|我向你保证|我答应你[，,。]')


def _outside_cn_and_sandwich(line: str, spans: list[re.Match[str]]) -> tuple[int, bool]:
    """Non-quote Chinese char count and whether adjacent quotes are bridged by >=3 Chinese chars."""
    out_cn = 0
    prev_end = 0
    sandwich = False
    for m in spans:
        out_cn += _cn_count(line[prev_end:m.start()])
        prev_end = m.end()
    out_cn += _cn_count(line[prev_end:])
    for a, b in zip(spans, spans[1:]):
        if _cn_count(line[a.end():b.start()]) >= 3:
            sandwich = True
            break
    return out_cn, sandwich


def _structure_review(body_items: list[tuple[int, str]], config: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    n_para = tagged = sandwich = 0
    tagged_ex: list[tuple[int, str]] = []
    sand_idx: set[int] = set()
    for idx, line in body_items:
        spans = list(_Q_SPAN_RE.finditer(line))
        if not spans:
            continue
        n_para += 1
        out_cn, is_sand = _outside_cn_and_sandwich(line, spans)
        if out_cn >= 4:
            tagged += 1
            tagged_ex.append((idx, f'段{idx}「{_snip(line, 38)}」'))
        if is_sand:
            sandwich += 1
            sand_idx.add(idx)
    tag_ratio = tagged / max(1, n_para)
    sand_ratio = sandwich / max(1, n_para)
    stats = {
        'dialogue_para_count': n_para,
        'dialogue_tagged_ratio': round(tag_ratio, 3),
        'dialogue_sandwich_ratio': round(sand_ratio, 3),
    }
    rev = None
    min_p = int(config.get('deslop_dialogue_tag_min_paras', 20))
    min_tr = float(config.get('deslop_dialogue_tag_min_ratio', 0.88))
    min_sr = float(config.get('deslop_dialogue_sandwich_min_ratio', 0.25))
    if min_p > 0 and n_para >= min_p and tag_ratio >= min_tr and sand_ratio >= min_sr:
        sandwich_locs = [f'段{i}（夹心插动作）「{_snip(l, 36)}」' for i, l in body_items if i in sand_idx][:3]
        seen = {int(x[1:].split('（')[0]) for x in sandwich_locs}
        locs = sandwich_locs + [s for i, s in tagged_ex if i not in seen][:5 - len(sandwich_locs)]
        rev = {
            'rule_id': 'dialogue-tag-pingpong',
            'count': tagged,
            'locs': locs[:5],
            'extra': f'对白段 {n_para} 个，挂提示语/动作 {tagged}（{round(tag_ratio * 100, 1)}%）、夹心动作 {sandwich}（{round(sand_ratio * 100, 1)}%）（线：对白段≥{min_p} 且提示语占比≥{min_tr:.2f}、夹心占比≥{min_sr:.2f}）',
        }
    return rev, stats


def _written_tic_soft(body_items: list[tuple[int, str]], config: dict[str, Any], wl_map: dict[int, list[tuple[int, int]]]) -> tuple[list[str], int, int]:
    w_hits: list[tuple[int, str, str]] = []
    fillers: list[tuple[int, str, str]] = []
    skipped = 0
    for idx, line in body_items:
        for qm in _Q_SPAN_RE.finditer(line):
            qtext = qm.group(0)
            base = qm.start()
            for label, regex in [('台词公文连接词', _ESSAY_CONN_RE), ('台词自我心理解说', _EXPLAIN_FEEL_RE), ('台词翻译腔垫话', _AI_FILLER_RE)]:
                for m in regex.finditer(qtext):
                    s, e = base + m.start(), base + m.end()
                    if _overlaps(s, e, wl_map.get(idx, [])):
                        skipped += 1
                        continue
                    item = (idx, label, m.group(0))
                    if label == '台词翻译腔垫话':
                        fillers.append(item)
                    else:
                        w_hits.append(item)
    min_fill = int(config.get('deslop_dialogue_filler_min', 3))
    if len(fillers) >= max(1, min_fill):
        w_hits.extend(fillers[:2])
    out: list[str] = []
    for idx, label, frag in w_hits[:3]:
        out.append(f'段{idx} 去味软提示[dialogue-written-tic] {label}「{frag}」：台词尽量说具体事实、说反话或直接顶回去，少用书面连接词和“我很生气因为…”式情绪自解')
    return out, skipped, len(w_hits)


def dialogue_review_candidates(body_items: list[tuple[int, str]], config: dict[str, Any], wl_map: dict[int, list[tuple[int, int]]]) -> tuple[list[dict[str, Any]], list[str], int, dict[str, Any]]:
    """Dialogue-specific review and soft hints calibrated on canon drift chapters vs published human chapters."""
    reviews: list[dict[str, Any]] = []
    soft: list[str] = []
    rev, stats = _structure_review(body_items, config)
    if rev:
        reviews.append(rev)
    w_soft, sk, w_n = _written_tic_soft(body_items, config, wl_map)
    soft.extend(w_soft)
    stats['dialogue_written_tic_count'] = w_n
    return reviews, soft, sk, stats
