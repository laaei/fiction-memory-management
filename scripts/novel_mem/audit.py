from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .io import iter_jsonl, load_config, load_json, parse_outline_rows
from .terms import inspect_terms
from .validate import validate_project

def audit_project(root: Path) -> tuple[list[str], list[str], list[str]]:
    """Structural validation plus non-blocking planning/cache advisories."""
    root = root.resolve()
    errors, warnings = validate_project(root)
    advisories: list[str] = []
    try:
        load_config(root)
    except (ValueError, json.JSONDecodeError):
        return (errors, warnings, ['项目未初始化，跳过规划审校。'])
    cards: dict[int, dict[str, Any]] = {}
    for p in sorted((root / 'memory' / 'chapter_cards').glob('*.json')):
        try:
            c = load_json(p)
            if isinstance(c.get('chapter'), int):
                cards[c['chapter']] = c
        except json.JSONDecodeError:
            continue
    ms_nums = sorted((int(p.stem) for p in (root / 'manuscript' / 'chapters').glob('*.md') if p.stem.isdigit()))
    canon_chs = sorted([n for n in ms_nums if cards.get(n, {}).get('status') == 'canon_text'] or ms_nums)
    latest_canon = canon_chs[-1] if canon_chs else 0
    loops: list[dict[str, Any]] = []
    for _, loop in iter_jsonl(root / 'memory' / 'foreshadowing.jsonl'):
        if isinstance(loop, dict):
            loops.append(loop)
    overdue = [l for l in loops if l.get('status') in {'open', 'advanced'} and isinstance(l.get('due_end'), int) and (l['due_end'] < latest_canon)]
    for l in overdue:
        advisories.append(f'伏笔 {l.get('id')} 提示窗口（due_end={l.get('due_end')}）已过当前正史第{latest_canon}章但仍为 {l.get('status')}：窗口非强制回收，请人工确认是延期（改 due_end 并写理由）还是已暗线推进。')
    upcoming = [l for l in loops if l.get('status') in {'open', 'advanced'} and isinstance(l.get('due_start'), int) and (latest_canon < l['due_start'] <= latest_canon + 5)]
    if upcoming:
        lines_u = ', '.join((f'{l.get('id')}(due {l.get('due_start')}-{l.get('due_end')})' for l in upcoming))
        advisories.append(f'未来5章内进入提示窗口的伏笔：{lines_u}（写简报时核对是否安排承接）')
    ctx_dir = root / 'context'
    if ctx_dir.is_dir():
        for cp in sorted(ctx_dir.glob('*.md')):
            m = re.search('第\\s*(\\d+)\\s*章_基础上下文', cp.name)
            if m and int(m.group(1)) <= latest_canon:
                advisories.append(f'context/{cp.name} 是为已定稿第{int(m.group(1))}章生成的旧写作上下文缓存，含当时未定稿状态，建议删除以免误检索。')
    planned_rows = [r for r in parse_outline_rows(root) if r['chapter'] > latest_canon][:10]
    if planned_rows:
        advisories.append('后续细纲状态速览（逐行确认与最新正史无赛程/名额/伤病/认知冲突）：')
        for r in planned_rows:
            cells = [c.strip() for c in r['line'].strip('|').split('|')]
            title = cells[1] if len(cells) > 1 else ''
            advisories.append(f'后续细纲行核对：第{r['chapter']}章《{title}》 [{r['status']}]')
    try:
        t_reports, _, _, t_unintro_cands = inspect_terms(root, load_config(root))
        upcoming_terms = [r['term'] for r in t_reports if r['status_label'] == 'unintroduced' and isinstance(r['intro_plan_chapter'], int) and (r['intro_plan_chapter'] <= latest_canon + 5)]
        if upcoming_terms:
            advisories.append('近5章计划首次引入但尚未进入正史的术语（写简报时准备自然解释，首现不可默认读者已懂）：' + '、'.join(upcoming_terms))
        if t_unintro_cands:
            advisories.append(f'设定文档中尚未在正史正文出现过的未登记候选名词共 {len(t_unintro_cands)} 个（如 {'、'.join(t_unintro_cands[:8])} 等）；本章若首次使用须准备读者解释。')
    except (ValueError, json.JSONDecodeError):
        pass
    all_events: list[dict[str, Any]] = []
    for _, ev in iter_jsonl(root / 'memory' / 'events.jsonl'):
        if isinstance(ev, dict):
            all_events.append(ev)
    from .lifecycle_report import lifecycle_hygiene_advisories
    advisories.extend(lifecycle_hygiene_advisories(root, all_events, load_config(root)))
    return (errors, warnings, advisories)
