from __future__ import annotations
from pathlib import Path
import re
from .io import chapter_path, load_config, parse_draft_chapters, read_non_empty_lines

_REF_RE = re.compile(r'^(?:第)?\s*(\d+)\s*(?:章)?\s*[:：段]\s*(\d+)(?:\s*[-—~至]\s*(\d+))?$')


def excerpt_paragraphs(root: Path, refs: list[str], draft_paths: list[Path] | None=None, max_chars: int=240) -> str:
    """Batch-fetch exact non-empty paragraph lines (heading counts as 1) by `章:段` refs.

    When draft_paths are given, chapters present in drafts resolve to draft lines (tag [稿]);
    other chapters resolve to canon manuscript (tag [史]). Avoids whole-chapter Read for verification.
    """
    root = Path(root).resolve()
    config = load_config(root)
    draft_map: dict[int, list[str]] = {}
    if draft_paths:
        resolved = [(Path(p) if Path(p).is_absolute() else root / Path(p)).resolve() for p in draft_paths]
        for item in parse_draft_chapters(resolved):
            draft_map[int(item['chapter'])] = item['lines']
    tokens: list[str] = []
    for raw in refs or []:
        for part in re.split(r'[,，;；\s]+', str(raw).strip()):
            if part:
                tokens.append(part)
    if not tokens:
        raise ValueError('excerpt 至少需要一个 --ref，如 --ref 24:47,25:12-15')
    canon_cache: dict[int, list[str] | None] = {}

    def lines_for(ch: int) -> tuple[list[str] | None, str]:
        if ch in draft_map:
            return draft_map[ch], '稿'
        if ch not in canon_cache:
            p = chapter_path(root, ch, config)
            canon_cache[ch] = read_non_empty_lines(p) if p.is_file() else None
        return canon_cache[ch], '史'

    out: list[str] = []
    max_c = max(40, int(max_chars or 240))
    for tok in tokens:
        if len(out) >= 120:
            out.append('…（已达 120 行批量上限，其余请分批查询）')
            break
        m = _REF_RE.match(tok)
        if not m:
            out.append(f'无法解析 ref「{tok}」（格式示例：24:47 或 24:47-50）')
            continue
        ch, p1 = int(m.group(1)), int(m.group(2))
        p2 = int(m.group(3)) if m.group(3) else p1
        if p2 < p1 or p2 - p1 + 1 > 15:
            out.append(f'第{ch}章 ref「{tok}」区间非法或超过 15 段上限，请拆小范围')
            continue
        lines, tag = lines_for(ch)
        if lines is None:
            out.append(f'第{ch}章[{tag}] 未找到正文文件')
            continue
        for p in range(p1, p2 + 1):
            if p < 1 or p > len(lines):
                out.append(f'第{ch}章[{tag}] 段{p} 超出范围（本章共 {len(lines)} 个非空段，含标题）')
                continue
            txt = lines[p - 1]
            cut = txt if len(txt) <= max_c else txt[:max_c] + '…'
            out.append(f'第{ch}章[{tag}] 段{p}：{cut}')
    return '\n'.join(out) + '\n'
