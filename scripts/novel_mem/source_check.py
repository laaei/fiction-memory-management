from __future__ import annotations
from typing import Any
from pathlib import Path
from .constants import CANON_STATUSES
from .io import chapter_path, normalize_space, quote_in_paragraphs, read_text_or_none, safe_project_path

def validate_source(root: Path, source: Any, label: str, config: dict[str, Any], errors: list[str]) -> None:
    if not isinstance(source, dict):
        errors.append(f'{label}：canon_text 事件缺少 source 对象')
        return
    chapter = source.get('chapter')
    quote = source.get('quote')
    if not isinstance(chapter, int) or chapter < 1:
        errors.append(f'{label}：source.chapter 必须是正整数')
        return
    if not isinstance(quote, str) or not quote.strip():
        errors.append(f'{label}：source.quote 不能为空')
        return
    relative = source.get('path') or str(chapter_path(Path(''), chapter, config))
    try:
        path = safe_project_path(root, relative)
    except ValueError as exc:
        errors.append(f'{label}：{exc}')
        return
    text = read_text_or_none(path)
    if text is None:
        errors.append(f'{label}：出处正文不存在：{relative}')
        return
    if normalize_space(quote) not in normalize_space(text):
        errors.append(f'{label}：引文未在 {relative} 中找到；不得使用拼接引文')
        return
    in_range = quote_in_paragraphs(text, source.get('paragraphs'), quote)
    if in_range is False:
        errors.append(f'{label}：引文存在，但不在 source.paragraphs 标注的段落 {source.get('paragraphs')} 内：{relative}')

def validate_event(root: Path, event: Any, label: str, config: dict[str, Any], errors: list[str]) -> None:
    if not isinstance(event, dict):
        errors.append(f'{label}：事件必须是JSON对象')
        return
    if not event.get('id'):
        errors.append(f'{label}：缺少事件ID')
    status = event.get('status')
    if status not in CANON_STATUSES:
        errors.append(f'{label}：无效 status：{status}')
    from .lifecycle import validate_event_lifecycle
    validate_event_lifecycle(event, label, errors)
    if not isinstance(event.get('fact'), str) or not event.get('fact', '').strip():
        errors.append(f'{label}：fact 不能为空')
    if status == 'canon_text':
        validate_source(root, event.get('source'), label, config, errors)

def event_resolution_chapter(loop: dict[str, Any], global_events: dict[str, dict[str, Any]]) -> int | None:
    payoff_id = loop.get('payoff_event_id')
    if payoff_id and payoff_id in global_events:
        src = global_events[payoff_id].get('source') or {}
        ch = src.get('chapter')
        if isinstance(ch, int):
            return ch
    return None
