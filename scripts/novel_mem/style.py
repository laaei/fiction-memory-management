from __future__ import annotations
from pathlib import Path
import math
import re
import statistics
from .io import chapter_path, read_text

_SENT_SPLIT_RE = r'[。！？!?]+'
_QUOTE_RE = r'[“「][^”」]*[”」]'

STYLE_TOLERANCE_DESC = (
    '容差：句长均值偏差≤max(5字, 基线×28%)；句长SD在基线0.65—1.5倍内；'
    '平均段长在基线0.6—1.5倍内；对话占比偏差≤15个百分点；'
    '感叹号密度≤max(1.8, 基线×2.5)个/百字。默认不改 PASS 但须逐条裁决：能局部改善节奏优先改，蓄爆/纯大战/密谈章保留须写段号理由；加 --style-strict 才硬拦。'
)


def _cn_count(text: str) -> int:
    return len(re.findall(r'[一-龥]', text))


def style_features_from_text(text: str) -> dict[str, float]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith('#')]
    body = '\n'.join(lines)
    total_cn = max(1, _cn_count(body))
    sents = []
    for ln in lines:
        for seg in re.split(_SENT_SPLIT_RE, ln):
            n = _cn_count(seg)
            if n >= 2:
                sents.append(n)
    paras = [_cn_count(ln) for ln in lines if _cn_count(ln) > 0]
    quote_cn = sum(_cn_count(m.group(0)) for m in re.finditer(_QUOTE_RE, body))
    mean_s = sum(sents) / max(1, len(sents))
    sd_s = math.sqrt(sum((x - mean_s) ** 2 for x in sents) / max(1, len(sents)))
    mean_p = sum(paras) / max(1, len(paras))
    sd_p = math.sqrt(sum((x - mean_p) ** 2 for x in paras) / max(1, len(paras)))
    excl = body.count('！') + body.count('!')
    return {
        'avg_sent_len': round(mean_s, 2),
        'sent_len_sd': round(sd_s, 2),
        'avg_para_len': round(mean_p, 2),
        'para_len_sd': round(sd_p, 2),
        'dialog_ratio': round(quote_cn / total_cn, 4),
        'exclaim_per_100': round(excl * 100 / total_cn, 3),
    }


def parse_anchor_chapters(spec) -> list[int]:
    """Parse style_anchor_chapters config: list of ints or string like '1-3,7' into sorted unique positive ints."""
    raw: list[str] = []
    if isinstance(spec, (list, tuple)):
        for item in spec:
            raw.extend(str(item).replace('—', '-').split(','))
    elif spec is not None and str(spec).strip():
        raw.extend(str(spec).replace('—', '-').split(','))
    nums: set[int] = set()
    for part in raw:
        t = part.strip()
        if not t:
            continue
        if '-' in t:
            a, _, b = t.partition('-')
            if a.strip().isdigit() and b.strip().isdigit():
                lo, hi = int(a), int(b)
                if 0 < lo <= hi <= 100000:
                    nums.update(range(lo, hi + 1))
        elif t.isdigit() and int(t) > 0:
            nums.add(int(t))
    return sorted(nums)


def _anchor_pairs(root: Path, config: dict, before_chapter: int | None = None, prefer_before: bool = True) -> list[tuple[int, Path]]:
    nums = parse_anchor_chapters(config.get('style_anchor_chapters'))
    pairs = []
    for n in nums:
        p = chapter_path(root, n, config)
        if p.is_file():
            pairs.append((n, p))
    if before_chapter is not None and prefer_before:
        prior = [(n, p) for n, p in pairs if n < before_chapter]
        if prior:
            return prior
    return pairs


def build_style_baseline(root: Path, config: dict, before_chapter: int, ref_chapters: int | None = None) -> dict | None:
    ms_dir = root / 'manuscript' / 'chapters'
    if not ms_dir.is_dir():
        return None
    chosen = _anchor_pairs(root, config, before_chapter=before_chapter, prefer_before=True)
    source = 'anchor' if chosen else 'recent'
    if not chosen:
        n = max(1, int(ref_chapters)) if ref_chapters is not None else max(1, int(config.get('style_ref_chapters', 5)))
        cands = sorted((int(p.stem), p) for p in ms_dir.glob('*.md') if p.stem.isdigit() and int(p.stem) < before_chapter)
        chosen = cands[-n:]
    if not chosen:
        return None
    feats = [style_features_from_text(read_text(p)) for _, p in chosen]
    keys = ('avg_sent_len', 'sent_len_sd', 'avg_para_len', 'para_len_sd', 'dialog_ratio', 'exclaim_per_100')
    med = {k: round(statistics.median(f[k] for f in feats), 4) for k in keys}
    return {'chapters': [num for num, _ in chosen], 'median': med, 'count': len(chosen), 'source': source}


def _pick_excerpt_window(lines: list[str], target_chars: int) -> str:
    body = [l.strip() for l in lines if l.strip() and not l.lstrip().startswith('#')]
    if not body:
        return ''
    best: list[str] = []
    best_diff = 10**9
    for i in range(len(body)):
        acc: list[str] = []
        total = 0
        for j in range(i, min(len(body), i + 8)):
            seg = re.sub(r'\s+', '', body[j])
            acc.append(body[j])
            total += len(seg)
            if 150 <= total <= target_chars + 60 and len(acc) >= 2:
                diff = abs(total - target_chars)
                if diff < best_diff:
                    best, best_diff = list(acc), diff
            if total > target_chars + 80:
                break
    return '\n\n'.join(best) if best else body[0]


def style_anchor_excerpt_versions(root: Path, config: dict, chapter: int) -> list[str]:
    pairs = _anchor_pairs(root, config, before_chapter=chapter, prefer_before=True)
    if not pairs:
        return []
    picked = pairs[:max(1, int(config.get('style_anchor_max_count', 2)))]
    head = [
        '## 文风锚点例段（指定锚点正史原文，只学句段节奏与口语，禁抄情节字句）',
        '> 校准句段节奏与自然口语连接；严禁照搬情节、意象或连续字句。',
    ]
    blocks_v0: list[str] = []
    for num, p in picked:
        rel = str(p.relative_to(root)).replace('\\', '/')
        ex = _pick_excerpt_window(read_text(p).splitlines(), int(config.get('style_anchor_excerpt_chars', 280)))
        if ex:
            blocks_v0.append(f'### 第{num}章锚点例段（{rel}）\n\n{ex}')
    v0 = '\n\n'.join(head + blocks_v0).strip()
    v1 = (head[0] + '\n\n' + blocks_v0[0]).strip() if blocks_v0 else ''
    return [v for v in (v0, v1) if v]


def compare_style_to_baseline(text: str, baseline: dict) -> tuple[dict[str, float], list[str]]:
    f = style_features_from_text(text)
    b = baseline['median']
    warns: list[str] = []
    sent_tol = max(5.0, b['avg_sent_len'] * 0.28)
    if abs(f['avg_sent_len'] - b['avg_sent_len']) > sent_tol:
        warns.append(f"平均句长 {f['avg_sent_len']} 字，偏离基线中位数 {b['avg_sent_len']}（差 {f['avg_sent_len'] - b['avg_sent_len']:+.1f}，容差 ±{sent_tol:.1f}）")
    if b['sent_len_sd'] > 0 and (f['sent_len_sd'] < b['sent_len_sd'] * 0.65 or f['sent_len_sd'] > b['sent_len_sd'] * 1.5):
        warns.append(f"句长标准差 {f['sent_len_sd']}，超出基线 {b['sent_len_sd']} 的 0.65—1.5 倍区间（过低句式整齐像AI，过高跳动过猛）")
    if b['avg_para_len'] > 0 and (f['avg_para_len'] < b['avg_para_len'] * 0.6 or f['avg_para_len'] > b['avg_para_len'] * 1.5):
        warns.append(f"平均段长 {f['avg_para_len']} 字，超出基线 {b['avg_para_len']} 的 0.6—1.5 倍区间（段落切分习惯与前文不一致）")
    if abs(f['dialog_ratio'] - b['dialog_ratio']) > 0.15:
        warns.append(f"引号内对白字数占比 {f['dialog_ratio'] * 100:.1f}%，偏离基线 {b['dialog_ratio'] * 100:.1f}% 超 ±15 个百分点（须裁决：能局部改善节奏则改，纯大战/蓄爆/密谈章保留须写段号理由）")
    ex_limit = max(1.8, b['exclaim_per_100'] * 2.5)
    if f['exclaim_per_100'] > ex_limit:
        warns.append(f"感叹号密度 {f['exclaim_per_100']} 个/百字，高于上限 {ex_limit:.1f}（基线 {b['exclaim_per_100']}），旁白与对白语气可能比前文咋呼")
    return f, warns
