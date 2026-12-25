from __future__ import annotations
from typing import Any
from pathlib import Path
import json
from .constants import TERM_MODES, TERM_STATUS_VALUES
from .io import chapter_path, iter_jsonl, load_config, normalize_space, read_non_empty_lines, read_non_empty_lines_or_none
from .source_check import validate_source
from .terms_match import _compile_excludes, extract_world_term_candidates, find_first_in_lines, norm_para_range, try_compile_excludes

def _term_canon_context(root, config):
    digits = int(config['chapter_digits'])
    lines_cache: dict[int, list[str] | None] = {}

    def chapter_lines(ch: int) -> list[str] | None:
        if ch not in lines_cache:
            p = chapter_path(root, ch, config)
            lines_cache[ch] = read_non_empty_lines_or_none(p)
        return lines_cache[ch]
    ms_dir = root / 'manuscript' / 'chapters'
    ms_nums = sorted((int(p.stem) for p in ms_dir.glob('*.md') if p.stem.isdigit())) if ms_dir.is_dir() else []
    canon_cache: list[tuple[int, list[str]]] = []
    for n in ms_nums:
        ls = chapter_lines(n)
        if ls is not None:
            canon_cache.append((n, ls))
    latest_canon = ms_nums[-1] if ms_nums else 0
    full_canon_text = '\n'.join((l for _, ls in canon_cache for l in ls))
    max_lag = max(0, int(config.get('term_explanation_max_lag_paragraphs', 10)))
    return (chapter_lines, canon_cache, latest_canon, full_canon_text, max_lag)

def _load_precheck_terms(root, errors, candidate_warnings):
    terms_path = root / 'memory' / 'terms.jsonl'
    entries: list[dict[str, Any]] = []
    if terms_path.is_file():
        try:
            for line_no, obj in iter_jsonl(terms_path):
                if not isinstance(obj, dict):
                    errors.append(f'terms.jsonl:{line_no}：术语条目必须是JSON对象')
                    continue
                entries.append(obj)
        except json.JSONDecodeError as exc:
            errors.append(f'terms.jsonl：JSON错误：{exc}')
    else:
        candidate_warnings.append('缺少 memory/terms.jsonl（术语首现解释账本）；运行 init 可补建空文件')
    seen_ids: set[str] = set()
    seen_terms: dict[str, str] = {}
    all_needles_registered: list[str] = []
    for idx, entry in enumerate(entries, start=1):
        eid = entry.get('id')
        term = entry.get('term')
        label = f'terms.jsonl[{idx}]'
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f'{label}：缺少术语ID（如 TERM-0001）')
            eid = f'_missing_{idx}'
        elif eid in seen_ids:
            errors.append(f'{label}：重复术语ID：{eid}')
        else:
            seen_ids.add(eid)
        if not isinstance(term, str) or not term.strip():
            errors.append(f'{label}：term 必须是非空字符串')
            continue
        term = term.strip()
        if term in seen_terms:
            errors.append(f'{label}：重复术语词条「{term}」（已见于 {seen_terms[term]}）')
        else:
            seen_terms[term] = str(eid)
        aliases = entry.get('aliases') or []
        if isinstance(aliases, list):
            for a in aliases:
                if isinstance(a, str) and a.strip():
                    all_needles_registered.append(a.strip())
        all_needles_registered.append(term)
    return (entries, all_needles_registered)

def _term_candidate_checks(root, config, all_needles_registered, full_canon_text, canon_cache, errors, candidate_warnings):
    candidates = extract_world_term_candidates(root, config.get('term_candidate_stopwords') or [])
    reg_needles = {n for n in all_needles_registered if len(n) >= 2}
    uncovered_candidates: list[str] = []
    unintroduced_candidates: list[str] = []
    for cand in candidates:
        if any((rn in cand or cand in rn for rn in reg_needles)):
            continue
        uncovered_candidates.append(cand)
        if cand in full_canon_text:
            pass
        else:
            unintroduced_candidates.append(cand)
    used_candidates = [c for c in uncovered_candidates if c in full_canon_text]
    cap = max(0, int(config.get('max_term_candidate_warnings', 20)))
    as_errors = bool(config.get('term_candidates_as_errors', False))
    shown = used_candidates if cap == 0 else used_candidates[:cap]
    for c in shown:
        loc = ''
        for ch, ls in canon_cache:
            for i, l in enumerate(ls, start=1):
                if c in l:
                    loc = f'（首见于第{ch}章第{i}段）'
                    break
            if loc:
                break
        msg = f'设定文档候选词「{c}」{loc}已出现在正史正文，但未登记进 memory/terms.jsonl，请确认是否需向读者解释（若普通词可忽略，或加入排除/停用规则；若为设定名词请补 reader_definition 与 explanation）。'
        if as_errors:
            errors.append(msg)
        else:
            candidate_warnings.append(msg)
    if cap > 0 and len(used_candidates) > cap:
        candidate_warnings.append(f'另有 {len(used_candidates) - cap} 个未登记设定候选词未展开（可调大 max_term_candidate_warnings 或用 terms 命令查看）。')
    return unintroduced_candidates

def autofill_first_appearance(root: Path) -> tuple[int, list[str]]:
    """Fill ONLY objective first_appearance fields for entries missing them. Never invents explanations."""
    root = root.resolve()
    config = load_config(root)
    terms_path = root / 'memory' / 'terms.jsonl'
    if not terms_path.is_file():
        raise ValueError('缺少 memory/terms.jsonl')
    entries: list[dict[str, Any]] = []
    for _, obj in iter_jsonl(terms_path):
        if isinstance(obj, dict):
            entries.append(obj)
    lines_cache: dict[int, list[str]] = {}
    ms_dir = root / 'manuscript' / 'chapters'
    canon: list[tuple[int, list[str]]] = []
    for p in sorted(ms_dir.glob('*.md')) if ms_dir.is_dir() else []:
        if p.stem.isdigit():
            ls = read_non_empty_lines(p)
            lines_cache[int(p.stem)] = ls
            canon.append((int(p.stem), ls))
    changed = 0
    msgs: list[str] = []
    for entry in entries:
        if entry.get('first_appearance'):
            continue
        term = entry.get('term')
        if not isinstance(term, str) or not term.strip():
            continue
        aliases = [a for a in entry.get('aliases') or [] if isinstance(a, str)]
        excl = try_compile_excludes(entry.get('exclude_patterns'))
        for ch, ls in canon:
            hit = find_first_in_lines(ls, term.strip(), aliases, excl)
            if hit is not None:
                p, matched_word = hit
                entry['first_appearance'] = {'chapter': ch, 'path': str(chapter_path(root, ch, config).relative_to(root)).replace('\\', '/'), 'paragraphs': [p, p], 'quote': matched_word}
                changed += 1
                msgs.append(f'已回填「{term.strip()}」客观首现：第{ch}章第{p}段（匹配词：{matched_word}）——注意：explanation 仍需人工/模型核实正文后填写。')
                break
    if changed:
        terms_path.write_text(''.join((json.dumps(e, ensure_ascii=False) + '\n' for e in entries)), encoding='utf-8')
    else:
        msgs.append('没有需要回填的缺失 first_appearance 项（或账本为空）。')
    return (changed, msgs)

def inspect_terms(root: Path, config: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str], list[str], list[str]]:
    """Inspect terms.jsonl against canon manuscript.

    Returns (reports, term_errors, candidate_warnings, unintroduced_world_candidates).
    Paragraph indices everywhere follow non-empty lines including a leading '# 第X章' heading.
    """
    root = root.resolve()
    errors: list[str] = []
    candidate_warnings: list[str] = []
    reports: list[dict[str, Any]] = []
    chapter_lines, canon_cache, latest_canon, full_canon_text, max_lag = _term_canon_context(root, config)
    entries, all_needles_registered = _load_precheck_terms(root, errors, candidate_warnings)
    for idx, entry in enumerate(entries, start=1):
        _inspect_one_entry(root, config, chapter_lines, canon_cache, latest_canon, max_lag, errors, reports, idx, entry)
    unintroduced_candidates = _term_candidate_checks(root, config, all_needles_registered, full_canon_text, canon_cache, errors, candidate_warnings)
    return (reports, errors, candidate_warnings, unintroduced_candidates)

def _inspect_term_explanation(_check_exp_source, aliases, chapter_lines, computed_first, entry, errors, label, latest_canon, max_lag, rep, reports, term):
    exp = entry.get('explanation')
    errs_before = len(errors)
    if not isinstance(exp, dict):
        errors.append(f'{label}：首现于第{computed_first['chapter']}章第{computed_first['para']}段（非空行计，原文：{computed_first['line'][:40]}…），但未登记 explanation 读者解释出处。作者懂≠读者懂：请回查首现附近是否确有解释并填连续引文，或补写正文解释，或由作者本人批准 deferred 延后解释。')
        rep['status_label'] = 'unexplained'
        rep['term_errors'] = errors[errs_before:]
        reports.append(rep)
        return
    mode = exp.get('mode')
    if mode not in TERM_MODES:
        errors.append(f'{label}：explanation.mode 无效（须为 {sorted(TERM_MODES)} 之一）')
        rep['status_label'] = 'unexplained'
        rep['term_errors'] = errors[errs_before:]
        reports.append(rep)
        return
    first_ch, first_p = (computed_first['chapter'], computed_first['para'])
    if mode in {'inline', 'same_scene', 'contextual'}:
        exp_ch = exp.get('chapter')
        exp_range = norm_para_range(exp.get('paragraphs'))
        if exp_ch != first_ch:
            errors.append(f'{label}：explanation.chapter={exp_ch} 与首现章第{first_ch}章不一致（{mode} 要求首现当章就近解释；跨章才解释请改用 delayed_payoff 且须 author_approved=true）')
        elif exp_range is None:
            errors.append(f'{label}：explanation.paragraphs 非法（首现第{first_p}段）')
        else:
            p1, p2 = exp_range
            ls = chapter_lines(first_ch) or []
            tml = entry.get('max_lag_paragraphs')
            eff_lag = int(tml) if isinstance(tml, int) and tml >= 0 else max_lag
            if p1 < max(1, first_p - 2) or p2 < first_p or p2 - first_p > eff_lag or (p2 > len(ls)):
                errors.append(f'{label}：解释窗口 paragraphs={exp.get('paragraphs')} 超出首现就近范围（首现第{first_p}段，允许第{max(1, first_p - 2)}—{min(len(ls), first_p + eff_lag)}段内、且须覆盖/承接首现段）')
            else:
                window_text = '\n'.join(ls[p1 - 1:p2])
                if term not in window_text and (not any((a in window_text for a in aliases))):
                    errors.append(f'{label}：解释窗口第{p1}-{p2}段内未出现「{term}」或其别名，疑似拿无关段落充数')
        if _check_exp_source(exp):
            pass
        rep['status_label'] = 'explained' if len(errors) == errs_before else 'unexplained'
    elif mode == 'previously_explained':
        exp_ch = exp.get('chapter')
        if not isinstance(exp_ch, int) or exp_ch >= first_ch:
            errors.append(f'{label}：previously_explained 要求解释章节早于首现章第{first_ch}章，当前 chapter={exp_ch}')
        _check_exp_source(exp)
        rep['status_label'] = 'explained' if len(errors) == errs_before else 'unexplained'
    elif mode == 'deferred':
        if exp.get('author_approved') is not True:
            errors.append(f'{label}：deferred 延后解释缺少 author_approved: true（只有作者本人能批准读者暂时看不懂，模型不得自行批准）')
        ebc = exp.get('explain_by_chapter')
        if not isinstance(ebc, int) or ebc < first_ch:
            errors.append(f'{label}：deferred 必须给出 explain_by_chapter（整数且不早于首现章第{first_ch}章）')
        elif ebc < latest_canon:
            errors.append(f'{label}：延后解释期限 explain_by_chapter={ebc} 已过（当前正史已到第{latest_canon}章），仍标 deferred 未兑现；请补解释或更新为 delayed_payoff')
        rep['status_label'] = 'deferred' if len(errors) == errs_before else 'unexplained'
    elif mode == 'delayed_payoff':
        if exp.get('author_approved') is not True:
            errors.append(f'{label}：delayed_payoff（延后到后章才解释）需 author_approved: true 确认作者认可该延后策略')
        exp_ch = exp.get('chapter')
        if not isinstance(exp_ch, int) or exp_ch <= first_ch:
            errors.append(f'{label}：delayed_payoff 的 chapter 必须晚于首现章第{first_ch}章（同章解释请用 inline/same_scene/contextual）')
        else:
            exp_range = norm_para_range(exp.get('paragraphs'))
            if exp_range is not None:
                ls = chapter_lines(exp_ch) or []
                p1, p2 = exp_range
                if 1 <= p1 <= p2 <= len(ls):
                    window_text = '\n'.join(ls[p1 - 1:p2])
                    if term not in window_text and (not any((a in window_text for a in aliases))):
                        errors.append(f'{label}：delayed_payoff 解释窗口第{p1}-{p2}段内未出现「{term}」或其别名')
        _check_exp_source(exp)
        rep['status_label'] = 'explained' if len(errors) == errs_before else 'unexplained'
    rep['term_errors'] = errors[errs_before:]
    reports.append(rep)

def _inspect_one_entry(root, config, chapter_lines, canon_cache, latest_canon, max_lag, errors, reports, idx, entry):
    eid = entry.get('id') if isinstance(entry.get('id'), str) and entry.get('id') else f'_idx_{idx}'
    raw_term = entry.get('term')
    if not isinstance(raw_term, str) or not raw_term.strip():
        return
    term = raw_term.strip()
    label = f'术语「{term}」({eid})'
    status = entry.get('status', 'active')
    if status not in TERM_STATUS_VALUES:
        errors.append(f'{label}：status 须为 active 或 archived')
        status = 'active'
    aliases_raw = entry.get('aliases', [])
    if not isinstance(aliases_raw, list) or not all((isinstance(a, str) for a in aliases_raw)):
        errors.append(f'{label}：aliases 必须是字符串数组')
        aliases = []
    else:
        aliases = [a.strip() for a in aliases_raw if a.strip()]
    explain_required = entry.get('explain_required', True)
    if not isinstance(explain_required, bool):
        errors.append(f'{label}：explain_required 必须是布尔值（默认 true）')
        explain_required = True
    reader_def = entry.get('reader_definition')
    if status != 'archived' and explain_required and (not isinstance(reader_def, str) or not reader_def.strip()):
        errors.append(f'{label}：缺少 reader_definition（写给读者看的一句话通俗定义，不能只靠设定文档或术语本身）')
    excl = _compile_excludes(entry.get('exclude_patterns'), label, errors)
    computed_first: dict[str, Any] | None = None
    for ch, ls in canon_cache:
        hit = find_first_in_lines(ls, term, aliases, excl)
        if hit is not None:
            p, matched_word = hit
            computed_first = {'chapter': ch, 'para': p, 'paragraphs': [p, p], 'quote': matched_word, 'matched_word': matched_word, 'path': str(chapter_path(root, ch, config).relative_to(root)).replace('\\', '/'), 'line': ls[p - 1]}
            break
    fa = entry.get('first_appearance')
    if fa is not None:
        if not isinstance(fa, dict):
            errors.append(f'{label}：first_appearance 必须是对象')
        else:
            fa_range = norm_para_range(fa.get('paragraphs'))
            fa_quote = fa.get('quote')
            fa_src = {'chapter': fa.get('chapter'), 'path': fa.get('path'), 'paragraphs': fa.get('paragraphs'), 'quote': fa_quote}
            local_errs: list[str] = []
            if not isinstance(fa.get('chapter'), int) or fa_range is None or (not isinstance(fa_quote, str)) or (not fa_quote.strip()):
                errors.append(f'{label}：first_appearance 需含有效 chapter(int)、paragraphs([p]或[p1,p2])、非空连续 quote')
            else:
                validate_source(root, fa_src, f'{label} first_appearance', config, local_errs)
                for le in local_errs:
                    errors.append(le)
            if fa_range is None or not isinstance(fa.get('chapter'), int):
                pass
            elif computed_first is None:
                errors.append(f'{label}：标注了 first_appearance，但正史正文未检索到该术语或别名')
            elif (fa.get('chapter'), fa_range[0]) != (computed_first['chapter'], computed_first['para']):
                errors.append(f'{label}：first_appearance 与正史真实首现不符（账本写第{fa.get('chapter')}章第{fa_range[0]}段，正文实际首现于第{computed_first['chapter']}章第{computed_first['para']}段；段号按含标题非空行计）')

    def _check_exp_source(exp: dict[str, Any], min_len: int=8) -> bool:
        exp_ch = exp.get('chapter')
        exp_quote = exp.get('quote')
        exp_range = norm_para_range(exp.get('paragraphs'))
        ok = True
        if not isinstance(exp_ch, int) or exp_range is None:
            errors.append(f'{label}：explanation 需含有效 chapter(int) 与 paragraphs（[p] 或 [p1,p2]）')
            ok = False
        if not isinstance(exp_quote, str) or len(normalize_space(exp_quote)) < min_len:
            errors.append(f'{label}：explanation.quote 至少 {min_len} 字，须为正文连续原文（不能只写术语本身凑数）')
            ok = False
        if ok:
            src = {'chapter': exp_ch, 'path': exp.get('path'), 'paragraphs': exp.get('paragraphs'), 'quote': exp_quote}
            local_errs = []
            validate_source(root, src, f'{label} explanation', config, local_errs)
            if local_errs:
                for le in local_errs:
                    errors.append(le)
                ok = False
        return ok
    rep: dict[str, Any] = {'id': eid, 'term': term, 'aliases': aliases, 'explain_required': explain_required, 'reader_definition': reader_def if isinstance(reader_def, str) else '', 'intro_plan_chapter': entry.get('intro_plan_chapter'), 'first': computed_first, 'entry': entry, 'term_errors': []}
    if status == 'archived':
        rep['status_label'] = 'archived'
        reports.append(rep)
        return
    if computed_first is None:
        rep['status_label'] = 'unintroduced' if explain_required else 'exempt'
        reports.append(rep)
        return
    if not explain_required:
        rep['status_label'] = 'exempt'
        reports.append(rep)
        return
    _inspect_term_explanation(_check_exp_source, aliases, chapter_lines, computed_first, entry, errors, label, latest_canon, max_lag, rep, reports, term)
