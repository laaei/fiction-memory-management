from __future__ import annotations

from statistics import median
import re
from typing import Any

from .deslop import _cn_count, _locs_for_hits, _overlaps, _pat_hits, _snip, mask_quotes

# 47 个口语/逻辑连接词：密度过低配合长段纯动作参数摆拍，是“抽干内心的剧本报幕体”典型指纹。
_CONN_RE = re.compile(
    r'但是|可是|不过|虽然|因为|所以|偏偏|干脆|其实|毕竟|竟然|居然|好在|幸好|倒也|哪知道|省得|免得|结果|'
    r'反正|关键是|要不然|怪不得|难怪|只是|倒是|反倒|反而|索性|压根|谁知|谁料|原本|本来|终究|总归|哪怕|'
    r'就算|只好|只得|愣是|硬是|却|才|便|正要|已经'
)
# 否定纠偏翻转家族：合并 不是A是B / 是A不是B / 不靠A而B / 没X只Y 等换马甲句式，统计去重后不重叠命中。
_NEG_FLIP_FAMILY_RE = re.compile(
    r'不是[^。！？\n]{1,28}[，。；]\s*(?:而)?是|'
    r'是[^。！？\n]{1,20}[，,]\s*不是[^。！？\n]{1,20}|'
    r'不(?:靠|拼|带|是|拿|用|看|打|求|管|争|光|止)[^。！？\n]{1,22}[，,]\s*(?:是|而|全|只|专|靠|要|却|反)|'
    r'(?:没|没有|不带|不碰)[^。！？\n]{1,18}[，,]\s*(?:只|全|就|却|反|而是)'
)
_DRAMATIC_RE = re.compile(r'死寂|轰然|骤然|猛地|瞬间|齐刷刷|硬生生|当场|顿时|刹那|霎时')


def _narr_exclaim_review(body_items: list[tuple[int, str]], config: dict[str, Any], wl_map: dict[int, list[tuple[int, int]]], nar_hz: int) -> tuple[dict[str, Any] | None, int, float, int]:
    count = 0
    skipped = 0
    per_line: list[tuple[int, int, str]] = []
    for idx, line in body_items:
        masked = mask_quotes(line)
        n_line = 0
        for m in re.finditer(r'[！!]', masked):
            if _overlaps(m.start(), m.end(), wl_map.get(idx, [])):
                skipped += 1
                continue
            n_line += 1
        count += n_line
        if n_line:
            per_line.append((idx, n_line, line))
    per_k = round(count * 1000.0 / nar_hz, 2)
    min_n = int(config.get('deslop_narr_exclaim_min_count', 8))
    min_k = float(config.get('deslop_narr_exclaim_per_k', 2.5))
    rev = None
    if min_n > 0 and count >= min_n and per_k >= min_k:
        per_line.sort(key=lambda x: (-x[1], x[0]))
        locs = [f'段{i}（旁白{n}个感叹号）「{_snip(l, 30)}」' for i, n, l in per_line[:5]]
        rev = {'rule_id': 'narrative-exclaim-tic', 'count': count, 'locs': locs, 'extra': f'旁白感叹号 {count} 个、{per_k}/千字（线 ≥{min_n} 且 ≥{min_k}/千字）'}
    return rev, count, per_k, skipped


def _dry_narration_review(body_items: list[tuple[int, str]], config: dict[str, Any], nar_text: str, nar_hz: int) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    pure = [l for _, l in body_items if not re.search(r'[“”「」]', l)]
    pure_lens = [len(re.sub(r'\s+', '', l)) for l in pure if l.strip()]
    pure_med = float(median(pure_lens)) if pure_lens else 0.0
    conn_k = round(len(_CONN_RE.findall(nar_text)) * 1000.0 / nar_hz, 2)
    de_k = round(nar_text.count('的') * 1000.0 / nar_hz, 2)
    st = {'dry_pure_para_median': round(pure_med, 1), 'dry_pure_para_distinct': len(set(pure)), 'conn_per_k': conn_k, 'de_per_k': de_k}
    max_ck = float(config.get('deslop_dry_conn_per_k', 7.5))
    max_dk = float(config.get('deslop_dry_de_per_k', 25.0))
    rev = None
    if config.get('deslop_dry_narration_enabled', True):
        if nar_hz >= 800 and st['dry_pure_para_distinct'] >= 8 and pure_med >= 28 and conn_k <= max_ck and de_k <= max_dk:
            longest = sorted(((len(re.sub(r'\s+', '', l)), i, l) for i, l in body_items if not re.search(r'[“”「」]', l)), reverse=True)[:4]
            locs = [f'段{i}（无引号纯叙述{ln}字）「{_snip(l, 28)}」' for ln, i, l in sorted(longest, key=lambda x: x[1])]
            rev = {
                'rule_id': 'dry-narration-tic',
                'count': st['dry_pure_para_distinct'],
                'locs': locs,
                'extra': f'旁白{int(nar_hz)}汉字，纯叙述段中位{st["dry_pure_para_median"]}字，连接词{conn_k}/千字、的{de_k}/千字（线：中位≥28、连接词≤{max_ck}、的≤{max_dk}）',
            }
    return rev, st


def _not_is_family_review(body_items: list[tuple[int, str]], config: dict[str, Any], wl_map: dict[int, list[tuple[int, int]]]) -> tuple[dict[str, Any] | None, int, int]:
    hits: list[tuple[int, str]] = []
    skipped = 0
    for idx, line in body_items:
        masked = mask_quotes(line)
        for m in _NEG_FLIP_FAMILY_RE.finditer(masked):
            if _overlaps(m.start(), m.end(), wl_map.get(idx, [])):
                skipped += 1
                continue
            hits.append((idx, line[m.start():m.end()].strip()))
    min_n = int(config.get('deslop_not_is_review_min', 3))
    rev = None
    if min_n > 0 and len(hits) >= min_n:
        rev = {'rule_id': 'not-is-family-tic', 'count': len(hits), 'locs': _locs_for_hits(hits, '否定纠偏翻转'), 'extra': f'合并否定翻转家族共 {len(hits)} 处（线 ≥{min_n}）'}
    return rev, len(hits), skipped


def prose_review_candidates(body_items: list[tuple[int, str]], config: dict[str, Any], wl_map: dict[int, list[tuple[int, int]]]) -> tuple[list[dict[str, Any]], list[str], int, dict[str, Any]]:
    """Chapter-level prose-fingerprint rules calibrated on real AI-flavored chapters (not surface leftovers)."""
    nar_text = '\n'.join(mask_quotes(l) for _, l in body_items)
    nar_hz = max(1, _cn_count(nar_text))
    reviews: list[dict[str, Any]] = []
    soft: list[str] = []
    stats: dict[str, Any] = {}
    sk_total = 0

    ex_rev, ex_n, ex_k, sk = _narr_exclaim_review(body_items, config, wl_map, nar_hz)
    sk_total += sk
    stats.update({'narr_exclaim_count': ex_n, 'narr_exclaim_per_k': ex_k})
    if ex_rev:
        reviews.append(ex_rev)

    dry_rev, dry_st = _dry_narration_review(body_items, config, nar_text, nar_hz)
    stats.update(dry_st)
    if dry_rev:
        reviews.append(dry_rev)

    ni_rev, ni_n, sk = _not_is_family_review(body_items, config, wl_map)
    sk_total += sk
    stats['not_is_family_count'] = ni_n
    if ni_rev:
        reviews.append(ni_rev)

    d_hits, sk = _pat_hits(body_items, _DRAMATIC_RE, wl_map)
    sk_total += sk
    d_k = round(len(d_hits) * 1000.0 / nar_hz, 2)
    stats['dramatic_adverb_per_k'] = d_k
    if len(d_hits) >= 6 and d_k >= 2.0:
        first = '、'.join(f'段{i}「{_snip(f, 20)}」' for i, f in d_hits[:3])
        soft.append(f'去味软提示[dramatic-adverb-tic] 戏剧副词扎堆（{len(d_hits)}处、{d_k}/千字）：{first}；死寂/轰然/骤然/猛地/瞬间连用会显刻意，删一半换具体物理变化')

    return reviews, soft, sk_total, stats
