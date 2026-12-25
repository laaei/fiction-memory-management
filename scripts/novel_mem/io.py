from __future__ import annotations
from typing import Any
from typing import Iterable
from pathlib import Path
import json
from functools import lru_cache
import re
import shutil
from .constants import DEFAULT_CONFIG, DIRECTORIES, OUTLINE_STATUSES, TEMPLATES_DIR, _CN_DIGITS, _CN_UNITS, _DRAFT_HEADING_RE

def _para_bounds(paragraphs: Any) -> tuple[int, int] | None:
    if not isinstance(paragraphs, list):
        return None
    if len(paragraphs) == 1 and isinstance(paragraphs[0], int):
        return (paragraphs[0], paragraphs[0])
    if len(paragraphs) == 2 and all((isinstance(x, int) for x in paragraphs)):
        return (paragraphs[0], paragraphs[1])
    return None

@lru_cache(maxsize=4096)
def _resolve_cached(s: str) -> Path:
    return Path(s).resolve()

@lru_cache(maxsize=32768)
def _read_text_sig(path_s: str, mtime_ns: int, size: int, ctime_ns: int) -> str:
    return Path(path_s).read_text(encoding='utf-8-sig')

def read_text(path: Path) -> str:
    p = Path(path)
    st = p.stat()
    return _read_text_sig(str(p), st.st_mtime_ns, st.st_size, st.st_ctime_ns)

def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def load_json(path: Path) -> Any:
    return json.loads(read_text(path))

def load_config(root: Path) -> dict[str, Any]:
    config_path = Path(root) / 'memory' / 'project.json'
    if not config_path.is_file():
        raise ValueError(f'缺少项目配置：{config_path}；请先运行 init')
    return DEFAULT_CONFIG | load_json(config_path)

def chapter_path(root: Path, chapter: int, config: dict[str, Any] | None=None) -> Path:
    digits = int((config or DEFAULT_CONFIG)['chapter_digits'])
    return Path(root) / 'manuscript' / 'chapters' / f'{chapter:0{digits}d}.md'

@lru_cache(maxsize=32768)
def normalize_space(value: str) -> str:
    return re.sub('\\s+', '', value)

def create_if_missing(path: Path, content: str='') -> bool:
    if path.exists():
        return False
    path.write_text(content, encoding='utf-8')
    return True

def init_project(root: Path) -> list[str]:
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    messages: list[str] = []
    for relative in DIRECTORIES:
        (root / relative).mkdir(parents=True, exist_ok=True)
    config_path = root / 'memory' / 'project.json'
    if create_if_missing(config_path, json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2) + '\n'):
        messages.append(f'已创建 {config_path}')
    for name in ('events.jsonl', 'foreshadowing.jsonl', 'terms.jsonl'):
        path = root / 'memory' / name
        if create_if_missing(path):
            messages.append(f'已创建 {path}')
    template_source = TEMPLATES_DIR
    if not template_source.is_dir():
        raise ValueError(f'缺少 Skill 模板目录：{template_source}')
    for source in sorted(template_source.iterdir()):
        if source.is_file():
            target = root / 'memory' / 'templates' / source.name
            if not target.exists():
                shutil.copyfile(source, target)
                messages.append(f'已复制 {target.name}')
    messages.append('初始化完成；已有文件均未覆盖')
    return messages

@lru_cache(maxsize=256)
def _jsonl_parsed(path_s: str, mtime_ns: int, size: int, ctime_ns: int) -> tuple[tuple[int, Any], ...]:
    rows: list[tuple[int, Any]] = []
    for line_number, line in enumerate(read_text(Path(path_s)).splitlines(), start=1):
        if line.strip():
            rows.append((line_number, json.loads(line)))
    return tuple(rows)

def iter_jsonl(path: Path) -> Iterable[tuple[int, Any]]:
    p = Path(path)
    if not p.is_file():
        return
    st = p.stat()
    for line_number, obj in _jsonl_parsed(str(p), st.st_mtime_ns, st.st_size, st.st_ctime_ns):
        if isinstance(obj, dict):
            yield (line_number, dict(obj))
        else:
            yield (line_number, obj)

def safe_project_path(root: Path, relative: str) -> Path:
    return Path(_safe_project_path_str(str(_resolve_cached(str(root))), relative))

@lru_cache(maxsize=8192)
def _safe_project_path_str(root_s: str, relative: str) -> str:
    root = Path(root_s)
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f'出处路径超出项目目录：{relative}')
    return str(path)

@lru_cache(maxsize=32768)
def _non_empty_tuple(text: str) -> tuple[str, ...]:
    return tuple((line for line in text.splitlines() if line.strip()))

def read_non_empty_lines(path: Path) -> list[str]:
    return list(_non_empty_tuple(read_text(path)))

def quote_in_paragraphs(text: str, paragraphs: Any, quote: str) -> bool | None:
    bounds = _para_bounds(paragraphs)
    if bounds is None:
        return None
    p1, p2 = bounds
    if p1 < 1 or p2 < p1:
        return False
    if p1 > len(_non_empty_tuple(text)):
        return False
    return normalize_space(quote) in _norm_para_slice(text, p1, p2)

def markdown_json(data: Any) -> str:
    return '```json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n```'

def compact_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'))

def estimate_tokens(text: str) -> int:
    cjk = sum((1 for ch in text if ord(ch) > 11904))
    return int(cjk * 1.15 + (len(text) - cjk) * 0.3)

def parse_outline_rows(root: Path) -> list[dict[str, Any]]:
    """Extract per-chapter outline table rows: | N | ... | `status` | (last cell status)."""
    rows: list[dict[str, Any]] = []
    outlines_dir = root / 'outlines'
    if not outlines_dir.is_dir():
        return rows
    for path in sorted(outlines_dir.glob('*.md')):
        for line_no, line in enumerate(read_text(path).splitlines(), start=1):
            match = re.match('^\\|\\s*(\\d+)\\s*\\|', line)
            if not match:
                continue
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if not cells:
                continue
            raw_status = cells[-1].strip('`').strip()
            if raw_status not in OUTLINE_STATUSES:
                continue
            rows.append({'chapter': int(match.group(1)), 'status': raw_status, 'line': line.strip(), 'file': path, 'path': str(path.relative_to(root)), 'line_no': line_no})
    return rows

def cn_to_int(text: str) -> int | None:
    text = str(text or '').strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    section = 0
    number = 0
    seen_unit = False
    for ch in text:
        if ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            seen_unit = True
            section += (number if number else 1) * _CN_UNITS[ch]
            number = 0
        else:
            return None
    val = section + number
    return val if val > 0 else None

def parse_chapter_spec(spec: str) -> list[int]:
    parts: list[int] = []
    for chunk in re.split('[,，]', str(spec or '')):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.match('^(\\d+)\\s*[-—–~至]\\s*(\\d+)$', chunk)
        if m:
            a, b = (int(m.group(1)), int(m.group(2)))
            if b < a:
                raise ValueError(f'章节区间终点小于起点：{chunk}')
            parts.extend(range(a, b + 1))
        elif chunk.isdigit():
            parts.append(int(chunk))
        else:
            raise ValueError(f'无法解析章节范围片段：{chunk}（示例：19-21 或 19,20,21）')
    out = sorted(set(parts))
    if not out:
        raise ValueError('章节范围不能为空')
    return out

def parse_draft_chapters(paths: list[Path]) -> list[dict[str, Any]]:
    """Load one or more draft paths; split multi-chapter files by markdown chapter headings.

    Paragraph numbering inside each returned chapter starts at non-empty line 1 (the heading line when present),
    identical to promote/manuscript convention. File preambles before the first heading are ignored.
    """
    found: dict[int, dict[str, Any]] = {}
    for raw_p in paths:
        p = Path(raw_p).resolve()
        if not p.is_file():
            raise ValueError(f'草稿文件不存在：{p}')
        raw_lines = read_text(p).splitlines()
        heads: list[tuple[int, re.Match[str]]] = []
        for i, line in enumerate(raw_lines):
            m = _DRAFT_HEADING_RE.match(line.strip())
            if m:
                heads.append((i, m))
        if heads:
            for idx_pos, (start_idx, m) in enumerate(heads):
                end_idx = heads[idx_pos + 1][0] if idx_pos + 1 < len(heads) else len(raw_lines)
                seg_lines = [l.strip() for l in raw_lines[start_idx:end_idx] if l.strip()]
                ch_num = cn_to_int(m.group(1))
                if not ch_num or ch_num < 1:
                    raise ValueError(f'无法解析章节号：{raw_lines[start_idx]}')
                item = {'chapter': ch_num, 'title': seg_lines[0].lstrip('#').strip(), 'lines': seg_lines, 'path': str(p)}
                if ch_num in found:
                    raise ValueError(f'草稿中第 {ch_num} 章重复出现，请检查输入文件')
                found[ch_num] = item
        else:
            nonempty = [l.strip() for l in raw_lines if l.strip()]
            if not nonempty:
                raise ValueError(f'草稿文件为空：{p}')
            stem = p.stem
            num: int | None = None
            m1 = re.search('第\\s*([0-9一二三四五六七八九十百千零两]+)\\s*章', stem)
            if m1:
                num = cn_to_int(m1.group(1))
            else:
                m2 = re.search('(\\d+)', stem)
                if m2:
                    num = int(m2.group(1))
            if not num or num < 1:
                raise ValueError(f'无法从标题或文件名识别章号：{p}（请加 `# 第X章` 标题或用含章号的文件名）')
            if num in found:
                raise ValueError(f'草稿中第 {num} 章重复出现')
            found[num] = {'chapter': num, 'title': stem, 'lines': nonempty, 'path': str(p)}
    return [found[k] for k in sorted(found)]

def read_text_or_none(path: Path) -> str | None:
    try:
        return read_text(path)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None

def read_non_empty_lines_or_none(path: Path) -> list[str] | None:
    text = read_text_or_none(path)
    return None if text is None else list(_non_empty_tuple(text))

@lru_cache(maxsize=8192)
def _norm_para_slice(text: str, p1: int, p2: int) -> str:
    lines = _non_empty_tuple(text)
    if p1 > len(lines):
        return ''
    return normalize_space('\n'.join(lines[p1 - 1:p2]))
