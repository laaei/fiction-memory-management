from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
from typing import Any

HARD_RULE_LABELS = {
    'bold-leak': '正文泄漏 Markdown 粗体标记',
    'truncation': '章末疑似截断（末行无收尾标点）',
    'repetition-loop': '引号外同一叙述长句高频复读',
    'line-repeat': '相邻正文行整行复读',
    'placeholder': '正文残留占位符',
    'ai-self-meta': '引号外残留 AI 自指或拒写元话语',
}

REVIEW_RULES = {
    'trailer-ending': ('章末预告式收尾旁白', '删掉预告口号，把末钩落到当场动作、威胁、选择或具体新信息上'),
    'em-dash-overuse': ('旁白破折号密集', '破折号被当万能解释连接词；拆成正常句读、句号或删掉重复解释'),
    'dialectic-hedging-tic': ('公文辩证腔密集', '与其说/一方面/换言之等议论套式扎堆；落回人物当下判断与动作'),
    'calm-simile-tic': ('平静比喻套句密集', '平静得好像/平淡得像是连用；最多留一处有效比喻，其余直写状态'),
    'micro-action-tic': ('微动作套尾密集', '了一口气/了一下/了一眼等套尾高频堆叠；删冗余或换成具体动作结果'),
    'narrative-exclaim-tic': ('旁白感叹号刷屏', '旁白感叹号被当章末打卡与节拍器；删旁白里的硬喊感叹，情绪落回具体动作、后果或人物台词'),
    'dry-narration-tic': ('抽干内心的干硬报幕体', '纯外部动作与身体参数摆拍、口语连接与内心盘算被抽空；补回限知人物当下真实反应、盘算与口语连接词，删同质部位报菜名'),
    'not-is-family-tic': ('否定纠偏翻转句式密集', '不是A是B/不靠A而B/没X只Y等换壳翻转反复出现；直说判断，删去多余否定壳子'),
    'dialogue-tag-pingpong': ('对白提示语乒乓与夹心套句', '多数对白段都挂动作/语气提示语或同段夹心插动作；能分清说话人的回合改裸对白，允许答非所问、打断或动作代沉默，删掉对白已体现态度后的重复动作标签'),
}
REVIEW_RULE_IDS = frozenset(REVIEW_RULES)
HARD_RULE_IDS = frozenset(HARD_RULE_LABELS)

_PLACEHOLDER_RE = re.compile(r'TODO|FIXME|TBD|待补正文|正文待补|此处省略[0-9零一二三四五六七八九十]*字|待补后续')
_AI_SELF_META_RE = re.compile(r'作为(?:AI|人工智能|大语言模型|语言模型)|我无法(?:继续|完成|创作)|抱歉[，,]我不能|以下是(?:我为您|为您创作)|希望(?:以上|这段)内容(?:能)?(?:帮到|满足)')
_TERMINAL_RE = re.compile(r'[。！？!?…—”’」』）)】]$')
_TRAILER_RE = re.compile(r'没人知道(?!怎么|哪|谁|啥|什么|的(?!是))|谁也不知道(?!怎么|哪|谁|啥|什么|的(?!是))|[他她它]们?不知道的是|殊不知|才刚刚开(?:始|头)|(?<!正式)拉开序幕|命运的齿轮|这一夜注定|新的(?:人生|篇章|时代)(?:才刚刚|刚刚)(?:开始|拉开帷幕)|留给[^。！？\n]{1,12}(?:准备|反应|喘息|调整|休整|恢复|考虑|犹豫)的时间|(?:准备)?时间[^。！？\n]{0,5}(?:已经)?不多了|已经[^。！？\n]{0,8}(?:逼|压|找|追|赶|杀|扑)上?来了')
_DIALECTIC_RE = re.compile(r'与其说[^。！？\n]{1,30}不如说|一方面[^。！？\n]{1,40}另一方面|换言之|某种程度上|不可否认的是')
_CALM_SIMILE_RE = re.compile(r'(?<!湖面)(?<!海面)(?<!水面)(?:平静|平淡)(?:得|的)?(?:好像|像是|仿佛)')
_MICRO_RE = re.compile(r'了(?:一|两|几|半)?(?:口气|下|阵|圈|道|声|眼)')
_VOICE_RE = re.compile(r'(?:声音|嗓音|语调|语气)(?:(?:并)?不[大高响亮]|很淡)[^。！？!?\n]{0,16}[却但偏]')
_NEG_PARADE_RE = re.compile(r'没有[^，。！？\n]{1,12}[，,]\s*没有[^，。！？\n]{1,12}[，,]')
_REV_NOT_IS_RE = re.compile(r'是[^，。！？\n]{1,18}[，,]\s*不是[^，。！？\n]{1,18}')
_NOT_IS_RE = re.compile(r'(?:不是|并非)[^。！？，,\n]{2,20}[，,]\s*是(?!因为|为了|说|在|有|就|才|不|非)[^。！？\n]{2,20}')
_ACK_RE = re.compile(r'^(?:第?(\d+)章?[:：])?([a-zA-Z0-9_-]+)[:：]\s*(.+)$', re.S)
_QUOTE_SPAN_RE = re.compile(r'“[^”]*(?:”|$)|「[^」]*(?:」|$)|"[^"\n]*"')


def mask_quotes(text: str) -> str:
    """Replace quoted dialogue spans with spaces of equal length so offsets stay aligned."""
    return _QUOTE_SPAN_RE.sub(lambda m: ' ' * len(m.group(0)), text)


def _body_items(lines: list[str]) -> list[tuple[int, str]]:
    return [(i, l) for i, l in enumerate(lines, 1) if l.strip() and not l.lstrip().startswith('#')]


def _cn_only(text: str) -> str:
    return ''.join(re.findall(r'[\u4e00-\u9fff]', text))


def _cn_count(text: str) -> int:
    return len(re.findall(r'[\u4e00-\u9fa5]', text))


def _alnum_only(text: str) -> str:
    return ''.join(ch for ch in text if ch.isalnum())


def _snip(text: str, limit: int = 32) -> str:
    text = re.sub(r'\s+', ' ', text).strip()
    return text if len(text) <= limit else text[:limit - 1] + '…'


def load_whitelist(root: Path | None, config: dict[str, Any]) -> list[str]:
    """Read literal fragments from .deslop-whitelist (one per line, # comment lines, >=2 chars, never regex)."""
    if root is None:
        return []
    rel = str(config.get('deslop_whitelist_file') or '.deslop-whitelist')
    path = Path(root) / rel
    if not path.is_file():
        return []
    out: list[str] = []
    for raw in path.read_text(encoding='utf-8').splitlines():
        item = raw.strip()
        if item and not item.startswith('#') and len(item) >= 2 and item not in out:
            out.append(item)
    return out


def _exempt_spans(line: str, whitelist: list[str]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for w in whitelist:
        pos = line.find(w)
        while pos >= 0:
            spans.append((pos, pos + len(w)))
            pos = line.find(w, pos + max(1, len(w)))
    return sorted(spans)


def _overlaps(s: int, e: int, spans: list[tuple[int, int]]) -> bool:
    return any(s < b and e > a for a, b in spans)


def _pat_hits(body_items: list[tuple[int, str]], regex: re.Pattern[str], wl_map: dict[int, list[tuple[int, int]]]) -> tuple[list[tuple[int, str]], int]:
    hits: list[tuple[int, str]] = []
    skipped = 0
    for idx, line in body_items:
        masked = mask_quotes(line)
        for m in regex.finditer(masked):
            if _overlaps(m.start(), m.end(), wl_map.get(idx, [])):
                skipped += 1
                continue
            frag = line[m.start():m.end()].strip()
            hits.append((idx, frag))
    return hits, skipped


def parse_acks(raw_acks: list[str] | None) -> dict[tuple[int | None, str], str]:
    """Parse --ack items: 'rule-id:理由' or '章号:rule-id:理由' (also accepts 第N章:). Reason must be >=2 chars."""
    out: dict[tuple[int | None, str], str] = {}
    for raw in raw_acks or []:
        m = _ACK_RE.match(str(raw).strip())
        if not m:
            raise ValueError(f'无效 --ack「{raw}」，格式应为 rule-id:理由（或 章号:rule-id:理由），理由不少于 2 字')
        ch_s, rid, reason = m.group(1), m.group(2), m.group(3).strip()
        if rid not in REVIEW_RULE_IDS:
            raise ValueError(f'--ack 规则 ID「{rid}」不是可放行复核项（可选：{"、".join(sorted(REVIEW_RULE_IDS))}）；退化硬伤不可 ack')
        if len(reason) < 2:
            raise ValueError(f'--ack {rid} 必须给不少于 2 字的具体理由')
        key = (int(ch_s) if ch_s else None, rid)
        if key in out:
            raise ValueError(f'--ack 重复指定同一规则范围：{raw}')
        out[key] = reason
    return out


def format_ack_key(key: tuple[int | None, str]) -> str:
    ch, rid = key
    return f'{rid}' if ch is None else f'第{ch}章:{rid}'


def _hard_findings(body_items: list[tuple[int, str]]) -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    prev_norm = ''
    sent_seen: dict[str, list[int]] = {}
    sent_sample: dict[str, str] = {}
    for idx, line in body_items:
        if '**' in line:
            out.append(('bold-leak', idx, _snip(line)))
        masked = mask_quotes(line)
        pm = _PLACEHOLDER_RE.search(masked)
        if pm:
            out.append(('placeholder', idx, _snip(line[max(0, pm.start() - 8):pm.end() + 12])))
        am = _AI_SELF_META_RE.search(masked)
        if am:
            out.append(('ai-self-meta', idx, _snip(line[max(0, am.start() - 6):am.end() + 16])))
        norm = _alnum_only(line)
        if len(_cn_only(line)) >= 8 and norm == prev_norm:
            out.append(('line-repeat', idx, _snip(line)))
        prev_norm = norm
        for sent in re.split(r'[。！？!?]', masked):
            if sent.rstrip().endswith(('：', ':')):
                continue
            key = _alnum_only(sent)
            if len(_cn_only(sent)) >= 12:
                sent_seen.setdefault(key, []).append(idx)
                sent_sample.setdefault(key, sent)
    for key, idxs in sent_seen.items():
        if len(idxs) >= 3:
            out.append(('repetition-loop', idxs[0], f'同一叙述句重复{len(idxs)}次（首见段{idxs[0]}）：{_snip(sent_sample[key], 36)}'))
    return out


def _hard_issues_from(findings: list[tuple[str, int, str]]) -> list[str]:
    grouped: dict[str, list[tuple[int, str]]] = {}
    for rid, idx, detail in findings:
        grouped.setdefault(rid, []).append((idx, detail))
    out: list[str] = []
    for rid, rows in grouped.items():
        label = HARD_RULE_LABELS[rid]
        locs = '、'.join(f'段{i}' for i, _ in rows[:8])
        sample = '；'.join(d for _, d in rows[:2])
        out.append(f'去味硬伤[{rid}] {label} {len(rows)} 处（{locs}）：{sample}')
    return out


def _tail_idxs(body_items: list[tuple[int, str]], budget: int = 350) -> set[int]:
    total = 0
    keep: set[int] = set()
    for idx, line in reversed(body_items):
        keep.add(idx)
        total += len(re.sub(r'\s+', '', mask_quotes(line)))
        if total >= budget:
            break
    return keep


def _locs_for_hits(hits: list[tuple[int, str]], label: str, cap: int = 5) -> list[str]:
    locs = [f'段{i} {label}「{_snip(frag, 28)}」' for i, frag in hits[:cap]]
    if len(hits) > cap:
        rest = sorted({i for i, _ in hits[cap:]})
        locs.append(f'其余段号：{"、".join(str(x) for x in rest[:12])}')
    return locs


def _review_candidates(body_items: list[tuple[int, str]], config: dict[str, Any], wl_map: dict[int, list[tuple[int, int]]], stats: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str], int]:
    reviews: list[dict[str, Any]] = []
    extra_soft: list[str] = []
    skipped_total = 0
    tail = _tail_idxs(body_items)
    tr_hits, sk = _pat_hits([(i, l) for i, l in body_items if i in tail], _TRAILER_RE, wl_map)
    skipped_total += sk
    if tr_hits:
        reviews.append({'rule_id': 'trailer-ending', 'count': len(tr_hits), 'locs': _locs_for_hits(tr_hits, '预告式收尾'), 'extra': '文末约350字窗口'})

    masked_dash_lines: list[tuple[int, int, str]] = []
    dash_total = 0
    for idx, line in body_items:
        masked = mask_quotes(line)
        ds = [m.start() for m in re.finditer('——', masked) if not _overlaps(m.start(), m.end(), wl_map.get(idx, []))]
        dash_total += masked.count('——') - len(ds)
        if ds:
            masked_dash_lines.append((idx, len(ds), line))
    dash_count = sum(n for _, n, _ in masked_dash_lines)
    dash_hz = _cn_count(''.join(mask_quotes(l) for _, l in body_items)) or 1
    dash_per_k = round(dash_count * 1000.0 / dash_hz, 2)
    min_dc = int(config.get('deslop_dash_min_count', 8))
    min_dk = float(config.get('deslop_dash_min_per_k', 3.0))
    stats.update({'dash_count': dash_count, 'dash_per_k': dash_per_k})
    skipped_total += dash_total
    if dash_count >= min_dc and dash_per_k >= min_dk:
        locs = [f'段{i}（{n}处破折号）「{_snip(l, 30)}」' for i, n, l in masked_dash_lines[:5]]
        reviews.append({'rule_id': 'em-dash-overuse', 'count': dash_count, 'locs': locs, 'extra': f'旁白 {dash_count} 处、{dash_per_k}/千字（线 ≥{min_dc} 且 ≥{min_dk}/千字）'})

    for rid, regex, min_n, label in [
        ('dialectic-hedging-tic', _DIALECTIC_RE, 2, '辩证公文腔'),
        ('calm-simile-tic', _CALM_SIMILE_RE, 2, '平静比喻套句'),
    ]:
        hits, sk = _pat_hits(body_items, regex, wl_map)
        skipped_total += sk
        if len(hits) >= min_n:
            reviews.append({'rule_id': rid, 'count': len(hits), 'locs': _locs_for_hits(hits, label), 'extra': f'共 {len(hits)} 处（≥{min_n} 处复核）'})
        elif hits:
            extra_soft.append(f'段{hits[0][0]} 去味软提示[{rid}] {label}「{_snip(hits[0][1], 28)}」单次可留，别连用成套式')

    m_hits, sk = _pat_hits(body_items, _MICRO_RE, wl_map)
    skipped_total += sk
    m_per_k = round(len(m_hits) * 1000.0 / dash_hz, 2)
    stats['micro_action_per_k'] = m_per_k
    if len(m_hits) >= 5 and m_per_k >= 6.0:
        reviews.append({'rule_id': 'micro-action-tic', 'count': len(m_hits), 'locs': _locs_for_hits(m_hits, '微动作套尾'), 'extra': f'{len(m_hits)} 处、{m_per_k}/千字（线 ≥5 且 ≥6.0/千字）'})

    from .deslop_prose import prose_review_candidates
    p_rev, p_soft, p_sk, p_stats = prose_review_candidates(body_items, config, wl_map)
    reviews.extend(p_rev)
    extra_soft.extend(p_soft)
    skipped_total += p_sk
    stats.update(p_stats)
    from .deslop_dialogue import dialogue_review_candidates
    d_rev, d_soft, d_sk, d_stats = dialogue_review_candidates(body_items, config, wl_map)
    reviews.extend(d_rev)
    extra_soft.extend(d_soft)
    skipped_total += d_sk
    stats.update(d_stats)
    return reviews, extra_soft, skipped_total


def _common_runs(a: str, b: str, k: int) -> list[tuple[int, str]]:
    idx: dict[str, list[int]] = {}
    for j in range(max(0, len(b) - k + 1)):
        g = b[j:j + k]
        bucket = idx.setdefault(g, [])
        if len(bucket) < 8:
            bucket.append(j)
    found: list[tuple[int, str]] = []
    seen_diag: set[int] = set()
    for i in range(max(0, len(a) - k + 1)):
        for j in idx.get(a[i:i + k], []):
            d = i - j
            if d in seen_diag:
                continue
            seen_diag.add(d)
            end = k
            while i + end < len(a) and j + end < len(b) and a[i + end] == b[j + end]:
                end += 1
            back = 0
            while i - back - 1 >= 0 and j - back - 1 >= 0 and a[i - back - 1] == b[j - back - 1]:
                back += 1
            s = i - back
            found.append((end + back, a[s:s + end + back]))
    out: list[tuple[int, str]] = []
    for ln, frag in sorted(found, key=lambda x: -x[0]):
        if not any(frag in kept for _, kept in out):
            out.append((ln, frag))
    return out


def _outline_copy_hints(outline_rows: list[dict[str, Any]], chapter: int | None, body_items: list[tuple[int, str]], min_chars: int) -> list[str]:
    if chapter is None:
        return []
    rows = [r for r in outline_rows if r.get('chapter') == chapter]
    if not rows:
        return []
    body_cn_lines = [(idx, _cn_only(l)) for idx, l in body_items]
    body_cn = ''.join(c for _, c in body_cn_lines)
    out: list[str] = []
    seen: set[str] = set()
    for row in rows:
        cells = [c.strip() for c in str(row.get('line', '')).strip().strip('|').split('|')]
        content = ' '.join(cells[1:-1]) if len(cells) > 2 else str(row.get('line', ''))
        content = re.sub(r'`[^`]*`|“[^”]*”|「[^」]*」', '', content)
        for ln, frag in _common_runs(body_cn, _cn_only(content), min_chars):
            if ln < min_chars or frag in seen:
                continue
            seen.add(frag)
            p_idx = next((i for i, c in body_cn_lines if frag[:10] in c), body_items[0][0] if body_items else 1)
            out.append(f'段{p_idx} 细纲原句照搬疑似（连续{ln}汉字重合）「{_snip(frag, 34)}」——细纲是剧情约束不是句子模板，换自己的动作与句法改写')
            if len(out) >= 3:
                return out
    return out


def _soft_pattern_hints(body_items: list[tuple[int, str]], wl_map: dict[int, list[tuple[int, int]]]) -> tuple[list[str], int]:
    out: list[str] = []
    skipped = 0
    for regex, label, tag, cap in [
        (_VOICE_RE, '声音轻转腔（声音/语气不大、很淡，却……）', 'voice-contrast', 2),
        (_NEG_PARADE_RE, '否定排比（没有X，没有Y，）', 'negation-parade', 2),
        (_REV_NOT_IS_RE, '反序对比（是A，不是B）', 'reverse-not-is', 2),
        (_NOT_IS_RE, '非而是对仗（不是A，是B）', 'not-is-comparison', 2),
    ]:
        hits, sk = _pat_hits(body_items, regex, wl_map)
        skipped += sk
        for idx, frag in hits[:cap]:
            out.append(f'段{idx} 去味软提示[{tag}] {label}：「{_snip(frag, 28)}」')
    return out, skipped


def scan_deslop(lines: list[str], config: dict[str, Any], chapter: int | None = None, ack_map: dict[tuple[int | None, str], str] | None = None, whitelist: list[str] | None = None, outline_rows: list[dict[str, Any]] | None = None, used_ack_keys: set[tuple[int | None, str]] | None = None) -> dict[str, Any]:
    """Scan one chapter for deterministic hard floors, review_required items and soft deslop hints."""
    config = config or {}
    body_items = _body_items(lines)
    whitelist = list(whitelist or [])
    wl_map = {idx: _exempt_spans(line, whitelist) for idx, line in body_items}
    ack_map = dict(ack_map or {})
    findings = _hard_findings(body_items)
    hard_issues = _hard_issues_from(findings)
    hard_fix = [f'段{idx} {HARD_RULE_LABELS[rid]}：「{_snip(detail, 56)}」' for rid, idx, detail in findings]
    if len(hard_fix) > 20:
        hard_fix = hard_fix[:20] + [f'…另有 {len(findings) - 20} 条去味硬伤定位省略（先改已列项再复检）']

    reviews_raw, extra_soft, sk1 = _review_candidates(body_items, config, wl_map, stats := {})
    soft_hits, sk2 = _soft_pattern_hints(body_items, wl_map)
    if any(r['rule_id'] == 'not-is-family-tic' for r in reviews_raw):
        soft_hits = [h for h in soft_hits if '[not-is-comparison]' not in h and '[reverse-not-is]' not in h]
    stats['whitelisted_skips'] = sk1 + sk2
    stats['whitelist_fragments'] = len(whitelist)
    stats['deslop_hard_count'] = len(findings)

    reviews: list[dict[str, Any]] = []
    review_issues: list[str] = []
    strict_review = bool(config.get('deslop_review_strict', True))
    soft_list = list(soft_hits) + list(extra_soft)
    for raw in reviews_raw:
        rid = raw['rule_id']
        label, advice = REVIEW_RULES[rid]
        key = None
        for cand in ((chapter, rid), (None, rid)):
            if cand in ack_map:
                key = cand
                break
        reason = ack_map.get(key) if key is not None else None
        if key is not None and used_ack_keys is not None:
            used_ack_keys.add(key)
        item = {'rule_id': rid, 'label': label, 'count': raw['count'], 'locs': raw['locs'], 'extra': raw['extra'], 'advice': advice, 'acked': key is not None, 'ack_reason': reason or ''}
        reviews.append(item)
        if item['acked']:
            continue
        msg = f"去味复核[{rid}] {label}（{raw['extra']}）：{raw['locs'][0] if raw['locs'] else ''}；{advice}。确需保留用 --ack {rid}:<理由> 放行"
        if strict_review:
            review_issues.append(msg)
        else:
            soft_list.append(msg)

    if body_items and not _TERMINAL_RE.search(body_items[-1][1].strip()):
        last_i, last_l = body_items[-1]
        detail = f'末行「{_snip(last_l, 40)}」无句末收尾标点，疑似生成被截断'
        hard_issues.append(f'去味硬伤[truncation] {HARD_RULE_LABELS["truncation"]}（段{last_i}）：{detail}')
        hard_fix.append(f'段{last_i} {HARD_RULE_LABELS["truncation"]}：{_snip(last_l, 40)}')

    if outline_rows is not None:
        min_oc = max(8, int(config.get('deslop_outline_copy_min_chars', 16)))
        soft_list.extend(_outline_copy_hints(outline_rows, chapter, body_items, min_oc))
    per_cap = int(config.get('deslop_soft_cap_per_chapter', 14))
    if len(soft_list) > per_cap:
        soft_list = soft_list[:per_cap] + [f'…另有 {len(soft_list) - per_cap} 条去味软提醒省略（软提醒不改 PASS，先改已列项，余下按同规则裁决）']
    return {'hard_issues': hard_issues, 'hard_fix_items': hard_fix, 'reviews': reviews, 'review_issues': review_issues, 'soft_hints': soft_list, 'stats': stats}
