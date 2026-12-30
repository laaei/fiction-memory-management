# 记忆结构与字段规范

## 1. 目录约定

```text
manuscript/
  chapters/000001.md             # 定稿正文
  revisions/                     # 默认不创建（免备份纪律，不留旧稿归档）
drafts/                          # 未定稿内容，不进入正史
context/                         # 为具体章节组装的临时上下文
memory/
  project.json                   # 项目配置
  chapter_cards/000001.json      # 每章结构化记忆
  summaries/
    000001-000010.md
    000001-000100.md
  characters/CH-0001.json        # 人物当前状态与近期历史（由 maintain 控制窗口）
  character_history/             # 人物超窗历史冷库（maintain 外置，validate 自动归并校验）
    CH-0001.json
  events.jsonl                   # 每行一个事件（含生命周期标记；检索用工具/Grep，勿全量 Read）
  foreshadowing.jsonl            # 每行一个伏笔或未结关系
  terms.jsonl                    # 每行一个设定性术语/名词（记录读者定义与首现解释出处）
  world/                         # 世界设定与通用写作规范（主题分文件，职责分层不混写；维护纪律见下文说明）
  state/000180.json              # 可选：某章结束时的世界状态快照
  templates/                     # 初始化时复制的空白模板
```

保留原有正文路径时，在 `project.json` 增加路径映射，不强制迁移原稿。所有JSON文件使用UTF-8。

## 2. 信息状态

- `canon_text`：定稿正文明确表达的事实，必须有真实原文出处。
- `author_setting`：作者明确设定但正文未表达的事实，必须指向设定文档或记录作者确认日期。
- `planned`：大纲、草稿和未来计划，不得回述为已发生。
- `inferred`：模型推断，只可作为调查线索，不进入正式创作上下文的事实区。
- `retconned`：曾经有效但已被修订废弃，保留用于版本追踪，不再作为当前事实。

“确定存在”“角色声称”“角色误判”是不同维度。用 `status` 表示事实来源，用认知记录表示角色看法。

## 3. 出处对象

```json
{
  "chapter": 37,
  "path": "manuscript/chapters/000037.md",
  "paragraphs": [118, 124],
  "quote": "这半块铜符你收好，别让他知道。"
}
```

`quote` 必须是正文中的连续原文，可保留标点；校验时忽略空白差异。不得用省略号拼接。`author_setting` 改用设定文档路径和定位信息，不伪造章节号。

**`paragraphs` 唯一编号约定（强校验）**：按正文 Markdown 文件的**非空行从 1 开始编号，文件首行 `# 第X章` 标题也计为第 1 段**（文件无标题行时自然从正文第 1 行计）。支持 `[p]` 单段或 `[p1, p2]` 区间。`validate` 不仅检查引文出现在文件中，还强制检查引文**确实落在标注的段落区间内**，杜绝“引文是真的、段号是瞎填的”。

## 4. 章节卡

章节卡由定稿正文直接抽取，包含：

- `chapter`：整数章节号，与六位文件名一致。
- `title`、`status`：章节标题与记忆状态。
- `summary`：通常100至300字，以完整表达因果为准，不机械限制。
- `pov`、`time_start`、`time_end`、`location`。
- `participants`：稳定实体ID数组。
- `events`：本章事件数组，事件ID建议为 `EV-000037-01`。**必须与 `memory/events.jsonl` 双写一致**：同一事件 ID 在章节卡与全局事件账中的 `status`、`fact`、`source` 必须完全相同；本章每个 `canon_text` 全局事件也都必须出现在本章章节卡 `events` 中；卡内事件的 `source.chapter` 必须等于本章号（`promote` 会自动对齐）。
- `state_changes`：变化前后的字段及来源事件ID。
- `knowledge_changes`：知道、误解、怀疑、遗忘等认知变化。
- `foreshadowing_changes`：伏笔的埋设、推进、回收或废弃。
- `new_terms`：本章在正史中**首次引入**的设定性名词数组（默认 `[]`）。元素可以是字符串（该词须已作为 `term` 或 `aliases` 存在于 `terms.jsonl`），也可以是对象 `{ "term": "...", "reader_definition": "...", "explanation": {...} }`（`promote` 会原子 upsert 进 `terms.jsonl` 并校验）。若声明的词未在 `terms.jsonl` 或 `new_terms` 对象中给出，或本章定稿后 `validate` 发现该词/任何已登记需解释术语缺合格首现解释，`promote` 整体回滚。注意：只填**本章首次在正史出现**的词；前文已首现的词本章只是再次出现，不要填。
- `open_questions`：抽取者无法确定的事项，不得自行补全。

状态变化尽量写成结构化对象：

```json
{
  "entity_id": "CH-0001",
  "field": "possessions",
  "before": [],
  "after": ["ITEM-铜符左半"],
  "source_event_ids": ["EV-000037-03"]
}
```

认知变化必须区分命题与角色判断：

```json
{
  "character_id": "CH-0002",
  "about_event_id": "EV-000037-03",
  "belief": "unaware",
  "source_event_ids": ["EV-000037-03"]
}
```

常用 `belief`：`knows`、`suspects`、`believes_false`、`unaware`、`forgotten`。

## 5. 事件账

每行一个事件，至少包含：

- `id`、`status`、`fact`；
- `time_start`、`time_end`，未知时写 `null` 或明确相对时间，不猜日期；
- `location_id`、`participants`；
- `causes`、`consequences`，保存其他事件ID；
- `source`；
- `tags`：供检索使用，不代替事实描述；
- **`durability`**（可选，缺省视为 `"persistent"`）：
  - `"persistent"`：对后文有约束力的跨章事实（积分/名次、伤病与医嘱、资格/名额、约定、认知揭示、规则生效等）。**每章 `events` 只应收 2—5 条这类跨章事实**。
  - `"episodic"`：只在单章内起作用的过程流水（一招一式的拆解、走位、围观欢呼等）。动作细节应优先写进卡片 `summary` 与正文；确需建事件留痕时标 `episodic`，`build-context` 默认不检索它。
- **`currency`**（可选，缺省视为 `"current"`）：
  - `"current"`：当前仍有效的事实；
  - `"superseded"`：已被后续新积分、新排名、新状态覆盖的旧状态快照；
  - `"closed"`：已一次性闭合、后续默认不再检索的事项。
  - 注意区分 `status` 与 `currency`：`status` 回答“这条记录的出处等级”（`canon_text` 正文确实写过这一幕），`currency` 回答“它对当前局势还是否现行有效”。旧事件被覆盖后**依然改 `currency: "superseded"`，不要把 `status` 改成 `retconned`**（除非正文修订吃书）。
- **`supersedes`**（可选，字符串数组，事件级或章节卡顶层）：列出被本事件/本章取代的旧事件 ID。`promote` 在同一事务内把目标旧事件的 `currency` 改为 `"superseded"`（事件级还会追加 `superseded_by: [新事件ID]`），**只改生命周期元数据，不改旧事件的 `status`/`fact`/`source`，不删事件 ID，不改旧章节卡文件**——因此卡账双写比对（仅比 `status`/`fact`/`source`）与全部外键引用（`causes`、`source_event_ids`、伏笔 `setup_event_ids` 等）完全不受影响。目标 ID 不存在、指向自身，或卡顶层 `supersedes` 指向本章内新事件时，`promote` 报错并整体不写盘；`validate` 也会复核 `supersedes` 引用有效性与字段合法值。

对对话事件记录“某角色声称某事”，除非正文另有证据，不直接记录为客观事实。

**上下文检索生命周期规则（`build-context`）**：
- 默认模式（非 `--full` / `--full-events`）只把 `currency == "current"` 且 `durability != "episodic"` 的事件放进候选池，并按事件 ID 去重；
- **定向召回**：本章目标细纲文本或 `--keyword` 里明确出现 `第N章`（支持 `第N-M章` 小范围，≤40章）或事件 ID（`EV-...`）时，对应章/对应 ID 的 `episodic` 或已 `superseded`/`closed` 事件会被捞回并加召回权重（`+80` 分），需要回用旧招式拆解或核对当时过程时不必全量翻账；
- **禁止全量 Read `events.jsonl`**：随着章节增多单文件可达 MB 级，查特定旧事件请用 Grep（`pattern` 用具体名词或 `EV-` ID，`output_mode: content`，`head_limit ≤ 20`）或脚本 `build-context --keyword ...`。

## 6. 人物档案

保存稳定身份和随时间变化的历史：

- `id`、姓名、别名、称呼、外貌和基础设定；
- `speech_style`、`speech_example`（可选元数据 `speech_example_source`）：说话风格说明与一句典型台词（用于续写时保持角色口吻一致；`build-context` 已自动注入：`compact_character` 分别截断至 110/60 字保留，预算降级 v1/v2 精简人物行通过 `speech_brief` 保留“口吻：…；例句：…”，其中 v2 截断阈值为 40/28 字——故建议 `speech_style` ≤40 字、`speech_example` ≤28 字，保证各档视图都不带 `…` 完整输出。建议用正面可执行口吻规则配一句干净原声例句，少写抽象形容词和负面禁令）。**选句优先级**：首选经典/顶级网文中性格相近角色在原著正文里真实说过的一句短台词作**外部声线参照**（逐字核实、只存干净原句不带“〔参照XX〕”前缀和外层引号；出处写 `speech_example_source` 与常驻 `memory/world/对话风格.md` 映射表，并在后者写死“只学语气节奏、严禁照抄字面/原作人名招式/专属口癖”铁律；`speech_example_source` 只作人工核对元数据，不注入精简人物视图）。避开自我解释心理腔、工整对仗排比、具体数值参数、原作人名与功法招式专名。原作原句必须回原著正文核对说话人归属，禁用语录站/问答区伪名言、影视剧原创台词或同人衍生句。若用本作正史原句，必须先经过去 AI 腔审查——正史本身可能 AI 味很重，禁止随手摘带解释腔、排比骨架或数值参数的句子；外部无更优句而保留干净本作原句时，在 `speech_example_source` 注明理由；
- `first_appearance`、`last_appearance`；
- `current_state`：位置、伤病、持有物、目标、关系等当前值；
- `state_history`：每次变化的章节、值和来源事件（`chapter` 整数，`source_event_ids` 指向真实存在的事件）；
- `relationships`：对象ID、关系、认知偏差和变化历史；
- `knowledge`：知道或误判的事件；
- `unresolved_ties`：承诺、债务、误会、仇怨、共同秘密；**相关伏笔一旦 `resolved`，必须同步从本列表移除或改写为已闭合事实**；
- `source_refs`：相关章节出处（推荐 `[{"type":"canon_text","chapter":N,"path":"manuscript/chapters/..."}]` 对象数组）。

更新当前状态时不得删除历史。小人物再登场前同时读取 `current_state`、相关历史和 `unresolved_ties`。
**强校验**：只要 `last_appearance` 是大于 0 的整数，就不得小于 `state_history` 或对象型 `source_refs` 中的最大章节号（防“只改了部分字段忘了刷 `last_appearance`”或反之）。`characters/*.json` 是**当前状态档案**而非历史快照，必须反映最新定稿状态。

**人物历史冷库与 `maintain`（防人物 JSON 无限膨胀）**：
- 问题：主人物 JSON 同时承担“给模型手读”和“存全量历史”职责时，写到 300—500 章后单文件会变成几百 KB，模型一次手动 Read 即吞掉数万 token。
- 解决：运行 `python scripts/novel_memory.py maintain <root> [--keep N] [--keep-refs M] [--dry-run] [--character CH-0001]`。脚本幂等执行：对每个人物把 `state_history` 与 `knowledge` 合并去重（按 `chapter` 稳定升序）后，主档只保留最近 `keep` 条（默认取 `project.json` 的 `character_history_keep = 20`），`source_refs` 去重后保留最近 `keep_refs` 条（默认 `character_source_refs_keep = 30`）；超出的早期条目移入 `memory/character_history/<人物ID>.json`（结构：`{"character_id": "CH-0001", "state_history": [...], "knowledge": [...], "source_refs": [...]}`）。全部外置条目都不删除、不改写内容。重复运行不会重复搬运、不改动 mtime 不变文件。
- 校验与上下文衔接：`validate` 自动把冷库数组与主档合并后再做外键（`source_event_ids`、`about_event_id`）和 `last_appearance >= max(chapter)` 校验，并检查冷库 JSON 结构及“冷库文件必须有对应主人物档案”；因此外置后校验严格度不降。`build-context` 默认紧凑人物视图本来就只取 `state_history[-4:]` / `knowledge[-2:]`，主档保留的近期窗口完全覆盖；只有显式传 `--full-character-history` 时才会把冷库旧历史一并合入输出。
- `maintain` 不会自动按字符串内容删 `unresolved_ties`（防误删“未闭合/未解除”类否定句）。`maintain` 报告与 `validate` 卫生警告共同提示两类膨胀源：`unresolved_ties` 超过 `max_character_ties_warn`（默认 8）条（会挤掉 compact 只取的尾部 3 条），以及伏笔 `notes` 超过 `max_loop_notes_chars_warn`（默认 300）字。看到后应手工清理已闭合牵挂、精简 `notes` 为最新有效结论（历史推进过程由 `development_event_ids` 追溯）。

## 7. 伏笔与未结关系

统一使用伏笔账追踪：

- `id`、`type`：`foreshadowing`、`promise`、`debt`、`mystery`、`misunderstanding` 等；
- `status`：`open`、`advanced`、`resolved`、`abandoned`；
- `setup_event_ids`、`development_event_ids`、`payoff_event_id`；
- `fact_status`：仅表示**伏笔埋设这件事**的事实来源（如第15章正文确实写了某人收到提示，则埋设为 `canon_text`）；
- `surface_meaning`、`true_meaning`：埋设的表层含义与隐藏的真相解释；
- **`truth_status`**（字段必填建议值：`planned` / `author_setting` / `canon_text`）：**专门描述 `true_meaning` 的真实度**。只要真相还没在定稿正文明确写出、也没经作者拍板确认，就必须是 `planned`（模型推测的剧情解释，角色不得当已知事实说出）；`fact_status: canon_text` 绝不自动把 `truth_status` 变成 `canon_text`。缺省时系统也按 `planned` 处理并在上下文中加警告注释。
- `related_entities`；
- `setup_event_ids`、`development_event_ids`、`payoff_event_id`：引用的所有事件 ID 必须真实存在于 `events.jsonl`。`status == "open"/"advanced"` 时禁止填 `payoff_event_id`；`status == "resolved"` 应填写真实 `payoff_event_id`。
- `due_start`、`due_end`：仅表示提示窗口，不是强制机械回收；`audit` 会对超过 `due_end` 仍未推进完的伏笔给出审校提醒（不强行判错）；
- `source`、`notes`。

废弃伏笔需要说明原因（`abandoned`）；不要在正文中假装它从未存在。

## 8. 分层摘要

采用固定闭区间：1—10、11—20，再汇总为1—100。每个摘要文件头部记录覆盖范围、来源章节和生成版本。
区间未满但需要供近期写作检索时，允许使用**真实覆盖范围**命名的临时区间文件（如 `000011-000018.md`），头部注明待区间满后合并删除；**严禁把只覆盖 11—18 章的摘要命名为 `000011-000020.md`**，让下一章误信第 19—20 章已有摘要。

摘要分为：

- 章节概要：保留具体因果和关键细节；
- 区间摘要：故事线推进、主要转折、人物状态变化、活跃伏笔；
- 高层摘要：卷级目标和长线变化，并保留关键事件ID。

摘要是导航和压缩层，不是独立事实源。下层修订后，标记所有覆盖该章的上层摘要为过期并重建。定期从正文抽样核对摘要，防止误差逐层累积。

`build-context` 的「分层摘要」区除展开覆盖上一章的那个最窄区间摘要外，还会附一行**全书区间摘要索引**（列出 `000001-000010`、`000011-000020` 等区间名，`*` 标已展开区间，超 60 个只列最近 60 个），让模型知道远期剧情已沉淀在哪些区间文件里、按文件名定点 Read，而不必把所有区间摘要塞进上下文。

## 8.5 术语首现与读者解释账本（`terms.jsonl`）

专门解决“设定文档里写了，作者/模型知道，于是正文第一次冒出来时不解释，读者看懵”的问题（典型：第12章突然冒出“星元”，第13章才借别人提问解释）。

每行一个 JSON 对象（模板 `assets/templates/term.json`）：

- `id`：唯一 ID，建议 `TERM-0001`。
- `term`：规范名称（如 `"星元"`），不可重复。
- `aliases`：等价别名数组（如 `"青衡联合评测"` 的别名 `"联合评测"`）。脚本计算首现时同时搜索 `term` 与 `aliases`，取正史中**最早**出现的那个位置——如果简称先出现，简称处就是首次接触点，解释也应在那时给出。
- `category`：自由分类（如 `力量体系` / `资源物品` / `星兽生物` / `境界称号` / `机构地名` / `赛事制度`）。
- `status`：`active`（默认）或 `archived`（废弃不再用，跳过解释校验）。
- `explain_required`：默认 `true`。**人物姓名**不需要解释读者也认识，不要把纯人名放进来或标 `explain_required: false`；设定性名词默认必须解释。标 `false` 的条目只做首现统计不做解释硬校验。
- `reader_definition`：**写给读者看的一句话通俗定义**（是什么 + 干什么用/什么代价），`explain_required: true` 的非归档条目必填。写进 `memory/world/` 不算数，读者看不到设定文档。
- `intro_plan_chapter`：计划首现章（可空），`build-context` 与 `audit` 会提前提醒准备解释。
- `exclude_patterns`：正则数组，防止中文子串误伤。例如 `"破限"` 会命中 `"突破限制"`、`"打破限制"` 里的连续两字，填 `["突破限制", "打破限制"]` 后匹配落在排除串内的位置会被跳过，首现自动落到真正使用该术语的位置。
- `first_appearance`：可空的**客观首现记录** `{ "chapter": N, "path": "manuscript/chapters/NNNNNN.md", "paragraphs": [p], "quote": "首现处词形" }`。若不填，脚本每次从 `manuscript/chapters/` 自动算真值；若填了，`validate` 会核对 `quote` 在标注段号内**且** `(chapter, 首段)` 与正文真实首现完全一致（填晚章节蒙混过关会报错）。`terms --autofill` 可批量补齐缺失的 `first_appearance`。
- `explanation`：读者解释出处对象（当 `explain_required: true` 且该词已在正史出现时为必填）：
  - `mode`：
    - `inline` / `same_scene` / `contextual`：在首现当章就近解释（`contextual` 指借动作/语境自然展示含义）。`explanation.chapter` 必须等于首现章；`paragraphs`（段号统一按**含标题非空行从 1 计**，与事件 `source` 一致）范围须满足 `p1 >= max(1, 首现段-2)`、`p2 >= 首现段` 且 `p2 - 首现段 <= 生效滞后上限`（默认取 `project.json` 的 `term_explanation_max_lag_paragraphs`=10，词条可用 `max_lag_paragraphs` 字段单独覆盖，例如术语在章首日期牌先出现、隔十几段才正式解释的场景）；窗口文本必须含 `term` 或别名。
    - `previously_explained`：概念先在前文展示过、后才正式命名。`chapter` 必须早于首现章，`paragraphs`/`quote` 指向早先章节的解释处。
    - `deferred`：首现暂不解释（悬念/伏笔式延后）。**必须 `author_approved: true`**（仅作者本人可批准，模型严禁代填），且必须给 `explain_by_chapter`（整数 ≥ 首现章）。当前正史最大章号一旦超过 `explain_by_chapter` 仍为 `deferred`，`validate` 报错（逾期不解释）。
    - `delayed_payoff`：延后解释已在后章兑现。必须 `author_approved: true`、`chapter > 首现章`，并在该后章给出真实解释 `paragraphs` 与 `quote`。
  - `quote`：**至少 8 个非空白字符的正文连续原文**（防止只写“星元”二字充数，或拼接两段话），必须真实落在 `paragraphs` 标注的段落内（`validate` 用与事件相同的 `quote_in_paragraphs` 规则核验）。

**项目配置（`memory/project.json` 可调）**：
- `term_explanation_max_lag_paragraphs`（默认 `10`）：同章首现后允许的最大滞后非空段数。
- `max_term_candidate_warnings`（默认 `20`）：设定文档加粗/反引号候选词在正史出现但未登记进 `terms.jsonl` 时，最多展开多少条警告（这类候选词默认产生警告不阻断；若把 `term_candidates_as_errors` 设为 `true` 则升级为硬错误）。候选词提取会自动排除 `memory/characters/` 中的姓名与别名、常见人物称谓后缀（医生/老师/教官/校长/主任）、加粗强调常用词与 `term_candidate_stopwords`（项目自定义忽略词数组）。

- **未登录私造新词自动发现（防 AI 临场发明“淬体液”这类设定里根本没有的词）**：
  - 抽取器 `extract_coined_candidates`（纯标准库，不用外部 NLP 分词）：用“虚词/量词/动词保守边界字”切出短语片段，在片段内匹配高纯度设定类别后缀字（默认 14 个单字：`液 剂 丹 膏 丸 粉 浆 髓 晶 胶 符 诀 甲 铠`）并配“首字裁剪 + 右边界谓词截断 + 子串吸收 + 普通词表排除”得到干净候选；同时用“名叫/叫做/称作/称为/俗称/命名为…”等命名句式正则兜底抓取非默认后缀的新物名（如“名叫破空梭”）。在本项目 1—18 章正史上验证设定外误报为 0，而“淬体液/筑基丹/金疮膏/玄冰晶/聚灵符/太虚诀/钛极甲/破空梭”均精准命中。
  - 判定来源：`discover_coined_terms_in_text` 将候选与“**先前章节正史正文（promote 时排除本章号防止自我豁免；validate 全量审计时逐章只比对更早章节，即使第20章沿用了第19章私造的词也仍指向第19章首次引入）** + **设定语料（`memory/world/**`、`outlines/**`、项目根目录一级 `*.md`）** + **`terms.jsonl` 主词与别名（含本章卡 `new_terms`）** + **`term_discovery_ignore`**”做差集。差集剩下的就是“设定里也没有、先前正文也没出现过、还没登记的疑似私造新词”；若设定文档里有但正文首次用，则归入 `setting_only` 给解释提示。
  - 拦截模式由 `coined_term_gate` 控制（默认 `"error"`）：
    - `"error"`（默认）：`promote` 对本章做硬闸（拦截即抛 `ValueError` 并回滚所有事务文件）；`validate` 对全量正史仅给 warning（不因此把存量干净项目刷成错误）。
    - `"error_everywhere"`：`promote` 硬闸且 `validate` 对全量正史候选也报 error（返回码 1）。
    - `"warn"`：`promote` 不硬拦；`validate` 仅 warning。
    - `"off"`：关闭自动新词发现（不建议关闭）。
  - 豁免与放行（仅限以下正规途径）：
    1. 真设定新名词：写进设定文档、`terms.jsonl`（或章节卡 `new_terms` 对象，由 `promote` 原子合并）并配好 `reader_definition` 和首现 `explanation` 连续引文（≥8字）；
    2. 笔误/私造替代已有词：按 `similar_registered`（近似已有术语提示，池子含 `terms.jsonl`、世界观加粗词及设定文档中共享前两字的词组）提示改正文；
    3. 普通词/非设定词：`project.json` 的 `term_discovery_ignore` 数组（长期豁免，需作者知情确认）或 `promote --allow-coined-terms 词`（单次豁免，打印入账日志；**模型不得自行用于真设定词**）。
  - 相关可调参数：
    - `coined_term_extra_suffixes`（默认 `[]`）：追加**单字**类别后缀（如本书有大量飞剑/蛊虫可补 `["剑","梭","蛊"]`；后缀字越多误报面越大，开启后建议配合 `term_discovery_extra_generic_stop` 补普通词）。
    - `term_discovery_extra_cut_chars`（默认 `[]`）：追加项目特定的高频动词/虚词切分字。
    - `term_discovery_extra_generic_stop`（默认 `[]`）：追加通用普通名词白名单（如默认表已含液体/血液/药水/药剂/口诀/符纸/膏药等）。
    - `terms --draft` 现在**无需 `--term` 也会自动列出**“疑似临场新造名词”区（含词频、首见非空段号、例句和近似已有术语提示）；加 `--strict-draft` 时只要该区非空即返回退出码 1。
- **未登记新造词的两道网**：① `terms.jsonl` 管“已登记词”的首现与解释硬校验；② `terms --draft <文件> --term 新词...` + 章节卡 `new_terms` 强制声明 + `build-context` 列出“设定文档里有但正史从未用过的候选词”管“未登记新词漏网”。

## 8.6 上下文预算配置（`project.json`，控制 token 成本）

`build-context` 默认按预算输出“高信号正文/引文 + 紧凑账本 + 精确回查指针”，超预算时在各板块的**预生成多档完整 Markdown 版本**间逐档降档（绝不切断 JSON 或切掉块标题）：

- `max_context_chars`（默认 `25000`）：整包字符预算上限（含底部统计行预留约 520 字）；`0` 表示不限预算（CLI `--budget N` 覆盖，`--full` 默认自动切为 `0`）。
- `writer_recent_full`（默认 `2`）：默认在「最近定稿正文」区纳入最近 N 章（所有 `< 起始章` 正史中取末 N 章）**全文**作为写作者语感样本，供通读对齐节奏与角色口吻；CLI `--recent-full N` 单次覆盖（`0` 退回旧尾段模式）。当预算紧张时该块优先降级为“正史回读路径提示 + 上一章结尾 `recent_tail_chars` 字原文 + 1000 字精简尾段”，包内会显式要求写前按路径 Read 最近正史全文。`--full` / `--full-recent` 仍输出 `recent_raw_chapters` 章全文。**注意防自锁**：若最近正史已出现 AI 腔漂移，拿最近 2 章全文当唯一语感样本会把漂移逐章复制放大；此时应配置下方 `style_anchor_chapters` 用早期健康章节拉回文风。
- `style_anchor_chapters`（默认 `[]`，支持列表 `[1,2,3]` 或字符串 `"1-3,7"`）：指定本书文风锚点章号。配置后：
  - `build-context` 新增 `## 文风锚点例段` 板块（priority=3 随最近正文档参与预算降级），从锚点章抽取连续原文窗口（默认约 `style_anchor_excerpt_chars` 字，默认 280；优先选 `< 当前章` 的锚点，最多 2 章，每章 1 段窗口；预算紧时降为 1 章窗口），标注“只学句段节奏与口语，禁抄情节字句”。
  - `check-draft` 文风基线优先使用这些锚点章（同样限 `< 本批起始章` 且文件存在）求中位数；若一个锚点都不可用则回退最近 `style_ref_chapters` 章。
- `recent_tail_chars`（默认 `1800`）：`writer_recent_full=0` 或正史全文因预算降级时，纳入的**上一章结尾原文字符数**（承接即时动作与语气）。
- `对话风格.md` 常驻块：若存在 `memory/world/对话风格.md` 且未被 `--world` 排除（且非 `--full`/`--full-world`），`build-context` 自动在「写作约束」后插入 `## 角色对话风格（常驻全文，不受降级裁剪）`（priority=0 永不降级），同时把它从普通 world 竞争抽取中剔除，避免同一份文本在包里出现两次。
- `max_context_characters`（默认 `6`）：人物区默认完整紧凑展开的角色数上限（显式 `--character` 指定、POV 与细纲本批命中角色优先全展开；同优先级内按 `last_appearance` 最近登场章号排前，避免陈旧角色挤占）。精简档改为输出干净 `字段：值` 行，不再硬切半截 JSON。
- `summary_max_chars`（默认 `2000`）：覆盖上一章的分层摘要压缩上限（优先保留标题与 `- ` 要点行）。
- `pinned_world_sections`（默认 `[]`）：常驻核心铁律小节列表，元素格式 `"文件名#小节标题子串"`（如 `"境界战力#主角等效标尺"`）。命中节不受满配/紧凑档预算上限限制、每包必展开，建议放 2—4 个核心铁律专节（合计 2000—4500 字）。
- `world_section_budget_chars`（默认 `1800`）：单个 world 文件展开小节的**累计字符预算**（按小节已选累计 + 新节 body 长度 + 50 标题开销计算，非仅看新节自身长度；文件总字符 ≤700 直接全带）。单节正文若超过此值将永远装不下、只出现在未展开索引里。
- `max_world_total_chars`（默认 `5200`）：世界规则区全部展开小节的总字符预算，**跨所有世界文件按相关度得分统一竞争**（得分 = 小节 body 中关键词/细纲日期与已登记术语命中次数 + 标题命中额外加权），避免文件名排序靠后的重要规则被排在前面的大文件挤掉。
- **三档降级机制（`--full` / `--full-world` 关闭时生效）**：当整个上下文包逼近 `max_context_chars`（默认 `25000`）时，world 块按优先级自动降级——满配（`world_section_budget_chars=1800`、`max_world_total_chars=5200`）→ 紧凑档（**单文件累计 `max(1100, world_section_budget_chars×0.5)`、全局 `max(2600, max_world_total_chars×0.5)`，默认即 1100/2600**）→ **纯索引档**（只列文件路径与前 8 个小节标题，不带正文）。`--full` / `--full-world` 则直接全量展开所有 world 文件，但单文件超过 `max_world_chars_per_file`（默认 `15000`）会被硬截断并提示回查原文件。
- **world 文档维护硬约束（防补丁日记与抽取失效）**：
  - **职责分层**：`world/` 下主题设定文件只写世界/力量/赛事/生物/机构规则本身；通用写作规范文件只写跨章跨卷的通用创作方法论与自检铁律。严禁在规范文件里堆积带章节号、修订日期、具体配角外号或单次比分快照的补丁条目；人物班级身份外貌归人物档案 JSON，名词读者定义归 `terms.jsonl`（`reader_definition`），单次比分测试快照归章节卡与 `state/` 快照。已定稿口径不得残留 `draft` 或“待兑现”标签。
  - **小节粒度与必读兜底**：默认预算下每个 `##` 小节建议 600—1100 字（防紧凑档 1100 挤掉；单节超满配 1800 或单文件满配累计装不下多节时，需调大 `world_section_budget_chars` 与 `max_world_total_chars`），标题嵌入本章常用检索关键词（如战斗、星赐、逻辑、视角、术语、对话、赛程）。必须每章通读的通用写作规范，在文件顶部显式要求写新章前完整 Read 全文，不能只靠 `build-context` 代读。
  - **加粗/反引号候选词陷阱**：`terms_match` 与私造词相似池会把 `world/*.md` 中 `**...**` 或 `` `...` `` 内 2—8 个纯汉字（strip 首尾标点后）抓成候选术语。因此规范里的强调语、举例词、禁词、外号一律用中文引号“”或「」，不用加粗或反引号；只有真设定术语才加粗/反引号（路径、命令、含字母数字正则不受 2—8 汉字正则匹配）。跨文件改规则时当场 Grep 清理旧机构名、旧状态口径（如 `draft` vs `planned` 冲突）与 `project.json` 禁词/停用词不一致。详见 `SKILL.md`《作者反馈沉淀与设定/规范文档维护》。
- 事件与冷库保鲜相关配置（`maintain` / `validate` 共用）：`character_history_keep`（默认 `20`）、`character_source_refs_keep`（默认 `30`）、`max_character_ties_warn`（默认 `8`）、`max_loop_notes_chars_warn`（默认 `300`）。

CLI 单块恢复全量开关（不必动整包预算）：`--full-world`、`--full-recent`、`--full-events`、`--full-character-history`、`--recent-full N`、`--world 文件名`、`--max-events N`、`--max-loops N`；`--full` 一键恢复全部原文/完整 JSON 大包。生成时 `--stats` 或查看文件末尾统计行可核对字符数与估算 token。拿到精简上下文包后应按路径+段号定点 Read，严禁再全量 Read 全部设定/人物/正文文件把预算省下的 token 花回去（唯一例外：正史全文块被降级为尾段时，按降级提示 Read 最近至少一章正史全文取语感）。

### 8.7 草稿文风基线对照（`check-draft`）

- `style_anchor_chapters`（默认 `[]`）：非空且有 `< 本批起始章` 的可用锚点正文时，文风基线改取这些锚点章，`style_baseline['source'] = 'anchor'`；未配置或锚点不可用时取 `style_ref_chapters` 最近章并标 `'source': 'recent'`。
- `style_ref_chapters`（默认 `5`）：无可用锚点时的基线章数，取 `min(本批草稿章号)` 之前的最近 N 章正史正文（只扫 `manuscript/chapters/` 数字文件名，不含待审草稿），CLI `--style-ref-chapters N` 覆盖；起始章前无正史则自动跳过并在报告注明。
- `style_strict`（默认 `false`）：默认文风偏离仅作**软提醒**打印在「文风基线对照」块并写入 `chapter_results[i].style_warnings`（以及 `--write-qc-report` 报告），**不计入 `issues`、不改 PASS 布尔值**。但续写流程要求对 `style_warnings` 逐条做“合理可改／合理保留（写明章型与段号理由）／误报”三态裁决，默认尽量改净有效项而非整批说明后保留。加 `--style-strict` 或设 `style_strict: true` 后，每条偏离同时作为硬性问题追加进 `issues`/`hard_issues`（CLI 显式 `--style-strict` 优先于配置；`--no-style` 完全关闭文风计算）。
- 指标口径与容差（基准章与草稿用同一函数 `style_features_from_text` 计算，按 `。！？!?` 切句且过滤汉字数 <2 的碎片，对话按 `“...”` / `「...」` 内汉字计数）：
  - 平均句长偏差 `> max(5.0, 基线×0.28)` 字；
  - 句长标准差超出基线的 `0.65—1.5` 倍；
  - 平均段长超出基线的 `0.6—1.5` 倍；
  - 对话字数占比与基线偏差 `> 0.15`（15 个百分点）；
  - 感叹号密度（`！`/`!` 每百汉字）高于 `max(1.8, 基线×2.5)`。
  容差规则由终端 `STYLE_TOLERANCE_DESC` 直接打印，无需读源码查阈值。

### 8.8 去 AI 味分层机检（`check-draft`）

去味分四层，避免“零命中=无 AI 味”或“纯静默软提醒跨章复发”两个极端。所有旁白类句式/密度统计先用等长空格遮蔽 `“...”`/`「...」` 引号内台词再匹配，段号 `段N` 按非空行含标题从 1 计（与原句 `Edit` 定位一致）。

**1. 退化硬伤（blocking，直接进 `issues`/`hard_issues`，不可 `--ack`）**

| rule_id | 触发条件（已排除标题行） |
|---|---|
| `bold-leak` | 非标题行含 Markdown `**` |
| `truncation` | 最后一条正文行结尾不在 `。！？!?…—”’」』）)】` 内（疑似生成截断） |
| `repetition-loop` | 引号外叙述句（按 `。！？!?` 切，排除以冒号结尾的对话提示语）规范化保留字母数字后，汉字 ≥12 且同句出现 ≥3 次 |
| `line-repeat` | 相邻两条正文行汉字 ≥8 且规范化完全相同 |
| `placeholder` | 引号外命中 `TODO/FIXME/TBD/待补正文/正文待补/此处省略…字/待补后续` |
| `ai-self-meta` | 引号外命中 `作为AI/作为人工智能/作为大语言模型/作为语言模型`、`我无法继续/完成/创作`、`抱歉，我不能`、`以下是我为您/为您创作` 等元声明（角色台词内说“作为AI”豁免） |

**2. 复核项（review_required，默认卡 PASS）**

| rule_id | 触发阈值（旁白统计均先遮蔽引号） | 未触发复核但出现时的处理 |
|---|---|---|
| `trailer-ending` | 文末约 350 个非空白旁白字窗口内命中：`没人知道/谁也不知道`（排除实问与普通定语）、`他/她/它(们)不知道的是`、`殊不知`、`才刚刚开始/头`、非“正式拉开序幕”的`拉开序幕`、`命运的齿轮`、`这一夜注定`、`新的人生/篇章/时代才刚开始`，以及新增 `留给…(准备/反应/喘息/调整/休整/恢复/考虑/犹豫)的时间`、`(准备)?时间…(已经)?不多了`、`已经…(逼/压/找/追/赶/杀/扑)(上)?来了`（不裸禁“已经来不及了”以免误伤星兽冲人等真实悬崖） | 0 处才不提示 |
| `em-dash-overuse` | 旁白未豁免 `——` 数 ≥ `deslop_dash_min_count`（默认 `8`）且每千字密度 ≥ `deslop_dash_min_per_k`（默认 `3.0`） | 低于阈值不报 |
| `dialectic-hedging-tic` | `与其说…不如说`/`一方面…另一方面`/`换言之`/`某种程度上`/`不可否认的是` ≥2 处 | 1 处转软提醒 |
| `calm-simile-tic` | 非湖面/海面/水面主语的 `平静/平淡得（的）好像/像是/仿佛` ≥2 处 | 1 处转软提醒 |
| `micro-action-tic` | 引号外 `了(一/两/几/半)?(口气|下|阵|圈|道|声|眼)` ≥5 处且 ≥6.0/千字 | 低于阈值不报 |
| `narrative-exclaim-tic` | 旁白（`mask_quotes` 遮蔽台词后）`！`/`!` ≥ `deslop_narr_exclaim_min_count`（默认 `8`）且密度 ≥ `deslop_narr_exclaim_per_k`（默认 `2.5`）/千字；台词内感叹号完全豁免 | 低于阈值不报 |
| `dry-narration-tic` | “抽干内心的干硬报幕体”五条件同时满足（`deslop_dry_narration_enabled` 默认 `true` 可整体关）：①旁白汉字 ≥800；②无引号纯叙述行去重 ≥8 段；③纯叙述段非空白字符长度中位数 ≥28；④47 词口语连接词密度 ≤ `deslop_dry_conn_per_k`（默认 `7.5`）/千字；⑤`的` 密度 ≤ `deslop_dry_de_per_k`（默认 `25.0`）/千字。标定来源：早期自然正史 0 命中，第 9—36 章 AI 腔漂移段大批命中 | 阈值不满足不报（密度类指标用 `--ack` 放行） |
| `not-is-family-tic` | 合并否定翻转家族：`不是A(，)是/而是`、`是A，不是B`、`不靠/拼/带/拿/用…，是/而/全/只/专…`、`没/没有…，只/就/却/而是…`（同一行 `finditer` 不重叠去重）总命中 ≥ `deslop_not_is_review_min`（默认 `3`）处 | 1—2 处仅保留原 `not-is-comparison`/`reverse-not-is` 软提醒（触发本条复核时自动去重隐藏这两条软提醒） |
| `dialogue-tag-pingpong`（`deslop_dialogue.py`） | **对白提示语乒乓与夹心套句**（对白段 ≥ `deslop_dialogue_tag_min_paras`（默认 `20`）且同时满足）：①带提示语/动作对白段占比 ≥ `deslop_dialogue_tag_min_ratio`（默认 `0.88`）——对白段指点含 `“…”`/`「…」` 的非标题行，带提示语指点引号外汉字 ≥4；②夹心对白段占比 ≥ `deslop_dialogue_sandwich_min_ratio`（默认 `0.25`）——同段相邻两段引号之间夹 ≥3 个汉字的动作/说明。标定：出版人类短篇 9 章 0 命中（占比中位 0.44/0.00），正史 1—36 命中 20 章（12—19、25—36），草稿 37/38 命中而快节奏对战章 39 不命中 | 低于阈值不报；听证/庭审/点名发言等确需逐轮明示说话人的场景用 `--ack dialogue-tag-pingpong:理由`（或 `章号:rule-id:理由`）放行；`：“` 冒号格式本身单独不扣分（防误伤传统网文格式） |

- 复核项优先局部改写。确需保留时用 CLI `--ack` 显式放行（可重复传；**不改 `--strict` 对其它问题的拦截**）：
  - 整批放行某规则：`--ack "rule-id:理由"`；
  - 仅放行指定章：`--ack "39:rule-id:理由"` 或 `--ack "第39章:rule-id:理由"`（章节级优先于整批级）。
  - 理由必须 ≥2 个字符；格式错误、规则 ID 不在上表（含试图 ack 退化硬伤）、同一范围重复 ack 都会抛 `ValueError` 终止，不会静默漏检。
  - 命中并使用的 ack 写入 `summary['deslop_acks_used']`（`[{'scope', 'reason'}]`）与终端/质检报告；**未命中任何复核项的 `--ack`** 写入 `summary['deslop_unused_acks']` 并在终端提示删除，但不单独判 FAIL。
- `deslop_review_strict`（默认 `true`）：为 `false` 时未 ack 的复核项降级进软提醒，不卡 `summary['ok']`（单书不想用摩擦门禁时用；默认推荐保留摩擦）。

**3. 软提醒（不改 PASS 布尔值，续写流程须逐条三态裁决；`deslop_hints` 汇总，默认每章上限 `deslop_soft_cap_per_chapter: 14` 条）**

- 单次低频模板句式：`voice-contrast`（`声音/嗓音/语调/语气` 后接 `不`（可前缀 `并`）+ `大/高/响/亮` 单字或 `很淡`，且 ≤16 个非句末标点字符内出现 `却/但/偏`，如 `声音不高…却`、`语气很淡，但` 匹配，`声音很大…却` 不匹配）、`negation-parade`（`没有X，没有Y，`）、`reverse-not-is`（`是A，不是B`）、`not-is-comparison`（`不是A，是B` 且非“是因为/是才”等自然因果句），每类正文旁白最多列 2 条段号定位；外加只剩 1 处的辩证腔与平静比喻，以及 `dramatic-adverb-tic` 戏剧副词软提示（旁白 `死寂/轰然/骤然/猛地/瞬间/齐刷刷/硬生生/当场/顿时/刹那/霎时` ≥6 处且 ≥2.0/千字）。
- `dialogue-written-tic`（台词内腔调软提示，最多 3 条）：台词内命中公文连接词（`然而/此外/因此/与此同时/总而言之/不仅如此/事实上/毫无疑问/显而易见/换句话说/综上所述`）或自我情绪心理解说（`我(真的/其实)?(很/非常/十分/特别)?(生气/难过/…)[，,]因为`）各计 1 处直接提示（支持 `.deslop-whitelist` 字面豁免）；翻译腔垫话（`你知道吗/相信我/听着/我向你保证/我答应你`）全章 ≥ `deslop_dialogue_filler_min`（默认 `3`）处才报（单章 1—2 处人类常用不误报）。与 `qc.dialog_style_hints`（结果在 `dialog_hints`，含四连逗号电报链、三连等长分句、赛制参数播报、客套开场，不扣 `flavor_score`）相互独立。
- 细纲原句照搬：用 `parse_outline_rows` 找到同章细纲行，剔除首末列与状态列、剥掉 `` `...` `` 代码段和 `“...”`/`「...」` 声明锚句后只留汉字，与正文汉字连续重合 ≥ `deslop_outline_copy_min_chars`（默认 `16`）时报最多 3 条（`min_chars` 下限钳到 8）。细纲是剧情约束不是句子模板；提示不改 PASS 布尔值，但续写流程默认优先改写正文句子承载消除照搬并复检，仅在专有名词或声明锚句重合等特殊情形写明理由保留。

**4. 书级字面白名单 `.deslop-whitelist`**

- 默认读小说根目录 `deslop_whitelist_file`（`.deslop-whitelist`）。一行一个**原文字面片段**（≥2 字，不支持正则，`#` 开头整行为注释，重复行去重）。
- 匹配区间与该字面片段在所在行中的任意出现区间重叠即豁免：对该处的去味复核/软提醒正则命中不计数；若片段本身含 `——`，其中的破折号也从 `em-dash-overuse` 计数与密度中扣除；片段内的 `！`/`!` 也从 `narrative-exclaim-tic` 旁白感叹号计数中扣除。
- **白名单不豁免**：退化硬伤、字数/质检分/去味率 85 线、元话语、项目禁词、`ban_latin_in_body`、首现解释与私造词；章节级整体分布指标 `dry-narration-tic` 与 `dialogue-tag-pingpong` 也不靠单行白名单豁免（用 `--ack <rule-id>:理由` 放行）。实际豁免的匹配次数见 `chapter_results[i].deslop.stats.whitelisted_skips`。

**5. 评分与钩子口径修正（2026 拆“机检自锁”后现行口径）**

历史根因：旧版 `qc_score` 对“末 80 字无 `？`/`！`”扣 20 分（导致句号自然收尾直接跌破 85 线），且 `check-draft` 硬卡 `hook_score ≥7.5`（末段含单字 `刀/血`、`下一个/必须` 加 `！` 即可刷满），再加默认拿最近 5 章正史当文风基线，共同把本书推成“干硬报幕体 + 章末感叹号打卡”。现已拆除：

- `flavor_score`（在 `check-draft` 单章结果中）= 基础模板句扣分（`max(0, 100 - penalty×3)`，修复 `(不是|并非)…，而是…` 正则）**再减去味复核与软提示扣分**：
  - 未放行复核项每项扣 `deslop_review_flavor_penalty`（默认 `7`）分；软提醒合计扣 `min(deslop_soft_flavor_cap, len(soft_hints))`（默认上限 `8`）分。`deslop_review_strict: false` 时不计复核扣分（尊重其“复核不卡 PASS”语义），仅扣软提示分。
  - `metrics['flavor_base_score']` 记基础分，`metrics['deslop_flavor_penalty']` 记去味附加扣分；`metrics['flavor_score'] < 85` 计入硬性问题。因此旁白感叹号多、报幕体、否定翻转密集的章节不再显示虚假“去味率 100”。直接调用 `chapter_qc_metrics` 返回的是基础 `flavor_score`（不含后续 deslop 扫描结果）。
- `quality_selfcheck`（`qc_score`）：取消 `not hook_types` 扣 20 分；`dlg_ratio < 0.2` 从扣 15 降为扣 6 分；`per_payoff > 800`（全章转折/爽点词过少）从扣 10 降为扣 4 分。`_QC_HOOK_SIGNALS` 删除“感叹收尾”（`[！!]\s*$`），`hook_end_signals` 仍保留疑问收尾/省略号/突发事件/转折收尾作信息参考。
- `hook_score` 改为参考指标：`min_hook_score`（`project.json` 配置，默认 `0.0`）为 `0` 时不卡单章、不卡批次均分，报告注明“钩分仅参考不硬卡”；显式设正值（如 `7.5`）才恢复单章 `< min_hook_score` 与批次均分硬卡。`_HD_HOOK_TYPES` 删去 5★ 单字 `'刀'`/`'血'` 与 4★ `'下一个'`/`'必须'`；`hook_score` 爽点加成改只看末 200 字 `pay_tail` 且最多加 `1.0` 分（不再按全文“掌声/突破”保底送 2 分），公式为 `min(h_stars,5)*1.2 + min(pay_tail,1)*1.0 + (longest_par<=200 ? 0.5 : 0) + (h_dialogs>=3 ? 0.5 : 0) - 0.3*h_ai_cnt`。`summary` 新增 `min_hook_score` 字段。
- **对话单句红线默认放宽为 56 字**：`max_dialogue_sentence_chars` 现已在 `DEFAULT_CONFIG` 显式配置，默认 `56`（原 `draft.py` 隐式默认 `32`；按 `。！？!?` 切句、分号与省略号不切）。超字句仍进 `draft_redline_issues`/`draft_fix_items`（保留 `对话单句超N字`/`超N字对话` 精确段号与原句定位格式，`--max-dialog-chars` 或 CLI/函数参数可显式覆盖回 `32`）。原 32 字硬卡把慢节奏迂回台词砍成电报或四连逗号链（自家软提示都在罚这条链），放宽到 56 字后正常 30—50 字台词不卡，只拦 58—146 字分号科普目录式独白；短句电报链改由 `dialog_style_hints` 软提示处理。
- **复核严格度与扣分一致**：`deslop_review_strict: false` 时未放行复核项降级进 `soft_hints`、不卡 PASS，且不计 `deslop_review_flavor_penalty` 复核扣分（只计软提示扣分），与 §8.8 原说明完全一致（旧代码此处曾忽略该开关多扣复核分，已修正）。
- `chapter_results[i]` 字段：`deslop`（`{'reviews': [{'rule_id','label','count','locs','extra','advice','acked','ack_reason'}], 'stats': {...}}`，`stats` 除原 `dash_count/dash_per_k/micro_action_per_k/whitelisted_skips/whitelist_fragments/deslop_hard_count` 外含 `narr_exclaim_count/narr_exclaim_per_k/dry_pure_para_median/dry_pure_para_distinct/conn_per_k/de_per_k/not_is_family_count/dramatic_adverb_per_k` 及对话统计 `dialogue_para_count/dialogue_tagged_ratio/dialogue_sandwich_ratio/dialogue_written_tic_count`）与 `deslop_hints`。对话复核阈值配置键：`deslop_dialogue_tag_min_paras`（默认 20）、`deslop_dialogue_tag_min_ratio`（默认 0.88）、`deslop_dialogue_sandwich_min_ratio`（默认 0.25）、`deslop_dialogue_filler_min`（默认 3）。`summary` 含 `deslop_acks_used`、`deslop_unused_acks`、`min_hook_score`。`--write-qc-report` 报告含「去AI味复核项（review_required）」节。

## 9. 修订与写回

修订旧章默认不留备份副本文件（免备份纪律），修订原因和影响范围在当次对话或简短日志中说明。修订后：

1. 重新生成该章章节卡；
2. 标记受影响事件和人物历史，区分替代与新增；
3. 把被替代记录改为 `retconned`，不物理删除审计历史；
4. 重建后续状态快照及覆盖该区间的摘要；
5. 检查后续章节是否引用旧事实，列出需要联动修改的位置。

只有定稿内容进入正式账本。草稿中的新人物、新事件和新背景保持 `planned`，直到定稿或作者明确确认为设定。

### 9.1 状态快照（`state/NNNNNN.json`）的时间语义

历史快照记录的是**第 N 章末那一刻**的未结事项，因此“当时未结、后来第 N+5 章才回收”的伏笔出现在早期快照的 `pending_loops` 里是**正确的历史记录**，`validate` 不会拿后来的回收去误判它。但**最新的那份状态快照**代表当前状态，不得再列出截至该快照章已 `resolved`/`abandoned` 的伏笔。

### 9.2 事务式写回（`promote`）与细纲同步

- 推荐命令：`python scripts/novel_memory.py promote <root> --card <card.json> [--chapter-file <单章.md>] [--update-outline]`。
- 行为：原子替换本章在 `manuscript/chapters/`、`memory/chapter_cards/`、`events.jsonl` 中的记录（旧事件按本章整批替换、不重复追加；不生成旧正文 revision 备份文件，失败由内存事务快照完整回滚），合并章节卡 `new_terms` 到 `terms.jsonl`（若 `terms.jsonl` 不存在则一并创建），并在指定 `--update-outline` 时把细纲对应行 `draft`/`planned` 改为 `canon_text`。
- 回滚保护：写入后若发现任何出场人物档案缺失或 `last_appearance < 本章`（且未显式加 `--allow-unupdated-characters`）、`new_terms` 未在 `terms.jsonl` 登记，或 `validate_project` 报任何 error（包括本章新首现术语未解释），自动还原所有被改文件并删除本次新增文件。
- 细纲同步硬约束：已有 `canon_text` 正史正文与章节卡的章节，细纲状态必须是 `canon_text`；细纲标 `canon_text` 的行必须有对应正史文件。违反即 `validate` 报错。
- 生命周期支持：`promote` 支持事件级与卡片顶层 `supersedes` 原子退役旧事件（详见第 5 节）与事件 `durability`/`currency` 字段落盘。`promote` 本身不改动人物档案（避免回滚范围扩大），人物历史冷库外置由定稿闭环里的 `maintain` 命令独立幂等执行。

### 9.3 批量一键定稿（`promote-batch`）紧凑输入规范

推荐定稿入口：`python scripts/novel_memory.py promote-batch <root> --input drafts/promote_batch.json`（也可用 `novel_memory.promote_batch(root, input_path_or_dict, ...)` 直接调用）。设计目标是把段号定位、人物/伏笔账本同步、快照/摘要/上下文/维护收尾等机械工作全部下沉给脚本，避免模型手写临时 Python 脚本或把同一事实抄写多遍。CLI 返回精简文本报告。

**顶层字段**：
- `chapters`（必填，非空数组）：每章一个对象，`chapter` 为正整数且不可重复（脚本自动按章号升序处理）。
- `character_profiles`（或别名 `new_characters`，可选对象）：键为已有角色姓名/别名/`CH-ID`（合并资料），或未见过的新角色姓名（自动分配未占用的 `CH-NNNN`）或指定的新 `CH-NNNN`（须同时给 `name`）。值支持 `name`、`aliases`、`profile`、`speech_style`、`speech_example`、`current_state`、`relationships`、`ties`/`unresolved_ties`、`first_appearance`。
- `snapshot`（可选对象）：基于当前最新 `state/*.json` 克隆后 deep-merge（`chapter`/`status`/`pending_loops` 由脚本托管不接受覆盖；`patch` 子对象也会 deep-merge；`time` 不传则取最新章卡 `time_end`/`time_start`）。
- `summary_note`（可选字符串）：写入当前区间摘要头部“区间主线”要点。
- `context_characters` / `context_keywords`（可选字符串数组）：透传给下一批 `build_context` 的额外角色与关键词（可替代文件里自动提取的细纲关键词做补充）。
- `context_span`（可选整数，默认取 `project.json` 的 `next_context_span` 或 **3**）：预生成的下一批共享上下文覆盖章数。默认 3 时生成 `context/第{最新章+1}-{最新章+3}章_基础上下文.md`（内部调用 `build_context(..., batch_end=起始+span-1)`，即 `build-context --chapters A-B` 的多章共享包，细纲关键词/出场角色/术语覆盖整批）；传 `1` 则生成 `context/第{最新章+1}章_基础上下文.md` 单章包。CLI `--context-span N` 优先于 JSON 与配置。

**`chapters[i]` 字段**：
- `chapter_file`（可选）：单章或多章草稿 `.md` 路径（相对项目根或绝对路径）。支持多章合写文件——脚本按 `# 第X章` 标题自动拆出目标单章交给 `promote`；省略时在 `drafts/**/*.md` 中唯一定位该章。
- `title`、`summary`、`pov`、`time_start`、`time_end`、`location`（均可选）：`title` 省略时取首行标题去掉“第X章”前缀；`summary` 省略时用本章各事件 `fact` 以“；”拼接；`pov` 支持姓名自动转 CH-ID。
- `participants`（可选）：姓名/别名/CH-ID 数组；省略时按所有人物档案的 `name`（长度≥1）与 `aliases`（长度≥2）扫描正文自动生成 CH-ID 列表（排除标题行）。纯路人/群体称谓请写进 `summary`，不要写进 `participants`。
- `events`（必填，建议 2—5 条跨章持久事实）：每项必含非空 `fact` 与连续原文 `quote`（禁 `…`/`...` 拼接）；`id` 省略时为 `EV-{ch:06d}-{seq:02d}`；`paragraphs` 省略时按 `quote` 在定稿正文非空行（含 `# 标题` 从 1 计）自动定位单段或跨段最小区间（定位不到立即报错）；显式给 `paragraphs` 时强校验引文确实落在该区间内。`participants` 省略继承本章 `participants`；`status` 固定 `canon_text`，`source.path` 固定 `manuscript/chapters/{ch:06d}.md`。`durability`、`currency`、`supersedes`、`tags` 等原事件字段原样支持；`causes`/`consequences`/`supersedes` 支持本章整数序号自动展开。**`durability`/`currency`/`supersedes` 三个生命周期字段未写时由 `promote-batch`（与单章 `promote`）自动落盘为默认值 `persistent`/`current`/`[]`**（保证每条事件都显式带三字段，不靠“缺省视为”隐式约定）；需要 `episodic`（单章动作流水）、`closed`（一次性事项已闭合）或 `supersedes`（新事件取代旧事件）时必须在输入 JSON 里显式写，脚本不会替你猜。卡内事件与 `events.jsonl` 同步写入同一组字段。

**旧事件生命周期回填**：`python <NM> maintain <root> --annotate <批注.json> [--annotate-chapter N ...] [--dry-run]` 会读取 `{"EV-000012-01": {"durability": "episodic"}, ...}`（未批注事件补默认 `persistent`/`current`/`[]`；批注里写 `supersedes` 会把目标旧事件标 `superseded` 并写 `superseded_by`），同步章节卡内对应事件字段，**不改 `fact`/`status`/`source`**；可重复执行（幂等）。`audit` 的审校提示会列出 episodic/closed 条数、已显式写入字段的章数，以及尚未写入生命周期字段的旧章（默认从 `lifecycle_advisory_min_chapter=25` 起检查）。
- 本章事件序号简写：凡 `causes`、`consequences`、`supersedes`、`source_event_ids`、`about_event_id`、`foreshadowing.events`、`payoff_event_id` 中的整数（或纯数字字符串）均解析为本章 `EV-{ch:06d}-{n:02d}`（越界报错），非数字字符串（如 `EV-000024-05`）原样作为既有事件 ID 引用。
- `characters`（可选对象）：键为角色姓名/别名/CH-ID，值为更新对象：
  - `current_state` 或 `state` 子对象 + 任何非保留顶层键：合并进人物 `current_state`，自动写入卡片 `state_changes`（含 `before`/`after`/`source_event_ids`）与人物 `state_history`（`{chapter, field, value, source_event_ids}`，每字段一条）；默认 `source_event_ids` 取该角色在本章作为参与人的事件（无则本章末条事件），可用 `source_event_ids` 覆盖。
  - `ties` 或 `unresolved_ties`：整体替换该角色 `unresolved_ties`；条数超过 `max_character_ties_warn`（默认 8）在写盘前直接报错。
  - 其他保留键：`history_note`（追加一条叙事型 `state_history`）、`state_history`（显式追加）、`knowledge`、`relationships`（按 `(target, type)` 合并，`target` 支持姓名转 ID）、`profile`、`aliases`、`speech_style`、`speech_example`、`name`、`first_appearance`、`last_appearance`。
  - 值若为字符串而非对象，视为 `history_note` 简写。未声明的新角色若在此直接带 `profile`/`aliases`/`name` 也会自动建档，否则报“未识别人物”防手滑打错名字生成重复档案。
- `state_changes` / `knowledge_changes`（可选，标准卡片格式）：`state_changes` 的 `character`/`entity_id` 支持姓名；与 `characters` 自动派生项按 `(entity_id, field)` 去重（显式项优先）。`knowledge_changes` 的 `character` 转 `character_id`，`note`/`fact` 描述同步写入人物 `knowledge`（同 `about_event_id + belief` 更新 `note` 而非重复堆积）。
- `foreshadowing`（可选对象）与 `foreshadowing_changes`（可选数组）：`{"FS-0006": "推进说明"}` 或 `{"FS-0006": {"note": "...", "events": [3], "payoff_event_id": 4, "status": "resolved", "truth_status": "canon_text"}}`。自动追加 `development_event_ids`（去重）、`open`→`advanced`（给 `payoff_event_id` 自动转 `resolved` 除非已终结）、写 `notes`（超 `max_loop_notes_chars_warn` 默认 300 字报错），并生成卡片 `foreshadowing_changes`。`truth_status` 仅在显式给出时修改。`resolved` 必须有 `payoff_event_id`；当章转为 `resolved` 时自动从各人物 `unresolved_ties` 中剔除引用该伏笔 ID 的未闭合牵挂。
- `new_terms`（可选数组）：支持术语名字符串（须已在 `terms.jsonl`）或对象 `{"term": "...", "reader_definition": "...", "quote": "正文≥8字连续解释原句"}`（也可把 `explanation` 写成原句字符串或标准 `explanation` 对象，支持 `explanation_mode`/`mode` 默认 `same_scene`、`paragraphs` 省略自动定位、`aliases`、`exclude_patterns`、`max_lag_paragraphs` 等）。整批入账后自动调用 `autofill_first_appearance` 回填客观 `first_appearance`，并由 `inspect_terms`/`validate` 严格核验解释窗口。
- `open_questions`、`supersedes` 及其他标准卡片字段：原样保留进章节卡。

**执行、回滚与收尾语义**：
1. 先在内存完成拆草稿、事件段号定位、人物/伏笔/术语展开与条数卫生预检（此阶段不写任何项目文件）；随后备份 `memory/`、`outlines/`、`context/`、`drafts/` 全部文件字节与目标 `manuscript/chapters/*.md`（及 `--input` 文件）。
2. 逐章先把“截至本章”的增量人物与伏笔账本写盘，再调用原生 `promote_chapter(..., update_outline=True, allow_unupdated_characters=False)`（因此每章落盘时账本绝不超前引用未来章事件，且原生 `last_appearance`、私造词、术语解释与 `validate` 硬闸全部生效），并核对正史与定稿文本逐字一致。
3. 全部章成功后依次执行 `autofill_first_appearance` → 删除已定稿草稿（仅删 `drafts/` 下且文件内全部章节都在本批的草稿，清理空子目录）→ 写最新快照（`pending_loops` 仅含 `open`/`advanced`）→ 重建覆盖最新章的真实闭区间摘要（`memory/summaries/{start:06d}-{end:06d}.md`，删除同起点旧临时摘要；内容用 `- ` 要点行以便 `build-context` 压缩保留）→ 清理 `context/` 旧基础上下文与盲审包并预生成未来 `context_span` 章（默认 3 章）共享上下文（`context/第A-B章_基础上下文.md` 或单章 `第A章_基础上下文.md`，`context/` 只留 1 份，供下一批续写直接 Read 免重跑 `build-context`）→ `maintain` → `validate_project` + `audit_project`。
4. 若收尾出现任何 `validate`/`audit` error，或出现调用前不存在的新增 `validate` warning（默认 `strict_warnings=True`），**恢复全部备份字节、删除本次新建文件、还原草稿与输入 JSON**，不留半截状态。成功后默认删除 `--input` 清单（`--keep-input` 保留）、默认删草稿（`--keep-drafts` 保留）。CLI 开关：`--keep-drafts`、`--keep-input`、`--keep-context`、`--no-context`、`--context-span N`、`--no-update-outline`、`--allow-coined-terms 词`（同 `promote` 须作者知情同意）、`--allow-new-warnings`（允许新增警告而不回滚）。
