from __future__ import annotations
from pathlib import Path
import argparse
import json
import sys

def build_parser() -> argparse.ArgumentParser:
    from .constants import APP_DESCRIPTION
    parser = argparse.ArgumentParser(description=APP_DESCRIPTION)
    subparsers = parser.add_subparsers(dest='command', required=True)
    init_parser = subparsers.add_parser('init', help='初始化目录和模板，不覆盖已有文件')
    init_parser.add_argument('root', type=Path)
    validate_parser = subparsers.add_parser('validate', help='校验JSON结构、双写一致性、外键、引文段落、状态与细纲同步')
    validate_parser.add_argument('root', type=Path)
    promote_parser = subparsers.add_parser('promote', help='事务式把定稿章写入正史、章节卡和事件账（漏更新角色或校验失败自动回滚）')
    promote_parser.add_argument('root', type=Path)
    promote_parser.add_argument('--card', type=Path, required=True, help='已填写完整的事件与引文的章节卡 JSON 路径')
    promote_parser.add_argument('--chapter-file', type=Path, help='单章定稿正文 Markdown 文件；省略则使用已存在的正史正文')
    promote_parser.add_argument('--update-outline', action='store_true', help='同时将 outlines/ 中该章 draft/planned 状态改为 canon_text')
    promote_parser.add_argument('--allow-unupdated-characters', action='store_true', help='跳过出场角色 last_appearance 必须更新到本章的检查（仅限纯路人章）')
    promote_parser.add_argument('--allow-coined-terms', action='append', default=[], help='本次入账临时豁免的疑似新造词（可重复传；须作者知情同意，仅本次有效，真设定仍须补 terms.jsonl 与解释）')
    audit_parser = subparsers.add_parser('audit', help='运行 validate 并输出伏笔窗口、旧缓存与后续细纲衔接审校提醒')
    audit_parser.add_argument('root', type=Path)
    mt_parser = subparsers.add_parser('maintain', help='人物超窗历史/认知/出处外置冷库（幂等），并报告超长未结牵挂与伏笔备注')
    mt_parser.add_argument('root', type=Path)
    mt_parser.add_argument('--keep', type=int, help='主档保留最近 N 条 state_history 与 knowledge（默认 project.json character_history_keep=20）')
    mt_parser.add_argument('--keep-refs', type=int, help='主档保留最近 N 条去重 source_refs（默认 project.json character_source_refs_keep=30）')
    mt_parser.add_argument('--dry-run', action='store_true', help='只预演报告不写入任何文件')
    mt_parser.add_argument('--character', action='append', default=[], help='只整理指定人物ID（可重复传）')
    context_parser = subparsers.add_parser('build-context', help='按章节、人物和关键词组装基础上下文（含世界规则与后续细纲前瞻）')
    context_parser.add_argument('root', type=Path)
    context_parser.add_argument('--chapter', type=int, help='起始章节号（与 --chapters 二选一；--chapters 19-21 时自动取 19）')
    context_parser.add_argument('--chapters', type=str, help='批量章节区间，如 19-21（一次打包共用人物/世界/细纲/事件上下文）')
    context_parser.add_argument('--end-chapter', type=int, help='批量结束章号（等价于 --chapters 起始-end）')
    context_parser.add_argument('--character', action='append', default=[])
    context_parser.add_argument('--keyword', action='append', default=[])
    context_parser.add_argument('--outline-lookahead', type=int, help='向后收录多少章细纲行（默认取 project.json outline_lookahead=5）')
    context_parser.add_argument('--full-character-history', action='store_true', help='输出人物完整 JSON 历史（默认只输出当前状态+最近几条）')
    context_parser.add_argument('--output', type=Path)
    context_parser.add_argument('--force', action='store_true', help='允许覆盖已生成的上下文文件')
    context_parser.add_argument('--budget', type=int, help='本包字符预算硬上限（默认取 project.json max_context_chars=30000；传 0 表示不限预算）')
    context_parser.add_argument('--full', action='store_true', help='恢复全量模式：整篇世界规则+最近正文全文+完整卡片/事件/快照 JSON，且默认不设预算上限（除非另传 --budget）')
    context_parser.add_argument('--full-world', action='store_true', help='世界规则整篇全量加载（其余板块仍走紧凑与预算）')
    context_parser.add_argument('--full-recent', action='store_true', help='最近 recent_raw_chapters 章正文全量加载（其余板块仍走紧凑）')
    context_parser.add_argument('--full-events', action='store_true', help='相关事件输出完整 JSON（其余板块仍走紧凑）')
    context_parser.add_argument('--world', action='append', default=[], help='只纳入指定世界设定文件（文件名或不含.md的文件名，可重复传）')
    context_parser.add_argument('--max-events', type=int, help='覆盖相关事件收录条数上限')
    context_parser.add_argument('--max-loops', type=int, help='覆盖活跃伏笔收录条数上限')
    context_parser.add_argument('--stats', action='store_true', help='打印上下文体积、估算 token 与各板块字符数')
    terms_parser = subparsers.add_parser('terms', help='术语首现与读者解释账本检查、草稿首现预检与客观首现回填')
    terms_parser.add_argument('root', type=Path)
    terms_parser.add_argument('--draft', type=Path, help='检查草稿文件中的首现新词并打印首现段及后续窗口原文')
    terms_parser.add_argument('--chapter', type=int, help='配合 --draft 指定草稿拟对应的章节号（仅作报告标注）')
    terms_parser.add_argument('--term', action='append', default=[], help='额外检查的术语（可重复传）；不加 --draft 时查它在正史真实首现，加 --draft 时强制纳入首现预检')
    terms_parser.add_argument('--autofill', action='store_true', help='仅为账本中缺失 first_appearance 的条目回填客观首现（绝不自动填写或编造 explanation）')
    terms_parser.add_argument('--strict-draft', action='store_true', help='配合 --draft：草稿含未登记首现词、无解释信号高风险词或自动检出的疑似私造新名词时返回退出码 1')
    terms_parser.add_argument('--json', action='store_true', help='以 JSON 输出术语账本检查结果')
    cd_parser = subparsers.add_parser('check-draft', aliases=['draft-check'], help='一体化草稿预检：自动拆章算字数/质检/去味/钩子/红线/顺序术语首现/私造词，并生成 new_terms 建议')
    cd_parser.add_argument('root', type=Path)
    cd_parser.add_argument('--draft', type=Path, nargs='+', required=True, help='草稿路径（可多文件单章，也可单文件多章自动按标题拆章）')
    cd_parser.add_argument('--new-term', action='append', default=[], help='额外检查的候选设定新词（可重复传；自动生成 new_terms 建议 JSON）')
    cd_parser.add_argument('--min-chars', type=int, help='纯汉字下限（默认 project.json min_chinese_chars=2000）')
    cd_parser.add_argument('--max-chars', type=int, help='纯汉字上限（默认 project.json max_chinese_chars=3000）')
    cd_parser.add_argument('--max-dialog-chars', type=int, help='对话单句字数上限（默认 project.json max_dialogue_sentence_chars=32）')
    cd_parser.add_argument('--qc-min-score', type=int, default=85, help='quality_selfcheck 内嵌达标分（默认 85）')
    cd_parser.add_argument('--write-qc-report', type=Path, help='把完整 Markdown 质检报告直接写到指定路径（无需模型手写表格）')
    cd_parser.add_argument('--suggestions-out', type=Path, help='把各章 new_terms 建议 JSON 写到指定文件')
    cd_parser.add_argument('--strict', action='store_true', help='存在硬性问题时返回退出码 1')
    cd_parser.add_argument('--json', action='store_true', help='额外以 JSON 输出完整摘要（默认只输出紧凑文本报告）')
    ra_parser = subparsers.add_parser('reader-audit', aliases=['blind-review'], help='生成普通读者视角盲读审校包（只含正史正文与待审稿，物理排除大纲/设定/账本；须配干净子代理使用）')
    ra_parser.add_argument('root', type=Path)
    ra_parser.add_argument('--draft', type=Path, nargs='+', help='待审草稿路径（单章多文件或单文件多章自动拆章；与 --chapters 二选一）')
    ra_parser.add_argument('--chapters', type=str, help='两种用法：配合 --draft 只审其中某几章；单独传则直接盲审正史已有章节如 19-21')
    ra_parser.add_argument('--recent-full', type=int, default=4, help='附带待审起点前最近几章正史全文（默认 4；传 0 则不附全文只给证据与速览）')
    ra_parser.add_argument('--budget', type=int, default=48000, help='盲审包字符预算硬上限（默认 48000，包体不随总章数线性膨胀；传 0 表示不限预算）')
    ra_parser.add_argument('--output', type=Path, help='盲审包输出路径（默认 context/盲读审校包_第N章.md 或 第A-B章.md）')
    ra_parser.add_argument('--force', action='store_true', help='允许覆盖同名盲审包文件')
    ra_parser.add_argument('--json', action='store_true', help='额外以 JSON 输出白名单路径与子代理派发提示')
    return parser

def _cmd_init(args: argparse.Namespace) -> int:
    from .io import init_project
    for message in init_project(args.root):
        print(message)
    return 0

def _cmd_validate(args: argparse.Namespace) -> int:
    from .validate import validate_project
    errors, warnings = validate_project(args.root)
    for warning in warnings:
        print(f'警告：{warning}')
    for error in errors:
        print(f'错误：{error}')
    if errors:
        print(f'校验失败：{len(errors)} 个错误，{len(warnings)} 个警告')
        return 1
    print(f'校验通过：0 个错误，{len(warnings)} 个警告')
    return 0

def _cmd_promote(args: argparse.Namespace) -> int:
    from .promote import promote_chapter
    card_p = args.card if args.card.is_absolute() else args.root.resolve() / args.card
    chap_p = None
    if args.chapter_file is not None:
        chap_p = args.chapter_file if args.chapter_file.is_absolute() else args.root.resolve() / args.chapter_file
    for message in promote_chapter(args.root, card_p, chap_p, args.update_outline, args.allow_unupdated_characters, allow_coined_terms=args.allow_coined_terms):
        print(message)
    return 0

def _cmd_maintain(args: argparse.Namespace) -> int:
    from .lifecycle import maintain_project
    for message in maintain_project(args.root, keep=args.keep, keep_refs=args.keep_refs, dry_run=args.dry_run, character_ids=args.character):
        print(message)
    return 0

def _cmd_audit(args: argparse.Namespace) -> int:
    from .audit import audit_project
    errors, warnings, advisories = audit_project(args.root)
    for warning in warnings:
        print(f'警告：{warning}')
    for error in errors:
        print(f'错误：{error}')
    if advisories:
        print('审校与衔接提醒：')
        for item in advisories:
            print(f'  · {item}')
    if errors:
        print(f'审校未通过：{len(errors)} 个错误，{len(warnings)} 个警告')
        return 1
    print(f'基础校验通过：0 个错误，{len(warnings)} 个警告；另有 {len(advisories)} 条审校提示供核对')
    return 0

def _cmd_build_context(args: argparse.Namespace) -> int:
    from .context_build import build_context
    from .context_sections import _top_level_section_sizes
    from .io import estimate_tokens, parse_chapter_spec
    if args.chapter is None and (not args.chapters):
        raise ValueError('build-context 需指定 --chapter N 或 --chapters A-B')
    content = build_context(args.root, parse_chapter_spec(args.chapters)[0] if args.chapters else args.chapter, args.character, args.keyword, outline_lookahead=args.outline_lookahead, full_character_history=args.full_character_history, full=args.full, budget=args.budget, full_world=args.full_world, full_recent=args.full_recent, full_events=args.full_events, only_world=args.world, max_events=args.max_events, max_loops=args.max_loops, batch_end=parse_chapter_spec(args.chapters)[-1] if args.chapters else args.end_chapter)
    if args.output:
        output = args.output
        if not output.is_absolute():
            output = args.root.resolve() / output
        if output.exists() and (not args.force):
            raise ValueError(f'输出已存在：{output}；如需覆盖请使用 --force')
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding='utf-8')
        print(f'已生成：{output}（{len(content)} 字符，估算约 {estimate_tokens(content)} tokens）')
    else:
        print(content)
    if args.stats:
        for title, size in _top_level_section_sizes(content):
            print(f'  {size:>6} 字符 | {title}')
    return 0

def _cmd_check_draft(args: argparse.Namespace) -> int:
    from .draft import run_check_draft
    summary, report = run_check_draft(args.root, args.draft, extra_new_terms=args.new_term, min_chars=args.min_chars, max_chars=args.max_chars, max_dialog_chars=args.max_dialog_chars, qc_min_score=args.qc_min_score, write_qc_report=args.write_qc_report, suggestions_out=args.suggestions_out)
    print(report)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    if args.strict and (not summary['ok']):
        return 1
    return 0

def _cmd_terms(args: argparse.Namespace) -> int:
    from .io import load_config, read_non_empty_lines
    from .terms import autofill_first_appearance, inspect_terms
    from .terms_match import find_first_in_lines
    from .terms_report import check_draft_terms, format_terms_report
    root = args.root.resolve()
    config = load_config(root)
    if args.autofill:
        _, msgs = autofill_first_appearance(root)
        for m in msgs:
            print(m)
    if args.draft is not None:
        draft_p = args.draft if args.draft.is_absolute() else root / args.draft
        report = check_draft_terms(root, draft_p, args.term, args.chapter)
        print(report)
        if args.strict_draft and ('【高风险】' in report or '（未登记 terms.jsonl！）' in report or '【疑似私造新名词未处理】' in report):
            return 1
        return 0
    reports, term_errors, cand_warnings, _ = inspect_terms(root, config)
    for t in args.term:
        clean = t.strip()
        if not clean or any((r['term'] == clean or clean in r['aliases'] for r in reports)):
            continue
        first_hit = None
        ms_dir = root / 'manuscript' / 'chapters'
        for p in sorted(ms_dir.glob('*.md')) if ms_dir.is_dir() else []:
            if p.stem.isdigit():
                hit = find_first_in_lines(read_non_empty_lines(p), clean, [], [])
                if hit is not None:
                    first_hit = (int(p.stem), hit[0], read_non_empty_lines(p)[hit[0] - 1])
                    break
        if first_hit:
            print(f'[临时查询-未登记账本] 「{clean}」正史首现于第{first_hit[0]}章第{first_hit[1]}段：{first_hit[2][:90]}')
        else:
            print(f'[临时查询-未登记账本] 「{clean}」在正史正文中尚未出现。')
    if args.json:
        compact = [{k: v for k, v in r.items() if k != 'entry'} for r in reports]
        print(json.dumps({'terms': compact, 'errors': term_errors, 'candidate_warnings': cand_warnings}, ensure_ascii=False, indent=2))
    else:
        print(format_terms_report(reports, term_errors, cand_warnings))
    return 1 if term_errors else 0

def _cmd_reader_audit(args: argparse.Namespace) -> int:
    from .blind import build_reader_audit_pack
    info = build_reader_audit_pack(args.root, draft_paths=args.draft, chapters_spec=args.chapters, recent_full=args.recent_full, budget=args.budget)
    out_p: Path | None = None
    if args.output is not None:
        out_p = args.output if args.output.is_absolute() else args.root.resolve() / args.output
    else:
        ch_tag = f'第{info['first_chapter']}章' if info['first_chapter'] == info['last_chapter'] else f'第{info['first_chapter']}-{info['last_chapter']}章'
        out_p = args.root.resolve() / 'context' / f'盲读审校包_{ch_tag}.md'
    if out_p.exists() and (not args.force):
        raise ValueError(f'盲审包已存在：{out_p}；如需覆盖请加 --force，或直接读取该路径')
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(info['content'], encoding='utf-8')
    dispatch = f'你是只读审校员，从现在起做一个普通追更读者。第一步请完整 Read 盲读审校包：{out_p.resolve()}\n严格遵守包内阅读边界节：严禁打开 memory/（含设定集、章节卡、人物档案、事件/伏笔/术语账本）、outlines/、项目根目录设定文档（如选题创作总案）、context/ 下其他上下文包以及未列入待审清单的其他草稿。阅读顺序：先顺读包内前情时间轴、最近全文、前情速览与待审稿全文，凭第一感记下直觉疑点，再查跨章证据附录。包外 Grep 查正史原文时，path 参数只准用 {info['canon_grep_dir']}（绝不准设为项目根目录），且只用 output_mode=content、head_limit≤25、上下文行≤1；确需 Read 时只准读待审起点之前的正史章节并带 offset/limit（limit≤20），严禁整章通读，更不准把晚于读者边界的章节当已知信息。按包内报告格式节直接在回复里输出 A/B/C 三级读者盲审报告：保留①位置段号短引②读者第一感受③查证依据④修改方向四要素，但每条总字数≤180字、硬顶200字（标题≤18字、引文≤18字且不堆多段引文、②≤35字一句话、③≤45字、④≤40字只给一个改法），总评≤60字、整份≤3000字；真实疑点鼓励多列条数，但严禁写推理过程、连续反问、二选一长方案或重复背景，同源疑点合并成一条列多个段号。不要创建或修改任何文件。读完审完你的任务即结束。'
    st = info.get('pack_stats', {})
    print(f'已生成盲读审校包：{out_p.resolve()}（{info['chars']} 字符，约 {info['estimated_tokens']} tokens；预算上限 {args.budget if args.budget > 0 else "不限"}）')
    print(f'内容构成：前序正史 {info['prior_canon_count']} 章（最近全文 {len(info['recent_full_chapters'])} 章）；逐章速览 {st.get('digest_chapters', 0)} 章；首末原句对照 {st.get('overview_anchors', 0)} 组；高信号补证原句 {st.get('detail_quotes', 0)} 条；零命中候选词 {len(info.get('zero_hit_candidates', []))} 个。')
    print('物理排除核对：脚本只读取前序正史正文、目标草稿与文件名位数配置；未读取大纲、设定集、章节卡或任何账本。')
    print('【干净子代理派发提示（复制给新 Agent / 新会话即可）】')
    print(dispatch)
    print('工作流提醒：创作后默认自动进入“盲审→主会话二次裁决修订→check-draft/validate 复检→新一轮盲审”闭环；最多 3 轮、争取第 2 轮收工（第 2 轮无新增 A 级硬伤且质检 PASS 即收）。每轮须换全新只读子代理，loop 结束后统一删除盲审包。')
    if args.json:
        print(json.dumps({'pack_path': str(out_p.resolve()), 'chars': info['chars'], 'budget': args.budget, 'pack_stats': st, 'zero_hit_candidates': info.get('zero_hit_candidates', []), 'whitelist_paths': info['whitelist_paths'], 'canon_grep_dir': info['canon_grep_dir'], 'dispatch_prompt': dispatch}, ensure_ascii=False, indent=2))
    return 0

def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    handlers = {'init': _cmd_init, 'validate': _cmd_validate, 'promote': _cmd_promote, 'maintain': _cmd_maintain, 'audit': _cmd_audit, 'build-context': _cmd_build_context, 'check-draft': _cmd_check_draft, 'draft-check': _cmd_check_draft, 'terms': _cmd_terms, 'reader-audit': _cmd_reader_audit, 'blind-review': _cmd_reader_audit}
    try:
        handler = handlers.get(args.command)
        if handler is None:
            return 1
        return handler(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f'错误：{exc}', file=sys.stderr)
        return 1
