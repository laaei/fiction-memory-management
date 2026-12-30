from __future__ import annotations
from typing import Any
from pathlib import Path

from .io import chapter_path, estimate_tokens, load_config, parse_chapter_spec, parse_draft_chapters, read_non_empty_lines
from .blind_index import build_chapter_digests, build_evidence_rows, clean_title, date_tags, discover_anchors

DEFAULT_AUDIT_BUDGET = 48000


def _block_size(lines: list[str]) -> int:
    return sum(len(x) + 1 for x in lines)


def _take_lines(rows: list[str], quota: int) -> tuple[list[str], int]:
    picked: list[str] = []
    used = 0
    for row in rows:
        cost = len(row) + 1
        if used + cost > quota:
            continue
        picked.append(row)
        used += cost
    return picked, used


def _block_lines_for_recent(canon_files: dict[int, Path], prior_lines: dict[int, list[str]], nums: list[int]) -> list[str]:
    out = [f'## 二、最近 {len(nums)} 章正史全文（模拟读者刚追完的前情；`[段N]` 为定位标注，段号含标题）', '']
    if not nums:
        out.append('（未附最近正史全文，可按第〇节纪律定点回查更早正史）')
    for n in nums:
        out.append(f'### 正史来源：{canon_files[n]}')
        for idx, ln in enumerate(prior_lines[n], 1):
            out.append(f'[段{idx}] {ln}')
        out.append('')
    return out


def _target_lines(target_chapters: list[dict[str, Any]]) -> list[str]:
    out = ['## 四、待审稿件全文（普通读者接下来要读到的文字；`[段N]` 为定位标注）', '']
    for t in target_chapters:
        out.append(f'### 待审：第{t["chapter"]}章《{clean_title(t["title"], t["chapter"])}》（来源文件：{t["path"]}）')
        for idx, ln in enumerate(t['lines'], 1):
            out.append(f'[段{idx}] {ln}')
        out.append('')
    return out


def _load_targets(root: Path, config: dict[str, Any], draft_paths: list[Path] | None, chapters_spec: str | None) -> list[dict[str, Any]]:
    if draft_paths:
        resolved = [(Path(p) if Path(p).is_absolute() else root / Path(p)).resolve() for p in draft_paths]
        parsed = parse_draft_chapters(resolved)
        if chapters_spec:
            allowed = set(parse_chapter_spec(chapters_spec))
            targets = [d for d in parsed if d['chapter'] in allowed]
        else:
            targets = sorted(parsed, key=lambda d: d['chapter'])
        if not targets:
            raise ValueError('待审草稿里没有解析到目标章节')
        return targets
    if chapters_spec:
        targets = []
        for n in parse_chapter_spec(chapters_spec):
            cp = chapter_path(root, n, config).resolve()
            if not cp.is_file():
                raise ValueError(f'正史正文不存在，无法盲审：{cp}')
            lines = read_non_empty_lines(cp)
            raw_title = lines[0] if lines and lines[0].startswith('#') else f'第{n}章'
            targets.append({'chapter': n, 'title': raw_title, 'lines': lines, 'path': str(cp)})
        return targets
    raise ValueError('reader-audit 需指定 --draft 草稿文件，或 --chapters A-B 审校正史正文')


def _boundary_lines(root: Path, canon_dir_abs: str, first_target: int, last_target: int, target_nums: set[int], prior_nums: list[int], digits: int, budget: int, blind_timeout: int = 180) -> list[str]:
    blind_timeout = max(60, min(300, int(blind_timeout)))
    hard_stop_left = 60 if blind_timeout >= 120 else 30
    prior_desc = f'第 1 章到第 {prior_nums[-1]} 章（共 {len(prior_nums)} 章前序正史）' if prior_nums else '（本批之前暂无前序正史）'
    sample_name = f'{1:0{digits}d}.md'
    max_prior = prior_nums[-1] if prior_nums else 0
    rng = f'第 {first_target} 章' + (f'至第 {last_target} 章' if last_target != first_target else '')
    return [
        '# 普通读者视角盲读审校包（只含正史正文与待审稿，零创作后台设定）', '',
        '## 〇、身份与阅读边界（最高优先级铁律）', '',
        '你现在不是作者、不是大纲师，而是一个从第一章一路追读到这里的**普通读者兼小说审校员**。你对世界、人物、名词、赛程的全部认知，只能来自**本包内正史原文、定点回查到的前序正史原句，以及待审稿件本身**。', '',
        '**严禁打开、Grep 或引用以下作者后台材料：**',
        f'- `{root / "memory"}`（含 `world/` 设定集、人物档案 JSON、章节卡 `chapter_cards/`、事件账 `events.jsonl`、伏笔账 `foreshadowing.jsonl`、术语账本 `terms.jsonl`、摘要与快照）；',
        f'- `{root / "outlines"}`（细纲、后续剧情规划、伏笔拟定真相 `true_meaning`）；',
        '- 项目根目录下任何设定/总案/大纲类文档（如《选题创作总案》《大纲总索引》等）以及 README 说明文件；',
        f'- `{root / "context"}` 下除**本盲审包文件本身**以外的任何上下文包；',
        '- 下方“待审稿件”清单以外的其他草稿文件。', '',
        '**定点查证纪律（防串味 + 防上下文膨胀，务必遵守）：**',
        f'- Grep 查正史时，`path` **必须直接设为** `{canon_dir_abs}`，**绝不允许设为项目根目录** `{root}`；',
        '- Grep 只用 `output_mode: "content"`，`head_limit` 设 15—25，上下文参数 `-A`/`-B`/`-C` 不超过 1；优先搜 2—4 个具体专名/规则词的或关系（如 `休战|停赛|静养`），禁止用 `.*`、`第.章` 等宽泛正则批量捞整章；',
        f'- 确需 Read 回查时，只准读正史目录下章号**严格小于 {first_target}** 的文件（`{digits}` 位数字命名，如 `{sample_name}`，最大前序章号 {max_prior}），且必须带 `offset` 与 `limit`（`limit` ≤ 20 行），**严禁不带 limit 通读整章**；注意 `[段N]` 是非空行序号（含标题），不等于 Read 物理行号；',
        f'- 若正史目录里存在章号 ≥ {first_target} 但不在本次待审清单中的文件（例如回审旧章时目录里已有后续章节），**不得把其内容当作读者已知信息**；',
        '- **顺序纪律**：先顺读本包第一至四节（前情时间轴、最近全文、前情速览、待审稿全文），读待审稿时凭第一感记下所有“愣一下”的疑点，**最后**再去查第五节证据附录与定点回查，避免先入为主；',
        f'- **硬时限与工具预算铁律（防超支，优先级高于把疑点查全）**：你的硬时限为 {blind_timeout} 秒（若派发词另给秒数以派发词为准），全部 Read+Grep 工具调用合计不超过 20 次，其中包外 Grep+Read 合计不超过 8 次。前段用 1—2 次带足 limit 的 Read 读完本包主体并记直觉疑点，中段只对 A 级候选做定点回查；一旦进入剩余最后 {hard_stop_left} 秒或工具次数将尽，**立即停止一切新的 Read/Grep**，按已读内容直接在最终回复里输出报告，严禁再补查。没查完的疑点宁可不列或标“未复核”放 B 级，也绝不超时。', '',
        '**判断诚实纪律：**',
        '- 不许用“作者后面可能会解释”“这是伏笔吧”替正文开脱，也不准把脑补设定当正史；',
        '- 引用正史事实必须给出 `第X章 + 段号 + 连续原文短引`（段号按非空行含标题从 1 计）；包内证据引文的首尾 `…` 只是同段截短标记，抄入报告时去掉首尾 `…` 即为连续原文；查不到写“前文未查到交代”，不要断言绝对没写。', '',
        f'- 本批待审范围：{rng}（本批章号：{", ".join(str(n) for n in sorted(target_nums))}）。',
        f'- 读者前情边界：普通读者在读本批之前，只看过**{prior_desc}**。包体字符预算上限：{budget if budget > 0 else "不限"}。',
        '',
    ]


def _checklist_lines() -> list[str]:
    return [
        '## 六、盲读审校清单与报告格式', '',
        '**审校顺序**：先按第〇节顺序冷读完待审稿并记下直觉疑点，再翻第五节证据附录与定点 Grep/Read 逐条查证。严禁只凭附录对号入座而跳过自己的第一感。', '',
        '重点抓这六类读者最能直接感觉到的毛病（纯表层文字 AI 腔移交去味精修 Pass，不在此定级，见下方移交说明）：',
        '1. **名词与设定**：有没有突然冒出来的陌生专有名词、人名、地名、机构名、功法/器物/药名？首现时读者知不知道它是什么、干什么用？已知名词的表现/威力/限制与正史前文是否一致？（先对照 5.1 零命中候选词清单逐一过筛。）',
        '2. **人物与知情**：有没有凭空出现却被当熟人、旧识或死敌对待的角色？人物称呼、口吻、关系、立场与前几章像不像同一个人？角色有没有说出/做出“按正文他此刻不可能知道”的事？',
        '3. **时间、赛程与因果数字**：对照第一节时间轴与 5.3 规则/数字原句，查日期、“昨晚/前天/三天后”是否对得上；比分、积分、名次、轮次、分组、赛制规则有没有前后打架或未交代就改口；伤势几天了、能不能上场是否合理；力量吨位、速度、百分比换算算得对不对。',
        '4. **空间、道具、身体状态与单场局部因果连续性**：人物上一段在哪、下一段瞬移没有？前段已收起/交出/丢下的道具文件武器下段又凭空回到手里？跳过必要中间动作旁白直接盖章结果，或一句话内态度毫无动机翻转？伤的是左肩还是右肩、上一章还麻不麻这一章就好了？',
        '5. **逻辑人性与叙事视角**：角色的行为动机在现实权责、利害和人情上说得通吗？有没有前一句刚发生、后一句当没发生？有没有跳出第三人称限知突然写别人的内心独白，或角色替作者念设定说明书？',
        '6. **拖垮节奏的叙事用笔与整体文风割裂**：只抓三种真正伤剧情结构的用笔——①三层同义复述（台词说一遍、旁白翻译潜台词一遍、心理再总结一遍，信息零增量、情绪原地打转）；②关键交锋被压成一句概述总结，没有动作/台词来回；③叙述腔调与前几章正史判若两书（如突然换人称视角、整章满篇吆喝喊单）。单次有效比喻、直写情绪与短盘算不是毛病；别替作者改核心胜负或揭底时机。', '',
        '**表层文字 AI 腔移交说明（不做 A/B/C 定级）**：句式对仗、词藻套话、旁白感叹号多、连接词少/干硬报幕体、微动作词频、破折号密度、预告口号等纯文字表层问题，归机器分层机检与主会话独立《去味精修 Pass》专责处理。LLM 盲审员对 AI 腔天然钝感，且 C 级会在第 2 轮收工时被搁置；若让你随手提“把情绪改成垂眼/攥拳”，反而制造新的 AI 腔。若冷读时仍觉得某几处文字机器腔极重，最多在报告最末尾加一行 `附：刺眼文字坐标`，只列 1—3 处 `第X章段N + ≤15字原句短引`，不写修改建议、不占 A/B/C 条数。',
        '',
        '**报告输出格式（直接在最终回复里给结构化清单，不要新建任何报告文件）**：',
        '按三级分类列出（没有问题的级别写“无”，不要硬凑假条数；但真实疑点鼓励多列、条数不设上限，宁可多写 10 条 150 字的短意见，也不要写 3 条 500 字的长分析）：',
        '- **A 级·确证穿帮或首现漏交代**：正文内部/与正史原文明确矛盾，或设定性名词首现完全没解释、道具逻辑断裂。',
        '- **B 级·读者疑惑与悬念边界**：读到这里读者会愣神/困惑，但可能是作者故意埋的悬念——写出读者卡在哪一步即可。',
        '- **C 级·出戏与结构用笔硌硬**：网络梗跳戏、视角偷跑、像旁白硬塞规则、成段三层同义复述、关键交锋被概述、腔调与正史判若两书等（跳过中间动作导致看不懂因果的单场断层按影响归 A 或 B；纯句式/词藻/感叹号/破折号等表层文字问题移交去味精修 Pass，不列 C）。', '',
        '**交报告时限铁律**：严格在派发词给定硬时限（默认 180 秒，硬区间 60—300 秒）内交报告；剩余最后 60 秒或工具次数将尽时立即停查输出，交报告优先于查证完整性。',
        '**篇幅硬上限（防主会话上下文被长报告淹没重点，违反即不合格）**：',
        '- **每条总字数 ≤180 字，绝对硬顶 200 字**（含编号标题与①②③④全部文字）；**纯读者总评 ≤60 字**；整份报告控制在 3000 字以内。',
        '- 结构不变，四要素分项限额：编号+一句话标题 ≤18 字（只写核心结论）；`① 位置` 写 `第X章 段N`（同源合并最多列 3 个段号）+ **至多 1 处连续短引（≤18 字）**，其余段号只给号不贴引文；`② 读者第一感受` **1 句话 ≤35 字**；`③ 查证依据` **≤45 字**（`第X章段N` + ≤15 字短引，或“前文未查到交代”）；`④ 具体修改方向` **1 句话 ≤40 字**，只给一个推荐修补思路（不替作者写后续大纲）。',
        '- **严禁的冗余**：禁止连贴 3—4 段原文引文；禁止连续反问与情绪铺陈；禁止把查证推理过程写进报告（推理留给自己，只给结论+坐标）；禁止“二选一”双方案长篇对比、后果推演或替写整段对白；禁止②③重复复述①里的原句。同一根因引发的多处表现**合并成 1 条并列出各段号**，不要拆成多条各写一遍背景。', '',
        '每条格式（可紧凑排成一段，不必每项换行）：`A1. 结论标题｜① 位置（段号+1处短引）｜② 读者第一感受｜③ 查证依据｜④ 修改方向`。',
        '压缩示范（153字，合格密度）：`A2. 休战死线与补赛窗口重叠｜① 第24章段47、53、58（“十月十七日到二十日午夜”）｜② 死卡四天不签字，却又演“抢窗口测绿线放行”，像人为安排主角掉分。｜③ 第19章段4、第20章段6均为到期复查放行，前文无“测绿线提前解禁”规矩。｜④ 改为“先休48小时观察、每日复评，未回绿线续休至20日”。`',
        '最后加一句**纯读者总评（≤60 字）**：只看正史正文，这批稿读起来顺不顺、最出戏或最想弃书的是哪一处。', '',
    ]


def _evidence_fixed_blocks(ev: dict[str, Any], zero_hit: list[str]) -> tuple[list[str], list[str], list[str], list[str]]:
    zh_lines: list[str] = []
    for i in range(0, len(zero_hit), 6):
        zh_lines.append('- ' + '、'.join(f'「{w}」' for w in zero_hit[i:i + 6]))
    part_a = [
        '## 五、跨章原句证据速查附录（纯正文抽取原句，先冷读待审稿再查本附录）', '',
        '以下引文均为对应正史段落的**连续原文子串**（首尾 `…` 表示同段内截短，非模型概括改写）；段号含标题。各小节在预算内择优收录，未入包事实可按第〇节纪律定点 Grep 查证。', '',
        '### 5.1 正史零命中候选词（待审稿出现而前序正史全文零命中；含普通词组可能，请对照首现段核验是否漏解释）', '',
    ] + (zh_lines or ['- （未检出高纯度零命中候选词）']) + [
        '', '### 5.2 锚点首现/末次原句对照（广覆盖：核对名词是否早已出现、首现解释、末次立场与状态；最近全文已见第二节）', '',
    ]
    mid53 = ['', '### 5.3 规则/数字/状态/关系高信号原句补证（先保证各锚点至少 1 条，再补第 2 条）', '']
    ro = ev['recent_only']
    ro_lines = ['- ' + '、'.join(f'「{w}」' for w in ro[i:i + 12]) for i in range(0, min(len(ro), 36), 12)]
    tail54 = ['', '### 5.4 仅在最近全文章节命中的锚点（第二节全文已含，不重复摘录）', ''] + (ro_lines or ['- 无']) + ['']
    return part_a, mid53, tail54, ro_lines


def _assemble_budgeted(fixed: dict[str, list[str]], tl_groups: list[tuple[int, str]], digests: list[tuple[int, int, str]], ev: dict[str, Any], budget: int) -> tuple[str, dict[str, int]]:
    tl_cands = [line for _, line in tl_groups]
    b1_head = ['## 一、正史紧凑时间牌轴（按章分组摘自正文时间原词，优先覆盖距待审最近的章节）', '']
    b3_head = ['## 三、更早正史逐章原句速览（非最近全文的较早章节，各抽 1 句正文代表原句，非模型改写摘要；按预算择优收录）', '']
    ev_a, ev_b, ev_tail, _ = fixed['ev_parts']
    core_blocks = [fixed['b0'], b1_head, fixed['b2'], b3_head, fixed['b4'], ev_a, ev_b, ev_tail, fixed['b6']]
    core_size = sum(_block_size(b) for b in core_blocks) - 1
    if budget > 0 and budget < core_size + 40:
        raise ValueError(f'--budget {budget} 过小：最近正史全文+待审稿全文+规则边界等固定核心已需约 {core_size} 字符。请调大 --budget，或调小 --recent-full。')
    avail = (budget - core_size) if budget > 0 else 10**12
    tl_cands_asc = list(reversed(tl_cands))
    tl_rows, tl_used = _take_lines(tl_cands, int(avail * 0.16))
    tl_set = set(tl_rows)
    tl_ordered = [line for line in tl_cands_asc if line in tl_set]
    dig_order = sorted(digests, key=lambda x: (-x[1], -x[0]))
    dig_picked: list[tuple[int, int, str]] = []
    dg_used = 0
    dg_quota = int(avail * 0.22)
    for item in dig_order:
        cost = len(item[2]) + 1
        if dg_used + cost <= dg_quota:
            dig_picked.append(item)
            dg_used += cost
    dig_rows = [x[2] for x in sorted(dig_picked, key=lambda x: x[0])]
    ev_avail = max(0, avail - tl_used - dg_used)
    ov_rows, ov_used = _take_lines(ev['overview'], int(ev_avail * 0.56))
    dt_rows, _ = _take_lines(ev['details'], max(0, ev_avail - ov_used))
    all_lines = (
        fixed['b0'] + b1_head + tl_ordered + fixed['b2'] + b3_head + dig_rows + fixed['b4']
        + ev_a + ov_rows + ev_b + dt_rows + ev_tail + fixed['b6']
    )
    content = '\n'.join(all_lines)
    stats = {'timeline_groups': len(tl_rows), 'digest_chapters': len(dig_rows), 'overview_anchors': len(ov_rows), 'detail_quotes': len(dt_rows)}
    return content, stats


def build_reader_audit_pack(root: Path, draft_paths: list[Path] | None = None, chapters_spec: str | None = None, recent_full: int = 4, budget: int = DEFAULT_AUDIT_BUDGET, blind_timeout: int = 180) -> dict[str, Any]:
    """Assemble a reader-blind audit pack with bounded O(1) context size and extractive canon evidence.

    Reads ONLY manuscript/chapters/*.md (plus project.json numeric/file config) and target drafts.
    Never reads outlines/, memory/world/, terms.jsonl, foreshadowing.jsonl, chapter cards or character files.
    """
    root = root.resolve()
    config = load_config(root)
    digits = int(config.get('chapter_digits', 6))
    budget = int(budget)
    blind_timeout = max(60, min(300, int(blind_timeout)))
    ms_dir = root / 'manuscript' / 'chapters'
    canon_files: dict[int, Path] = {}
    if ms_dir.is_dir():
        for p in sorted(ms_dir.glob('*.md')):
            if p.stem.isdigit():
                canon_files[int(p.stem)] = p.resolve()
    target_chapters = _load_targets(root, config, draft_paths, chapters_spec)
    first_target = min(t['chapter'] for t in target_chapters)
    last_target = max(t['chapter'] for t in target_chapters)
    target_nums = {t['chapter'] for t in target_chapters}
    prior_nums = sorted(n for n in canon_files if n < first_target)
    recent_full = max(0, int(recent_full))
    recent_nums = prior_nums[-recent_full:] if recent_full else []
    recent_set = set(recent_nums)
    earlier_nums = [n for n in prior_nums if n not in recent_set]
    canon_dir_abs = str(ms_dir.resolve())
    prior_lines = {n: read_non_empty_lines(canon_files[n]) for n in prior_nums}
    b0 = _boundary_lines(root, canon_dir_abs, first_target, last_target, target_nums, prior_nums, digits, budget, blind_timeout=blind_timeout)
    b2 = _block_lines_for_recent(canon_files, prior_lines, recent_nums)
    b4 = _target_lines(target_chapters)
    b6 = _checklist_lines()
    fixed_core_size = sum(_block_size(b) for b in (b0, b2, b4, b6)) - 1
    if budget > 0 and budget < fixed_core_size + 2500:
        raise ValueError(f'--budget {budget} 过小：最近全文+待审稿+阅读边界固定核心约需 {fixed_core_size} 字符。请调大 --budget 或减小 --recent-full。')
    prior_chapters = [
        {'num': n, 'title': clean_title(prior_lines[n][0] if prior_lines[n] and prior_lines[n][0].startswith('#') else '', n), 'lines': prior_lines[n], 'text': '\n'.join(prior_lines[n])}
        for n in prior_nums
    ]
    anc = discover_anchors(target_chapters, prior_chapters)
    ev = build_evidence_rows(prior_chapters, recent_set, anc['matched'])
    digests = build_chapter_digests(prior_chapters, earlier_nums, anc['matched'])
    tl_groups = []
    for i in range(0, len(prior_nums), 5):
        chunk = prior_nums[i:i + 5]
        body = '；'.join(f'第{n}章 ' + ('/'.join(date_tags(prior_lines[n])) or '未检出日月牌') for n in chunk)
        label = f'第{chunk[0]}章' if chunk[0] == chunk[-1] else f'第{chunk[0]}—{chunk[-1]}章'
        if chunk[0] == chunk[-1]:
            body = '/'.join(date_tags(prior_lines[chunk[0]])) or '未检出日月牌'
        tl_groups.append((chunk[-1], f'- {label}：{body}'))
    tl_groups.reverse()
    part_a, mid53, tail54, ro_lines = _evidence_fixed_blocks(ev, anc['zero_hit'])
    content, stats = _assemble_budgeted(
        {'b0': b0, 'b2': b2, 'b4': b4, 'b6': b6, 'ev_parts': (part_a, mid53, tail54, ro_lines)},
        tl_groups, digests, ev, budget,
    )
    return {
        'content': content, 'chars': len(content), 'estimated_tokens': estimate_tokens(content),
        'first_chapter': first_target, 'last_chapter': last_target, 'prior_canon_count': len(prior_nums),
        'recent_full_chapters': recent_nums,
        'whitelist_paths': [str(canon_files[n]) for n in prior_nums] + sorted({str(t['path']) for t in target_chapters}),
        'canon_grep_dir': canon_dir_abs, 'budget': budget, 'blind_timeout': blind_timeout, 'zero_hit_candidates': anc['zero_hit'], 'pack_stats': stats,
    }
