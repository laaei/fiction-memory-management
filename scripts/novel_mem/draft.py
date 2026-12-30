from __future__ import annotations
from typing import Any
from pathlib import Path
import json
import re
from .coined import discover_coined_terms_in_text, extract_coined_candidates
from .io import load_config, parse_draft_chapters, parse_outline_rows, read_non_empty_lines
from .deslop import format_ack_key, load_whitelist, parse_acks, scan_deslop
from .qc import auto_reader_definition, auto_term_excludes, chapter_qc_metrics, dialog_style_hints, draft_fix_items, draft_redline_issues, find_best_term_explanation
from .style import STYLE_TOLERANCE_DESC, build_style_baseline, compare_style_to_baseline, style_features_from_text

_NON_LOC_PREFIXES = ('元话语', '禁词命中', 'AI“认”字表态腔', '拉丁字母', '异常分隔线', '对话单句超', '首现设定词', '去味硬伤', '去味复核')
from .terms import inspect_terms
from .terms_match import find_first_in_lines, try_compile_excludes

def _write_draft_qc_md(write_qc_report, results, ok, avg_hook, hard_issues, min_hook=0.0):
    first_ch, last_ch = (results[0]['chapter'], results[-1]['chapter'])
    rng = f'{first_ch}' if first_ch == last_ch else f'{first_ch}—{last_ch}'
    lines_md = [f'# 第 {rng} 章草稿质检汇总（check-draft 自动生成）', '', f'> 草稿来源：{'、'.join(sorted({Path(r['path']).name for r in results}))}  ', f'> 生成状态：{('PASS（硬性项全过）' if ok else 'FAIL（见文末硬性问题清单）')}。本草稿未自动写入正史。', '', '| 章 | 标题 | 纯汉字（正文/含标题） | 对话占比 | quality_selfcheck | 去味率 | 钩子得分（星级） | 最长段汉字 | 硬性问题数 |', '|---:|---|---:|---:|---:|---:|---|---:|---:|']
    for r in results:
        m = r['metrics']
        lines_md.append(f'| {r['chapter']} | {r['title']} | {m['chars']} / {m['chars_with_title']} | {m['dialog_ratio'] * 100:.1f}% | {m['qc_score']} | {m['flavor_score']} | {m['hook_score']}（{'★' * m['hook_stars']}） | {m['longest_para_hz']} | {len(r['issues'])} |')
    mh_txt = f'钩分硬卡线 ≥{min_hook:g}' if min_hook > 0 else '钩分仅作参考，默认不硬卡（min_hook_score=0）'
    lines_md += ['', f'- 平均钩子得分：**{avg_hook}**（{mh_txt}）；硬性问题总数：**{len(hard_issues)}**。', '']
    all_tr = [tr for r in results for tr in r['term_rows']]
    if all_tr:
        lines_md += ['## 本批首现术语与解释核验', '', '| 章 | 术语 | 首现段 | 解释段 | 结论 |', '|---:|---|---:|---|---|']
        for tr in all_tr:
            lines_md.append(f'| {tr['chapter']} | {tr['term']} | {tr['first_p']} | {tr.get('exp_p', '—')} | {tr['status']} |')
        lines_md.append('')
    sw_all = [(r['chapter'], w) for r in results for w in r.get('style_warnings') or []]
    if sw_all:
        lines_md += ['## 文风基线偏离提醒（须逐条裁决：合理可改优先局部改，特殊章型保留或误报写明段号理由；默认不改 PASS）', '']
        lines_md.extend((f'- 第{ch}章：{w}' for ch, w in sw_all))
        lines_md.append('')
    rv_all = [(r['chapter'], rv) for r in results for rv in ((r.get('deslop') or {}).get('reviews') or [])]
    if rv_all:
        lines_md += ['## 去AI味复核项（review_required）', '']
        for ch, rv in rv_all:
            st = f'已按 --ack 放行（理由：{rv["ack_reason"]}）' if rv['acked'] else '未放行（须改写或补 --ack）'
            lines_md.append(f'- 第{ch}章 `{rv["rule_id"]}` {rv["label"]}（{rv["extra"]}）：{st}；定位：' + '；'.join(rv['locs'][:4]))
        lines_md.append('')
    lines_md += ['## 硬性问题与修订清单', '']
    if hard_issues:
        lines_md.extend((f'- {x}' for x in hard_issues))
    else:
        lines_md.append('- 无。字数、质检、去味、钩子与红线脚本指标全部达标。')
    lines_md.append('')
    write_qc_report.parent.mkdir(parents=True, exist_ok=True)
    write_qc_report.write_text('\n'.join(lines_md), encoding='utf-8')

def _format_style_block(results, style_baseline, style_strict_eff, no_style):
    if no_style:
        return ['文风基线对照：已用 --no-style 跳过。']
    if not style_baseline:
        return ['文风基线对照：本批起始章之前无正史正文，暂无法建立基线（跳过）。']
    b = style_baseline['median']
    chs = style_baseline['chapters']
    rng = f'第{chs[0]}章' if len(chs) == 1 else f'第{chs[0]}—{chs[-1]}章'
    mode = '硬拦模式，--style-strict 生效偏离计失败' if style_strict_eff else '软提醒模式，偏离默认不改 PASS，但须逐条三态裁决'
    src_note = '指定锚点正史' if style_baseline.get('source') == 'anchor' else '最近正史'
    out = [f'文风基线对照：{src_note}{rng}中位数（{mode}）——句长 {b["avg_sent_len"]:.1f}±{b["sent_len_sd"]:.1f}，段长 {b["avg_para_len"]:.1f}，引号内对白 {b["dialog_ratio"] * 100:.1f}%，感叹 {b["exclaim_per_100"]:.2f}/百字']
    for r in results:
        f = r.get('style_feats') or {}
        sw = r.get('style_warnings') or []
        tag = '贴合' if not sw else f'{len(sw)} 项偏离'
        out.append(f'  第{r["chapter"]}章：句长 {f.get("avg_sent_len", 0):.1f}±{f.get("sent_len_sd", 0):.1f} | 段长 {f.get("avg_para_len", 0):.1f} | 引号内对白 {f.get("dialog_ratio", 0) * 100:.1f}% | 感叹 {f.get("exclaim_per_100", 0):.2f} -> {tag}')
        for w in sw:
            out.append(f'    · {"[硬性问题]" if style_strict_eff else "[提醒]"} {w}')
    out.append('  ' + STYLE_TOLERANCE_DESC)
    return out


def _format_deslop_blocks(results, unused_acks=None) -> list[str]:
    out: list[str] = []
    rv_all = [(r['chapter'], rv) for r in results for rv in ((r.get('deslop') or {}).get('reviews') or [])]
    if rv_all:
        out.append('去AI味复核项（review_required：优先局部改写；确属有意修辞或误报时用 --ack rule-id:理由 或 --ack 章号:rule-id:理由 放行，理由会写进摘要与质检报告）：')
        for ch_n, rv in rv_all[:20]:
            st = f"已 ack 放行（理由：{rv['ack_reason']}）" if rv['acked'] else '未放行'
            out.append(f"  - 第{ch_n}章 {rv['rule_id']} {rv['label']}（{rv['extra']}）[{st}]")
            for loc in rv['locs'][:4]:
                out.append(f'      · {loc}')
        if len(rv_all) > 20:
            out.append(f'  …其余 {len(rv_all) - 20} 章复核项省略（改完上方项再复检即刷新）')
    ds_all = [(r['chapter'], h) for r in results for h in (r.get('deslop_hints') or [])]
    if ds_all:
        out.append(f'去AI味软提醒（共 {len(ds_all)} 条，不改 PASS，但须逐条裁决：有效可改与细纲照搬优先局部改后复检；保留/误报写明段号理由，勿把有效修辞或直写情绪硬改成微动作）：')
        for ch_n, h in ds_all[:24]:
            out.append(f'  - 第{ch_n}章 {h}')
        if len(ds_all) > 24:
            out.append(f'  …其余 {len(ds_all) - 24} 条软提醒略')
    wl_skips = sum(int(((r.get('deslop') or {}).get('stats') or {}).get('whitelisted_skips') or 0) for r in results)
    if wl_skips:
        out.append(f'字面白名单已豁免 {wl_skips} 处复核/软提醒匹配（不豁免字数、元话语、项目禁词与退化硬伤）。')
    if unused_acks:
        out.append('未命中任何复核项的 --ack（下次运行请删除，避免留成默认豁免）：' + '；'.join(unused_acks))
    return out


def _format_draft_stdout(results, summary, ok, hard_issues, avg_hook, min_c, max_c, max_dlg, suggestions_out, write_qc_report, declared_new, style_baseline=None, style_strict_eff=False, no_style=False, unused_acks=None, min_hook=0.0):
    out_lines = [f'check-draft：{len(results)} 章（{', '.join((str(c) for c in summary['chapters']))}）  {('PASS 全过' if ok else f'FAIL 硬性问题 {len(hard_issues)} 项')}', '章 | 汉字(正文/含题) | 对话% | 质检 | 去味 | 钩分(星) | 最长段字 | 问题']
    for r in results:
        m = r['metrics']
        out_lines.append(f'{r['chapter']} | {m['chars']}/{m['chars_with_title']} | {m['dialog_ratio'] * 100:.1f}% | {m['qc_score']} | {m['flavor_score']} | {m['hook_score']}({m['hook_stars']}★) | {m['longest_para_hz']} | {len(r['issues'])}')
    hook_note = f'钩分线≥{min_hook:g}' if min_hook > 0 else '钩分仅参考不硬卡'
    out_lines.append(f'平均钩子 {avg_hook}（{hook_note}）；字数要求 {min_c}—{max_c} 纯汉字；对话单句超 {max_dlg} 字红线（默认56，只拦极端长独白，勿为压字数硬切短句；低对话占比仅轻扣质检分）。')
    out_lines.extend(_format_style_block(results, style_baseline, style_strict_eff, no_style))
    dh_all = [(r['chapter'], h) for r in results for h in (r.get('dialog_hints') or [])]
    if dh_all:
        out_lines.append(f'对白AI腔软提醒（共 {len(dh_all)} 条，不改 PASS，但须逐条裁决：逗号长链排比/规则播报/客套汇报能改则按段号局部改口语；角色原声或有意设计保留须写段号理由，勿硬拼长句）：')
        for ch_n, h in dh_all[:30]:
            out_lines.append(f'  - 第{ch_n}章 {h}')
        if len(dh_all) > 30:
            out_lines.append(f'  …其余 {len(dh_all) - 30} 条略')
    out_lines.extend(_format_deslop_blocks(results, unused_acks))
    tr_all = [(r['chapter'], tr) for r in results for tr in r['term_rows']]
    if tr_all:
        out_lines.append('首现术语：')
        for ch_n, tr in tr_all:
            st = '解释OK' if tr['status'] == 'ok' else '【缺解释】'
            ex = f' 解释段{tr.get('exp_p')}' if tr['status'] == 'ok' else ''
            out_lines.append(f'  第{ch_n}章「{tr['term']}」首现段{tr['first_p']}{ex} {st}')
    meta_hard = [f'第{r["chapter"]}章：{iss}' for r in results for iss in r['issues'] if not iss.startswith(_NON_LOC_PREFIXES)]
    if min_hook > 0 and avg_hook < min_hook:
        meta_hard.append(f'批次平均钩子 {avg_hook} < {min_hook:g}')
    if meta_hard:
        out_lines.append(f'指标与规则问题（{len(meta_hard)} 条）：')
        for h in meta_hard[:12]:
            out_lines.append(f'  - {h}')
        if len(meta_hard) > 12:
            out_lines.append(f'  …其余 {len(meta_hard) - 12} 条指标问题省略（改完上方项复检即刷新）')
    fix_all = [(r['chapter'], x) for r in results for x in r.get('fix_items') or []]
    if fix_all:
        out_lines.append(f'逐条定位清单（共 {len(fix_all)} 条，列前 80；段号含标题从1计，可按段号+原句片段直接局部 Edit，不必重读草稿全文）：')
        for ch_n, item in fix_all[:80]:
            out_lines.append(f'  - 第{ch_n}章 {item}')
        if len(fix_all) > 80:
            out_lines.append(f'  …其余 {len(fix_all) - 80} 条已省略（先改完上方项再复检一次）')
    new_cnt = sum((len(r['new_terms']) for r in results))
    if suggestions_out is not None and (new_cnt or declared_new):
        out_lines.append(f'new_terms 预填建议（{new_cnt} 词）已写入：{suggestions_out}（定稿前核对 reader_definition 一句话定义即可）')
    elif new_cnt:
        sugg_compact = {str(r['chapter']): r['new_terms'] for r in results if r['new_terms']}
        out_lines.append(f'new_terms 预填 JSON（{new_cnt} 词，免落盘，核对 reader_definition 后直接并入章节卡）：')
        out_lines.append(json.dumps(sugg_compact, ensure_ascii=False))
    if write_qc_report is not None:
        out_lines.append(f'完整质检报告已落盘：{write_qc_report}')
    return '\n'.join(out_lines) + '\n'

def _check_chapter_terms(lines, ch_num, max_lag, t_reports, entries_by_name, declared_new, prior_lines, batch_introduced_registered, new_terms_sugg, term_rows) -> tuple[list[str], list[str]]:
    term_issues: list[str] = []
    term_fixes: list[str] = []
    check_targets: list[tuple[str, list[str], list[str], dict[str, Any] | None, bool]] = []
    for r in t_reports:
        entry = r['entry']
        if entry.get('status') == 'archived' or not entry.get('explain_required', True):
            continue
        check_targets.append((r['term'], list(r['aliases']), list(entry.get('exclude_patterns') or []), entry, True))
    for t in declared_new:
        if t not in entries_by_name and all((t != x[0] for x in check_targets)):
            check_targets.append((t, [], [], None, False))
    for term, aliases, excl_list, entry, registered in check_targets:
        if term in batch_introduced_registered:
            continue
        comp = try_compile_excludes(excl_list)
        prior_hit = find_first_in_lines(prior_lines, term, aliases, comp)
        d_hit = find_first_in_lines(lines, term, aliases, comp)
        effective_excl = list(excl_list)
        exp = None
        if registered:
            if prior_hit is not None or d_hit is None:
                continue
        else:
            need_auto = prior_hit is not None or d_hit is None
            if not need_auto and d_hit[0] == 1 and lines[0].startswith('#'):
                need_auto = True
            if not need_auto:
                exp = find_best_term_explanation(lines, term, aliases, d_hit[0], max_lag, ch_num)
                if exp is None:
                    need_auto = True
            if need_auto:
                genuine_prior_standalone = False
                for l in prior_lines:
                    if l.startswith('#'):
                        continue
                    for rxm in re.finditer(re.escape(term), l):
                        k = rxm.start()
                        left_ch = l[k - 1] if k > 0 else ''
                        if not '一' <= left_ch <= '龥':
                            genuine_prior_standalone = True
                            break
                    if genuine_prior_standalone:
                        break
                if genuine_prior_standalone:
                    continue
                ae_excl, ae_hit, ae_exp = auto_term_excludes(term, lines, prior_lines, max_lag, ch_num, aliases)
                if ae_hit is None or ae_exp is None:
                    continue
                effective_excl, d_hit, exp = (ae_excl, ae_hit, ae_exp)
        first_p = d_hit[0]
        if exp is None:
            exp = find_best_term_explanation(lines, term, aliases, first_p, max_lag, ch_num)
        if exp is None:
            term_issues.append(f'首现设定词「{term}」首现于第{first_p}段，但{max_lag}段窗口内未检出合格解释句，请补解释')
            term_fixes.append(f'段{first_p} 首现词「{term}」{max_lag}段窗口内缺解释句，需在附近补一两句通俗说明')
            term_rows.append({'term': term, 'chapter': ch_num, 'first_p': first_p, 'status': 'missing_explanation'})
        else:
            pr = exp['paragraphs']
            pr_str = str(pr[0]) if len(pr) == 1 else f'{pr[0]}-{pr[1]}'
            term_rows.append({'term': term, 'chapter': ch_num, 'first_p': first_p, 'exp_p': pr_str, 'status': 'ok'})
            if not registered:
                obj: dict[str, Any] = {'term': term, 'reader_definition': auto_reader_definition(term, exp), 'explanation': exp}
                if effective_excl:
                    obj['exclude_patterns'] = effective_excl
                new_terms_sugg.append(obj)
        batch_introduced_registered.add(term)
        for a in aliases:
            batch_introduced_registered.add(a)
    return term_issues, term_fixes


def _check_draft_one_chapter(root, config, min_c, max_c, max_dlg, max_lag, qc_min_score, t_reports, entries_by_name, declared_new, canon_all_lines, prior_draft_lines, batch_introduced_registered, prior_batch_coined, results, hard_issues, chd, style_baseline=None, style_strict_eff=False, no_style=False, ack_map=None, whitelist=None, outline_rows=None, used_ack_keys=None):
    ch_num = chd['chapter']
    lines = chd['lines']
    m = chapter_qc_metrics(lines, min_c, max_c)
    issues: list[str] = list(draft_redline_issues(lines, config, max_dlg))
    if m['chars'] < min_c or m['chars'] > max_c:
        issues.append(f'纯汉字 {m['chars']} 超出 {min_c}—{max_c} 区间')
    if m['qc_score'] < qc_min_score:
        issues.append(f'quality_selfcheck 得分 {m['qc_score']} < {qc_min_score}（AI味{m['qc_ai_hits']}，对话比{m['dialog_ratio']}，末钩{m['hook_end_signals']}）')
    min_hook = float(config.get('min_hook_score', 0.0))
    if min_hook > 0 and m['hook_score'] < min_hook:
        issues.append(f'章末钩子得分 {m['hook_score']} < {min_hook:g}（{m['hook_stars']}星，min_hook_score 硬卡已开启）')
    prior_lines = list(canon_all_lines) + prior_draft_lines
    new_terms_sugg: list[dict[str, Any]] = []
    term_rows: list[dict[str, Any]] = []
    t_iss, t_fix = _check_chapter_terms(lines, ch_num, max_lag, t_reports, entries_by_name, declared_new, prior_lines, batch_introduced_registered, new_terms_sugg, term_rows)
    des = scan_deslop(lines, config, chapter=ch_num, ack_map=ack_map, whitelist=whitelist, outline_rows=outline_rows, used_ack_keys=used_ack_keys)
    review_pen = (sum(1 for rv in des['reviews'] if not rv['acked']) * float(config.get('deslop_review_flavor_penalty', 7))) if config.get('deslop_review_strict', True) else 0.0
    soft_pen = min(float(config.get('deslop_soft_flavor_cap', 8)), float(len(des['soft_hints'])))
    fl_pen = round(review_pen + soft_pen, 1)
    m['flavor_base_score'] = m['flavor_score']
    m['deslop_flavor_penalty'] = fl_pen
    m['flavor_score'] = round(max(0.0, m['flavor_score'] - fl_pen), 1)
    unacked_n = sum(1 for rv in des['reviews'] if not rv['acked'])
    if m['flavor_score'] < 85.0:
        issues.append(f"去味率 {m['flavor_score']} < 85（基础{m['flavor_base_score']}-去味复核/软提示扣{fl_pen}，未放行复核{unacked_n}项）")
    issues.extend(t_iss + des['hard_issues'] + des['review_issues'])
    fix_items = (draft_fix_items(lines, config, max_dlg, m, per_chapter_cap=50) + t_fix + des['hard_fix_items'])[:65]
    ch_text = '\n'.join(lines)
    raw_words = {it['word'] for it in extract_coined_candidates(ch_text, config)}
    hard_c, _ = discover_coined_terms_in_text(root, ch_text, config, extra_registered=declared_new, allow_words=sorted(prior_batch_coined), exclude_prior_chapter=ch_num)
    for item in hard_c:
        w = item.get('word', '')
        sim = item.get('similar_registered') or []
        msg = f'疑似私造未登记词「{w}」' + (f'（近似已有：{'、'.join(sim[:3])}）' if sim else '')
        issues.append(msg)
        hard_issues.append(f'第{ch_num}章 {msg}')
    prior_batch_coined |= raw_words
    sf, sw = compare_style_to_baseline('\n'.join(lines), style_baseline) if (style_baseline and not no_style) else (style_features_from_text('\n'.join(lines)), [])
    if style_strict_eff and not no_style:
        issues.extend('文风偏离基线：' + w for w in sw)
    results.append({'chapter': ch_num, 'title': chd['title'], 'path': chd['path'], 'metrics': m, 'issues': issues, 'term_rows': term_rows, 'new_terms': new_terms_sugg, 'fix_items': fix_items, 'style_feats': sf, 'style_warnings': sw, 'dialog_hints': dialog_style_hints(lines), 'deslop': {'reviews': des['reviews'], 'stats': des['stats']}, 'deslop_hints': des['soft_hints']})
    prior_draft_lines.extend(lines)

def run_check_draft(root: Path, draft_paths: list[Path], extra_new_terms: list[str] | None=None, min_chars: int | None=None, max_chars: int | None=None, max_dialog_chars: int | None=None, qc_min_score: int=85, write_qc_report: Path | None=None, suggestions_out: Path | None=None, with_validate: bool=False, style_ref_chapters: int | None=None, style_strict: bool | None=None, no_style: bool=False, acks: list[str] | None=None) -> tuple[dict[str, Any], str]:
    root = root.resolve()
    config = load_config(root)
    ack_map = parse_acks(acks)
    whitelist = load_whitelist(root, config)
    outline_rows = parse_outline_rows(root)
    used_ack_keys: set[tuple[int | None, str]] = set()
    chapters = parse_draft_chapters(draft_paths)
    min_c = int(config.get('min_chinese_chars', 2000)) if min_chars is None else int(min_chars)
    max_c = int(config.get('max_chinese_chars', 3000)) if max_chars is None else int(max_chars)
    max_dlg = int(config.get('max_dialogue_sentence_chars', 56)) if max_dialog_chars is None else int(max_dialog_chars)
    max_lag = max(0, int(config.get('term_explanation_max_lag_paragraphs', 10)))
    t_reports, t_errs, _, _ = inspect_terms(root, config)
    entries_by_name: dict[str, dict[str, Any]] = {}
    for r in t_reports:
        entries_by_name[r['term']] = r
        for a in r['aliases']:
            entries_by_name.setdefault(a, r)
    ms_dir = root / 'manuscript' / 'chapters'
    canon_cache: list[tuple[int, list[str]]] = []
    if ms_dir.is_dir():
        for p in sorted(ms_dir.glob('*.md')):
            if p.stem.isdigit():
                canon_cache.append((int(p.stem), read_non_empty_lines(p)))
    canon_cache.sort(key=lambda x: x[0])
    declared_new = [t.strip() for t in extra_new_terms or [] if t and t.strip()]
    results: list[dict[str, Any]] = []
    hard_issues: list[str] = []
    batch_introduced_registered: set[str] = set()
    prior_draft_lines: list[str] = []
    prior_batch_coined: set[str] = set()
    canon_all_lines: list[str] = []
    for _, ls in canon_cache:
        canon_all_lines.extend(ls)
    style_strict_eff = (not no_style) and (bool(style_strict) if style_strict is not None else bool(config.get('style_strict', False)))
    before_ch = min((ch['chapter'] for ch in chapters), default=1)
    style_baseline = None if no_style else build_style_baseline(root, config, before_ch, ref_chapters=style_ref_chapters)
    for chd in chapters:
        _check_draft_one_chapter(root, config, min_c, max_c, max_dlg, max_lag, qc_min_score, t_reports, entries_by_name, declared_new, canon_all_lines, prior_draft_lines, batch_introduced_registered, prior_batch_coined, results, hard_issues, chd, style_baseline=style_baseline, style_strict_eff=style_strict_eff, no_style=no_style, ack_map=ack_map, whitelist=whitelist, outline_rows=outline_rows, used_ack_keys=used_ack_keys)
    hard_issues = []
    for r in results:
        for iss in r['issues']:
            hard_issues.append(f'第{r['chapter']}章：{iss}')
    avg_hook = round(sum((r['metrics']['hook_score'] for r in results)) / max(1, len(results)), 1)
    min_hook = float(config.get('min_hook_score', 0.0))
    if min_hook > 0 and avg_hook < min_hook:
        hard_issues.append(f'批次平均钩子 {avg_hook} < {min_hook:g}')
    ok = not hard_issues
    used_sorted = sorted(used_ack_keys, key=lambda x: (x[0] or 0, x[1]))
    unused_sorted = sorted((k for k in ack_map if k not in used_ack_keys), key=lambda x: (x[0] or 0, x[1]))
    unused_labels = [f'{format_ack_key(k)}（{ack_map[k]}）' for k in unused_sorted]
    summary = {'ok': ok, 'min_hook_score': min_hook, 'chapters': [r['chapter'] for r in results], 'chapter_results': results, 'hard_issues': hard_issues, 'avg_hook_score': avg_hook, 'style_baseline': style_baseline, 'style_strict': style_strict_eff, 'deslop_acks_used': [{'scope': format_ack_key(k), 'reason': ack_map[k]} for k in used_sorted], 'deslop_unused_acks': unused_labels}
    if suggestions_out is not None:
        sugg_map = {str(r['chapter']): r['new_terms'] for r in results}
        suggestions_out.parent.mkdir(parents=True, exist_ok=True)
        suggestions_out.write_text(json.dumps(sugg_map, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if write_qc_report is not None:
        _write_draft_qc_md(write_qc_report, results, ok, avg_hook, hard_issues, min_hook=min_hook)
    report = _format_draft_stdout(results, summary, summary['ok'], hard_issues, avg_hook, min_c, max_c, max_dlg, suggestions_out, write_qc_report, declared_new, style_baseline=style_baseline, style_strict_eff=style_strict_eff, no_style=no_style, unused_acks=unused_labels, min_hook=min_hook)
    if with_validate:
        from .validate import validate_project
        v_err, v_warn = validate_project(root)
        summary['validate_errors'] = v_err
        summary['validate_warnings'] = v_warn
        summary['ok'] = bool(summary['ok']) and not v_err
        report += f'validate 合并检查：{len(v_err)} 错误，{len(v_warn)} 警告\n'
        for e in v_err[:5]:
            report += f'  错误：{e[:180]}\n'
        for w in v_warn[:5]:
            report += f'  警告：{w[:180]}\n'
        if not v_err and v_warn:
            report += '  （仍有警告未清零，定稿盲审前请核对消除）\n'
    return (summary, report)
