# Fiction Memory Management

一个用于长篇小说创作的 Skill：以定稿正文为事实源，通过分层摘要、结构化账本、场景检索和原文引文校验，降低多章节创作中的遗忘、状态冲突与“虚构既有情节”。

**English summary:** A skill for continuity-aware, long-form fiction writing with evidence-backed memory, structured story state, and chapter-specific context assembly.

仓库名为 `fiction-memory-management`，安装后的 Skill 名称为 `long-novel-memory`。

## 核心能力

- **分层摘要**：按十章等固定区间组织概要，支持逐层汇总与修订后重建。
- **章节卡**：记录事件、状态变化、角色认知和伏笔变化，并保留原文出处。
- **结构化账本**：维护人物、事件、伏笔、未结关系、物品与世界设定。
- **场景化检索**：按章节、人物和关键词组装上下文，避免把整本书塞入提示词。
- **正史隔离**：区分正文事实、作者设定、未来计划、模型推测和已废弃设定。
- **连续性审校**：检查回述、时间线、人物状态、物品归属、角色认知与伏笔回收。
- **读者盲审闭环（`reader-audit`，创作后默认自动执行，也可单独审已发章节）+ 独立去味精修 Pass**：草稿通过 `check-draft` 与 `validate` 后，无需作者开口即自动生成只含前序正史与待审稿的阅读包（物理剔除大纲、设定、摘要与账本），每轮在同一消息并行交两个全新只读子代理盲读同一包（单代理默认硬时限 3 分钟、`--blind-timeout` 可调 60—300 秒，工具调用合计 ≤20 次，超时即停不重派，防预算超标），输出限字 A/B/C 报告（单条 ≤180 字/硬顶 200 字、整份 ≤3000 字），由主会话合并去重、二次裁决后局部改稿并复检，形成“双盲读→修复→再双盲读”闭环。盲审聚焦六类剧情/逻辑/结构用笔问题（含三层同义复述、关键交锋概述化、腔调割裂），纯表层文字 AI 腔移交去味精修 Pass，不在盲审轮定 C 级搁置或乱改“微动作”。**最多 3 轮、争取第 2 轮收工**（第 2 轮无新增 A 级硬伤且质检 PASS 即收，按 80/20 原则止损；每轮换新子代理、不复用会话或投喂上轮报告），loop 结束后清理临时包，再进入主会话独立的《去味精修 Pass》（通读改机器腔→复检→附 2–4 组改前/改后对照）后交付草稿。包体以 `--budget`（默认 48000 字符）硬封顶，不随总章数线性膨胀。
- **确定性校验**：检查 JSON、重复 ID、章节编号、正文连续引文及段落号区间、章节卡与事件账双写一致性、外键引用、人物 `last_appearance`、状态快照与细纲状态同步。
- **事务式入账（`promote`）**：正文、章节卡、事件账与细纲状态一次写入，漏更新角色或校验失败自动全量回滚并保留旧正文版本。
- **规划审校（`audit`）**：汇总结构校验，并提醒过期伏笔窗口、旧上下文缓存与后续细纲衔接核对清单。
- **事件分级退役与人物冷库保鲜（`supersedes` / `maintain`）**：事件支持 `durability`（`persistent` 跨章持久 / `episodic` 单章过程流水）与 `currency`（`current` / `superseded` 被新状态覆盖 / `closed` 一次性闭合）；`promote` 支持用新事件或卡顶层 `supersedes` 原子把旧事件标记为 `superseded`（只改生命周期元数据，不删 ID、不动 `status`/`fact`/`source`，外键永不悬空）。`build-context` 默认只检索 `current` 且非 `episodic` 事件、按 ID 去重，细纲或关键词明确回指 `第N章` / `EV-ID` 时定向召回；分层摘要区附全书区间摘要索引。`maintain` 幂等把人物超窗 `state_history`/`knowledge`（默认各留 20 条）与 `source_refs`（默认留 30 条）外置到 `memory/character_history/` 冷库，`validate` 自动归并冷库做外键与 `last_appearance` 校验，并对超长 `unresolved_ties`（>8）与伏笔 `notes`（>300 字）给卫生提示。
- **预算受控且防饿死的上下文组装（`build-context`）**：默认硬预算 `max_context_chars: 25000` 字符（约 1.5—1.8 万 token，较旧版 10 万字符/约 7 万 token 的全量倒包缩减约 75%）；超预算时在各板块预生成的多档无损 Markdown 版本间按价值降级（不切碎 JSON、不丢 `current_state`/上一章结尾/本章与后续细纲）。世界规则跨文件按相关度竞争小节额度（支持 `pinned_world_sections` 常驻铁律专节不受降级裁剪，附未展开目录索引），超预算各块按优先级整轮阶梯同步降级、保留快照/摘要/卡片实质内容，`writer_recent_full`（默认 2，CLI `--recent-full`）控制默认带最近 2 章正史全文供语感取样（超预算可降级回上一章结尾 1800 字并给出回读路径，`--recent-full 0` 退回旧尾段模式），`memory/world/对话风格.md` 以常驻全文块（priority=0）纳入且不与 world 块重复，卡片合并速览，事件单行紧凑格式按关键词+近期因果排序，人物保留完整 `current_state` 与近期历史。**全量能力不丢失**：`--full` 一键恢复全量原文/完整 JSON 大包，`--full-world`/`--full-recent`/`--full-events` 单独恢复某块，`--budget N` 自定义预算，`--stats` 打印各板块字数与 token 估算。拿到精简包后应按路径+段号定点 Read，禁止再全量重读所有设定/人物/正文把省下的 token 花回去。
- **新名词/术语首现解释账本（`terms.jsonl`）**：专治“设定文档里写了、模型知道，正文第一次冒出来却不解释（如星元、星兽、破限），读者看懵”。自动从正文计算真实首现位置（支持别名与防子串误伤 `exclude_patterns`），强校验首现当章就近解释引文（≥8字连续原文、段号区间、窗口含词）与读者一句话定义 `reader_definition`；跨章延后解释须作者批准（`author_approved: true`）并受兑现期限约束。配套 `terms` 命令提供账本检查、客观首现 `--autofill` 回填与草稿首现窗口预检 `--draft`；`promote` 原子合并章节卡 `new_terms` 并对未解释首现词自动回滚。
- **去 AI 味分层机检、文风锚点与三遍去味精修 Pass**：确定性退化（粗体泄漏、截断、长句复读、占位符、引号外 AI 自指）硬拦；高频 AI 腔 **9 类复核规则**（`trailer-ending` 预告钩、`em-dash-overuse` 旁白破折号密度、`dialectic-hedging-tic` 辩证腔、`calm-simile-tic` 平静比喻套句、`micro-action-tic` 微动作套尾、`narrative-exclaim-tic` 旁白感叹号刷屏、`dry-narration-tic` 抽干内心的干硬报幕体、`not-is-family-tic` 否定翻转句式家族、`dialogue-tag-pingpong` 对白提示语乒乓与夹心动作套）走“优先改写或 `--ack` 带理由放行”的摩擦门禁，配书级字面白名单 `.deslop-whitelist`；旁白与台词软提醒（含 `dialogue-written-tic` 台词书面连接/情绪自解/扎堆垫话）与细纲原句照搬只提示不卡死。人物对话去 AI 味单列精修遍（裸对白、问答不对称、遮名声线分化、`speech_example` 例句锚定），并明确禁机械长短句参差、比喻留人审（H 区）与 X 级已否决防误改清单。对话单句默认硬红线由 32 字放宽至 56 字（`max_dialogue_sentence_chars`），不再把正常迂回长句砍成电报。`flavor_score` 合并去味复核与软提示扣分（不再常年 100 分假象）；钩分 `hook_score` 默认只作参考不硬卡（`min_hook_score` 默认 `0.0`），不再因末段无感叹号扣 20 分或给 `刀/血/必须/下一个` 关键词送分，低对话占比仅轻扣。文风防自锁支持 `style_anchor_chapters` 指定早期健康正史锚点章，文风基线优先取锚点中位数，`build-context` 注入锚点原文例段（只学句段节奏与口语，禁抄情节字句）。写作流程拆写前短动作意图简纲、四档详略与单章 1–2 场主戏容量、3–6 轮裸对白与 1–2 个关键数纪律；写后先盲审剧情结构，再由主会话独立《去味精修 Pass》改表层文字，允许直写情绪与当下盘算，拒绝“把情绪全改成微动作”的过度纠偏。
- **未登录私造新词自动发现（防 AI 顺手发明“淬体液”）**：模型常会写出设定里根本没有、却听着很合理的新名词（如设定只有“淬体剂”，正文写成“淬体液”），这类词既不在设定候选词里，模型也不会主动在 `new_terms` 申报。本 skill 直接从正文用“类别后缀字+命名句式”抽取候选并比对先前正史、设定语料与术语账本；设定里没有的疑似私造词在 `promote` 默认硬拦截并整体回滚（可配 `coined_term_gate`），附带近似已有词提示；`terms --draft` 无需 `--term` 也会自动列出，`--strict-draft` 可直接报错退出。

## 安装

将本仓库中的 `SKILL.md`、`scripts/`、`references/` 和 `assets/` 复制到：

- Windows：`%USERPROFILE%\.workbuddy\skills\long-novel-memory\`
- macOS / Linux：`~/.workbuddy/skills/long-novel-memory/`

复制后的目录应直接包含 `SKILL.md`，不要多套一层仓库目录。

在 WorkBuddy 中可以这样触发：

```text
用 long-novel-memory 给当前小说初始化记忆系统
根据定稿正文补建章节卡、人物状态和伏笔账本
检索相关记忆并续写第181章（写完会自动跑读者盲审闭环）
检查这一章是否虚构了过往情节
对第22—24章已定稿正文做一次普通读者视角的盲读阅读审校
```

## 快速开始

辅助脚本仅使用 Python 标准库，不需要安装第三方依赖。

### 1. 初始化小说项目

```bash
python scripts/novel_memory.py init "/path/to/your/novel"
```

初始化只创建缺失目录和文件，不覆盖已有正文或记忆文件。已有小说应先检查目录结构，再进行非破坏性迁移。

### 2. 为下一章组装基础上下文

```bash
python scripts/novel_memory.py build-context "/path/to/your/novel" \
  --chapter 181 \
  --character CH-0001 \
  --keyword 铜符 \
  --output context/chapter_000181.md
```

可以重复传入 `--character` 和 `--keyword`。生成的上下文是检索起点，关键事实仍需回查正文（按包内路径与段号定点 Read，不要整目录全量重读）；需要全量原文包时加 `--full`，需自定义预算时加 `--budget 18000`，需单独恢复某一块时用 `--full-world` / `--full-recent` / `--full-events`。

### 3. 校验与审校记忆文件

```bash
python scripts/novel_memory.py validate "/path/to/your/novel"
python scripts/novel_memory.py audit "/path/to/your/novel"
```

`validate` 强制核对：正史与章节卡对应、章节卡与 `events.jsonl` 双写一致、引文落在标注段落内、事件/伏笔外键真实存在、人物 `last_appearance` 不落后、最新快照不含已闭合伏笔、细纲状态与正史同步，以及 **`terms.jsonl` 术语首现解释校验**（`reader_definition` 非空、首现记录与正文真值一致、解释引文与段号/就近窗口核验、`deferred` 作者批准与期限）。
`audit` 在此基础上给出非阻塞提醒：超过 `due_end` 仍未闭合的伏笔、未来 5 章进入窗口的伏笔、已定稿章节遗留的旧上下文缓存，以及后续 `planned` 细纲行速览。
校验通过不等于语义连续性完全正确。人物动机、视角可知性、跨章赛程与赛制逻辑仍需按 `references/retrieval-and-audit.md` 审校。

### 4. 事务式定稿入账（`promote-batch` 一键批量 / `promote` 单章）

**批量定稿推荐 `promote-batch`（一条命令全托管，零临时脚本）**：作者确认定稿后，只需写一份紧凑 JSON（各章 `fact`+连续原文 `quote`+可选 `summary`/`characters`/`foreshadowing`/`new_terms`/`character_profiles`/`snapshot`，字段与示例见 `references/memory-schema.md` §9.3 与 `SKILL.md`《定稿后写回》），段号定位、人物与伏笔账本同步、术语首现回填、快照、真实区间摘要、草稿清理、下一章上下文、`maintain`/`validate`/`audit` 全部自动完成，任一步失败整批字节级回滚：

```bash
python scripts/novel_memory.py promote-batch "/path/to/your/novel" \
  --input drafts/promote_batch.json
# 可选开关：--context-span N（预生成下一批上下文覆盖章数，默认 3，续写 3 章直接读 context/第A-B章_基础上下文.md） --keep-input（保留清单） --keep-drafts（保留草稿） --keep-context / --no-context
```

**单章/手工精细入账仍可用 `promote`**（默认行为与参数未改动）：先写好该章完整章节卡并更新出场人物档案（含 `last_appearance`），再执行：

```bash
python scripts/novel_memory.py promote "/path/to/your/novel" \
  --card drafts/card_000019.json \
  --chapter-file drafts/chapter_000019.md \
  --update-outline
```

默认不留 `manuscript/revisions/` 旧稿备份副本（免备份纪律）；若漏更新出场角色 `last_appearance`、章节卡 `new_terms` 未在账本登记、本章检出疑似私造未登记新名词（`coined_term_gate` 默认 `error`）或入账后 `validate` 报错（含新首现术语未解释），所有改动自动回滚。`new_terms` 既支持术语名字符串（须已在 `terms.jsonl`），也支持直接写 `{term, reader_definition, explanation}` 对象由 `promote` 一并原子合并入账。若新事件取代了旧状态事件，可在新事件（或卡片顶层）加 `"supersedes": ["EV-..."]` 让 `promote` 同事务把旧事件 `currency` 标为 `superseded`。

### 4.5 人物历史冷库与保鲜维护（`maintain`）

```bash
# 把超出窗口的 state_history/knowledge（默认留 20 条）与 source_refs（默认留 30 条）外置到 memory/character_history/
python scripts/novel_memory.py maintain "/path/to/your/novel"
# 预演（只打印将外置多少与卫生提示，不写盘）
python scripts/novel_memory.py maintain "/path/to/your/novel" --dry-run --keep 15

# 给旧事件补写事件生命周期三字段（durability/currency/supersedes，不改 fact/status/source）
python scripts/novel_memory.py maintain "/path/to/your/novel" --annotate drafts/lifecycle_annotate.json
# 只补指定章节：--annotate-chapter 12 --annotate-chapter 31
```

幂等可重复运行；`validate` 会自动合并冷库做外键与 `last_appearance` 校验。检索事件或人物早期历史时请用 `build-context --keyword` 或 Grep 定点查，不要全量 Read `events.jsonl` 或 `memory/character_history/` 文件。

### 5. 新名词/术语首现与读者解释检查（`terms`）

```bash
# 1) 查看全部已登记术语的真实首现章/段与解释核验结果（存在未解释首现等错误时退出码为 1）
python scripts/novel_memory.py terms "/path/to/your/novel"

# 2) 仅回填客观 first_appearance（绝不代填 explanation，防止假解释过关）
python scripts/novel_memory.py terms "/path/to/your/novel" --autofill

# 3) 草稿预检：查正史是否已首现过，并打印草稿首现段后 N 段窗口供判断是否解释清楚
python scripts/novel_memory.py terms "/path/to/your/novel" \
  --draft "drafts/第19章草稿.md" --chapter 19 --term 星元 --term 新造名词

# 4) 快速查某个词在正史里第一次出现在哪
python scripts/novel_memory.py terms "/path/to/your/novel" --term 星兽
```

此外 `build-context` 会自动输出「术语与名词首现解释」板块：列出尚未在正史介绍过的已登记术语、设定文档（`memory/world/*.md` 中加粗或反引号标记）里出现但正史从未用过的候选名词，以及已进入正史术语的 `reader_definition` 速查，从源头避免“写前读设定文档所以默认读者懂”。

> **设定与规范文档维护须知**（细则见 `SKILL.md`《作者反馈沉淀与设定/规范文档维护》）：
> - `world/` 内通用写作规范只写跨章节通用方法论，世界/赛事/生物规则写主题设定文件，人物身份外貌归人物档案、名词读者定义归 `terms.jsonl`、单次比分测试快照归章节卡与状态快照，严禁把规范写成带章节号与日期的补丁日记。
> - `build-context` 的 `world/` 区按 `##` 小节关键词竞争展开，且总上下文紧张时会降级为紧凑档（单文件累计 max(1100, 满配单文件预算×0.5) 字，默认 1100）或纯标题索引；单节超预算只列标题不带正文。核心写作规范须要求写前完整 Read，单节默认配置下控制在约 600—1100 字并配关键词标题（调大 world_section_budget_chars 可同步抬高满配与紧凑档容量）。
> - 上述“候选名词”正是扫 `world/*.md` 里 `**加粗**` 和 `` `反引号` `` 中的 2—8 字纯中文词生成的：非术语的强调语、条目标签与举例词请用引号“”或「」或直接不加标记，别用加粗/反引号，以免制造未登记候选词噪音（脚本也会过滤含“正史/锚点/口径/千分位/为何/什么是”等元说明标签与长句误提取的词头）。

## 记忆目录

```text
manuscript/
  chapters/                  # 定稿正文
  revisions/                 # 可选的历史版本
drafts/                      # 未定稿内容
context/                     # 章节上下文包
memory/
  project.json
  chapter_cards/             # 每章结构化章节卡
  summaries/                 # 分层摘要
  characters/                # 人物当前状态与近期历史（窗口由 maintain 维护）
  character_history/         # 人物超窗历史冷库（maintain 外置）
  events.jsonl               # 事件流水账（含 durability/currency 生命周期字段）
  foreshadowing.jsonl        # 伏笔与未结关系
  terms.jsonl                # 术语/设定名词账本（读者定义与首现解释引文）
  world/                     # 世界设定与通用写作规范（主题分层，规范只写通用通则）
  state/                     # 可选状态快照
  templates/                 # 空白模板
```

## 五类信息状态

| 状态 | 含义 | 能否作为既有事实 |
|---|---|---|
| `canon_text` | 定稿正文明确表达，具有真实原文出处 | 可以 |
| `author_setting` | 作者明确设定但正文未表达 | 可以 |
| `planned` | 大纲、草稿或未来计划 | 不可以当作过去 |
| `inferred` | 模型推断，仅供调查 | 不可以 |
| `retconned` | 已被修订废弃的历史记录 | 不可以 |

核心原则是：**允许创造新情节，但不得把无出处的新设定伪装成已经发生的正文事实。**

## 模板

`assets/templates/` 提供：

- 章节卡
- 人物档案
- 事件记录
- 伏笔与未结关系
- 术语与首现解释（`term.json`）
- 章节写作简报

初始化项目时，这些模板会复制到小说的 `memory/templates/`。

## 代码结构与运行测试

`scripts/novel_memory.py` 为薄入口（保留原 CLI 参数及 `novel_memory.<attr>` 调用兼容），核心实现拆分为 `scripts/novel_mem/` 下各业务模块（含文风基线与锚点例段模块 `style.py`、去 AI 味分层机检模块 `deslop.py`、散文指纹复核子模块 `deslop_prose.py` 与对话去味复核子模块 `deslop_dialogue.py`、纯正文盲审索引 `blind_index.py` 与生命周期/冷库模块 `lifecycle.py` 等，单文件 ≤500 行、单函数 ≤100 行）。测试按领域拆为 `scripts/test_*.py`（含去味分层专项 `test_deslop.py`、去味散文与文风锚点专项 `test_deslop_prose.py`、对话去味专项 `test_deslop_dialogue.py`），共享 fixture 与基类集中在 `scripts/nm_test_support.py`。

```bash
python -m unittest discover -s scripts -p "test_*.py" -v
```

测试覆盖非破坏性初始化、伪引文拒绝、引文段落区间校验、章节卡/事件账双写一致性、外键完整性、`last_appearance` 同步、历史快照时间语义、细纲状态同步、`truth_status` 校验与上下文标注、相关事件近期度防饿死、`pov` 字符串不拆字、人物紧凑视图、世界规则与细纲前瞻自动加载、近期原文定位优先、`promote` 成功/失败回滚/幂等性、私造新名词（如未登记“淬体液”）自动发现与 promote 回滚/豁免/近似词提示/`validate` 首现引入章定位、多章文件误传拦截、`audit` 提醒，以及术语账本全套规则（首现真值核对、就近窗口与滞后段数、跨章解释拦截、引文长度与段号范围、窗口含词防凑数、`exclude_patterns` 子串误伤与 `aliases` 别名首现、`deferred` 作者批准与逾期拦截、`delayed_payoff` 后章兑现、`--autofill` 只填客观首现不代填解释、未登记世界候选词警告/严格模式、`promote` 合并 `new_terms` 与失败回滚、`terms --draft` 首现窗口与解释句式提示、CLI 退出码）等（标准库 `unittest`）。

## 贡献

欢迎提交 Issue 和 Pull Request。修改脚本时请运行测试；修改字段规范时请同步更新模板与参考文档。不要提交私人小说正文、访问令牌或其他敏感信息。

## 许可证

本项目采用 [MIT License](LICENSE)。


## 批量续写省 token 工具（2026-12-24）

- `build-context <root> --chapters 19-21`：一次生成覆盖多章的共享上下文包（自动把本批细纲角色名与术语并入检索关键词），避免逐章重复打包。
- `check-draft <root> --draft ... [--new-term 词 ...] [--strict] [--with-validate] [--ack RULE_ID:理由 ...]`：一条命令完成自动拆章、字数/质检/去味/钩子评分、红线与私造词检查、跨章顺序术语首现验证，未过时一次列出全部超长对话原句及带段号的禁词/元话语/拉丁字母/去味定位清单（可直接局部 `Edit`，免反复 Read 草稿）。去 AI 味分四层：退化硬伤（粗体泄漏、末行截断、长句/整行复读、占位符与引号外 AI 自指）硬拦不可 ack；高频 AI 腔 9 项复核规则（`trailer-ending` 预告钩、`em-dash-overuse` 旁白破折号密度、`dialectic-hedging-tic` 辩证腔、`calm-simile-tic` 平静比喻套句、`micro-action-tic` 微动作套尾、`narrative-exclaim-tic` 旁白感叹号刷屏、`dry-narration-tic` 干硬报幕体、`not-is-family-tic` 否定翻转家族、`dialogue-tag-pingpong` 对白提示语乒乓与夹心套句：对白段 ≥20 且挂引号外 ≥4 字提示语占比 ≥0.88、夹心占比 ≥0.25）默认卡 PASS，优先改写或用 `--ack rule-id:理由`（或 `章号:rule-id:理由`）显式放行，未命中的 ack 会在报告里提醒清理；旁白句式（含 `voice-contrast` 声音轻转腔与 `dialogue-written-tic` 台词书面腔）、戏剧副词密度与细纲连续汉字重合 ≥16 字只作不改 PASS 的软提醒，续写流程须逐条三态裁决、能改优先改；对话单句默认超 56 字红线（`max_dialogue_sentence_chars` 可调，原默认 32 字放宽，只拦极端长独白，勿硬切电报句）；根目录 `.deslop-whitelist` 支持一行一个字面片段豁免对应风格匹配（不豁免硬伤、章节级报幕体分布指标与事实/字数检查）。评分口径已拆自锁：`qc_score` 不再因末段无感叹号/问号扣 20 分（低对话占比 <20% 只扣 6 分），`hook_score` 去掉 `刀/血/下一个/必须` 关键词与末段感叹号送分、默认只作参考（`min_hook_score` 默认 `0.0`，设为正值才硬卡单章与批次均分）；`flavor_score` 合并未放行去味复核扣分（每项默认扣 7）与软提示扣分（每项扣 1、上限 8），并输出 `flavor_base_score`/`deslop_flavor_penalty` 供核对。加 `--with-validate` 同次运行并合并打印 `validate` 结果（`--strict` 下 validate 有错误也返回 1）。另默认附「文风基线对照」：优先取 `project.json` `style_anchor_chapters`（如 `"1-3,7"`）指定锚点正史的中位数（无可用锚点时回退本批前最近 `style_ref_chapters`（默认 5）章），对比句长均值/标准差、段长、对话字数占比（支持中文弯引号）与感叹密度并打印容差；**默认软提醒不影响 PASS**（默认不改 PASS 但须逐条三态裁决：能局部改善节奏优先改，大战/蓄爆/密谈章保留须写明段号理由），需硬拦加 `--style-strict`（或 `project.json` `style_strict: true`），调整回退基准章数用 `--style-ref-chapters N`，关闭用 `--no-style`；配置 `style_anchor_chapters` 后 `build-context` 还会自动注入最多 2 个锚点章原文例段（只学句段节奏与口语，禁抄情节字句）。详见 `SKILL.md`《写章节默认流程》第 4、6 节、`references/memory-schema.md` §8.6—8.8 与 `references/deslop-method.md`。
- `excerpt <root> --ref 章:段[,章:起-止] [--draft 草稿...]`：按非空段号（含标题从 1 计，与盲审包一致）一次批量提取原句；给 `--draft` 时本批草稿章取草稿（标 `[稿]`），其余章自动取正史（标 `[史]`）。供盲审报告二次裁决批量核证，替代多次 Grep 或整章 Read。
- `reader-audit <root> --draft ... [--chapters A-B] [--recent-full N] [--budget 48000] [--blind-timeout 180] [--force]`（别名 `blind-review`）：生成普通读者视角盲审包（默认 `context/盲读审校包_第A-B章.md`），不读大纲、设定、摘要或任何账本；包内自带完整阅读边界、硬时限工具预算规则与报告格式规则，终端打印嵌入秒数的精简派发提示。**创作后自动执行**（也可单独审正史）：把终端打印的派发提示交给**每轮两个并行、互不串味的全新干净只读子代理**（`run_in_background: true`、`max_turns: 12`，硬时限默认 180 秒，主会话限时 `TaskOutput` 收割，超时 `TaskStop` 停止且不补派第三代理）执行盲审，主会话合并去重两份报告后二次裁决（单条 ≤180 字/顶格 200 字，主会话不 Read 盲审包），主会话用 `excerpt` 核证后二次裁决、局部修订并 `--with-validate` 复检，循环**最多 3 轮、争取第 2 轮收工**。盲审聚焦六类剧情/逻辑/结构问题，表层文字 AI 腔移交随后的 `SKILL.md` §6 去味精修 Pass 处理。详见 `SKILL.md`《写章节默认流程》第 5、6 节与 `references/retrieval-and-audit.md` §8.6。
