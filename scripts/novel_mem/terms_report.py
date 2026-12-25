from __future__ import annotations
from typing import Any
from pathlib import Path
from .coined import discover_coined_terms_in_text, format_coined_candidates_lines
from .constants import TERM_EXPLAIN_CUE_RE
from .io import _resolve_cached, load_config, read_non_empty_lines, read_text
from .terms import inspect_terms
from .terms_match import extract_world_term_candidates, find_first_in_lines, first_canon_hit, try_compile_excludes

def format_terms_report(reports: list[dict[str, Any]], term_errors: list[str], candidate_warnings: list[str]) -> str:
    lines: list[str] = ['# 术语首现与读者解释报告', '']
    tag_map = {'explained': '已核实解释', 'unexplained': '未通过-缺有效解释', 'deferred': '延后解释(已批准未到期)', 'unintroduced': '尚未进入正史', 'exempt': '标记免解释', 'archived': '已归档停用'}
    for r in reports:
        first = r['first']
        first_str = f'首现第{first['chapter']}章第{first['para']}段（词形：{first['matched_word']}）' if first else '正史未出现'
        lines.append(f'- [{tag_map.get(r['status_label'], r['status_label'])}] {r['term']}（{r['id']}）｜{first_str}｜读者定义：{r['reader_definition'] or '（空）'}')
        if first and r['status_label'] in {'unexplained', 'deferred'}:
            lines.append(f'    首现原文：{first['line'][:100]}')
    lines.append('')
    lines.append(f'术语条目问题数：{len(term_errors)}')
    for e in term_errors:
        lines.append(f'错误：{e}')
    if candidate_warnings:
        lines.append('')
        lines.append('候选词与提示（非阻断，需人工筛选）：')
        for w in candidate_warnings:
            lines.append(f'提示：{w}')
    return '\n'.join(lines) + '\n'

def check_draft_terms(root: Path, draft_path: Path, extra_terms: list[str] | None=None, chapter_hint: int | None=None) -> str:
    """Pre-promotion check for a draft chapter: find first-appearance terms and print local context windows."""
    root = _resolve_cached(str(root))
    config = load_config(root)
    draft_path = draft_path.resolve()
    if not draft_path.is_file():
        raise ValueError(f'草稿文件不存在：{draft_path}')
    draft_lines = read_non_empty_lines(draft_path)
    draft_text = '\n'.join(draft_lines)
    max_lag = max(0, int(config.get('term_explanation_max_lag_paragraphs', 10)))
    reports, term_errors, _, _ = inspect_terms(root, config)
    entries_by_term: dict[str, dict[str, Any]] = {}
    for r in reports:
        entries_by_term[r['term']] = r['entry']
        for a in r['aliases']:
            entries_by_term.setdefault(a, r['entry'])
    world_candidates = extract_world_term_candidates(root, config.get('term_candidate_stopwords') or [])
    all_registered = {n for r in reports for n in [r['term']] + r['aliases']}
    lines: list[str] = [f'# 草稿首现术语预检：{draft_path.name}' + (f'（拟为第{chapter_hint}章）' if chapter_hint else ''), '', '> 段号按草稿内‘含标题非空行’计（与正史账本一致，单章正文原样 promote 时段号不变）。', '> 启发式解释句式检测只作提示，最终以读者是否读得懂和人工登记的真实 explanation.quote 为准。', '']
    check_list: list[tuple[str, dict[str, Any] | None]] = [(r['term'], r['entry']) for r in reports]
    check_names = {c[0] for c in check_list}
    for t in extra_terms or []:
        t_clean = t.strip()
        if not t_clean:
            continue
        owner = entries_by_term.get(t_clean)
        canon_t = owner.get('term', t_clean) if owner is not None else t_clean
        if canon_t not in check_names:
            check_list.append((canon_t, owner))
            check_names.add(canon_t)
    for term, entry in check_list:
        aliases = [a for a in (entry or {}).get('aliases') or [] if isinstance(a, str)]
        excl = try_compile_excludes((entry or {}).get('exclude_patterns'))
        d_hit = find_first_in_lines(draft_lines, term, aliases, excl)
        if d_hit is None:
            if entry is None:
                lines.append(f'- [草稿未出现] 指定术语「{term}」在该草稿文件中未找到。')
            continue
        c_hit = first_canon_hit(root, term, aliases, excl)
        if c_hit is not None:
            rep_status = next((r['status_label'] for r in reports if r['term'] == term), None)
            note = ''
            if rep_status == 'unexplained':
                note = f'【注意：该词在正史第{c_hit[0]}章首现时本身尚无合格解释，请勿沿用未解释状态】'
            elif entry is None:
                note = '【该词正史已出现，但未登记 terms.jsonl；若为设定名词建议补登定义】'
            lines.append(f'- [正史已首现] 「{term}」最早在正史第{c_hit[0]}章第{c_hit[1]}段出现（词形 {c_hit[2]}），本草稿非首次引入。{note}')
            continue
        dp, matched_word = d_hit
        window_end = min(len(draft_lines), dp + max_lag)
        win_text = '\n'.join(draft_lines[dp - 1:window_end])
        has_cue = bool(TERM_EXPLAIN_CUE_RE.search(win_text))
        lines.append('')
        lines.append(f'## 【本草稿首现于正文】「{term}」' + ('' if entry is not None else '（未登记 terms.jsonl！）'))
        if entry is None:
            lines.append('- 风险：该词不在术语账本中。若为设定性名词，定稿前请加入 terms.jsonl（填 reader_definition 与 explanation）并在章节卡 new_terms 声明。')
        elif not (entry.get('reader_definition') or '').strip():
            lines.append('- 风险：账本缺少 reader_definition（读者一句话定义）。')
        if has_cue:
            lines.append(f'- 启发式提示：首现后 {window_end - dp} 段窗口内检出疑似解释句式（需人工确认读者能懂，再登记 explanation.mode/paragraphs/quote）。')
        else:
            lines.append(f'- 【高风险】首现后 {window_end - dp} 段内未检出明显解释句式，读者很可能看不懂「{term}」！请补写自然解释（是什么/干什么用或代价），或由作者本人批准 deferred。')
        lines.append(f'- 草稿首现位置：第 {dp} 段（词形：{matched_word}）')
        for i in range(dp - 1, window_end):
            mark = '→' if i == dp - 1 else ' '
            lines.append(f'  {mark} [{i + 1}] {draft_lines[i]}')
    ms_dir = root / 'manuscript' / 'chapters'
    ms_text_all = '\n'.join((read_text(p) for p in (sorted(ms_dir.glob('*.md')) if ms_dir.is_dir() else []) if p.stem.isdigit()))
    new_cands = [c for c in world_candidates if not any((c in rn or rn in c for rn in all_registered)) and c not in ms_text_all and (c in draft_text)]
    if new_cands:
        lines.extend(['', '## 设定文档中出现、正史尚未用过、本草稿首次用到的候选词（未登记账本）', '以下词可能在你草稿里是第一次给读者看，逐个确认是否需要解释并登记进 terms.jsonl：'])
        for c in new_cands:
            dp_hit = next((i for i, l in enumerate(draft_lines, start=1) if c in l))
            lines.append(f'- 「{c}」草稿首见第 {dp_hit} 段：{draft_lines[dp_hit - 1][:90]}')
    coin_hard, coin_set = discover_coined_terms_in_text(root, draft_text, config)
    coin_lines = format_coined_candidates_lines(coin_hard, coin_set)
    if coin_hard:
        lines.append('## 【自动检出疑似未登记私造新名词（无需 --term 指定）】')
        lines.extend(coin_lines)
        lines.append('【疑似私造新名词未处理】' + '、'.join((it['word'] for it in coin_hard)))
        lines.append('')
    elif coin_set:
        lines.append('## 设定中有依据但未登记的候选词提示')
        lines.extend(coin_lines)
    return '\n'.join(lines) + '\n'

def build_term_context_section(reports: list[dict[str, Any]], unintroduced_candidates: list[str], keywords: list[str], chapter: int, lookahead: int) -> list[str]:
    lines = ['## 术语与名词首现解释（防止“作者懂、读者不懂”）', '', '> 铁律：memory/world 设定文档里的名词你写前就知道，但读者只在正史正文里第一次见。设定性名词（能量/境界/星兽/器物/机构/赛事/历法单位等）首次写进正文时，必须在同段或紧接着的少量段落内用自然叙述、对白或动作展示“它是什么、有什么用/什么代价”。跨章才解释或暂不解释必须有作者本人批准的 explanation（author_approved: true）。', '']
    kws = [k for k in keywords if k]

    def kw_hit(r: dict[str, Any]) -> bool:
        hay = r['term'] + ' ' + ' '.join(r['aliases']) + ' ' + r['reader_definition']
        return any((k in hay for k in kws))
    unintroduced = [r for r in reports if r['status_label'] == 'unintroduced']
    unintroduced.sort(key=lambda r: (0 if kw_hit(r) else 1, 0 if isinstance(r['intro_plan_chapter'], int) and chapter - 2 <= r['intro_plan_chapter'] <= chapter + lookahead else 1, r['intro_plan_chapter'] if isinstance(r['intro_plan_chapter'], int) else 999999, r['term']))
    lines.append('### 尚未在正史向读者介绍过的已登记术语（本章一旦写出即首现，必须配解释）')
    lines.append('')
    if unintroduced:
        for r in unintroduced[:30]:
            alias_s = f'（别名：{'、'.join(r['aliases'])}）' if r['aliases'] else ''
            plan_s = f'，计划首现第{r['intro_plan_chapter']}章' if isinstance(r['intro_plan_chapter'], int) else ''
            lines.append(f'- **{r['term']}**{alias_s}{plan_s}：读者定义参考 = {r['reader_definition'] or '（未填）'}')
    else:
        lines.append('（无）')
    lines.append('')
    cand_sorted = sorted(unintroduced_candidates, key=lambda c: (0 if any((k in c for k in kws)) else 1, c))
    lines.append('### 设定文档中出现、但正史正文从未用过的候选名词（未登记术语账本）')
    lines.append('')
    if cand_sorted:
        lines.append('以下词来自 memory/world 加粗/反引号标记，读者尚未在正文见过；本章若第一次写出，请先判断是否为设定名词并准备解释、登记 terms.jsonl：')
        for c in cand_sorted[:30]:
            lines.append(f'- {c}')
    else:
        lines.append('（无）')
    lines.append('')
    known = [r for r in reports if r['status_label'] in {'explained', 'deferred', 'exempt'} and r['reader_definition']]
    known.sort(key=lambda r: (0 if kw_hit(r) else 1, -(r['first']['chapter'] if r['first'] else 0)))
    lines.append('### 已进入正史的术语定义速查（后文用法不得偏离原定义）')
    lines.append('')
    if known:
        for r in known[:20]:
            fch = r['first']['chapter'] if r['first'] else '?'
            lines.append(f'- **{r['term']}**（首现第{fch}章）：{r['reader_definition']}')
    else:
        lines.append('（暂无已登记条目）')
    lines.append('')
    return lines
