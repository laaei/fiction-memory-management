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
  world/                         # 地理、势力、规则、物品等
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
- `speech_style`、`speech_example`：说话风格说明与一句典型台词（用于续写时保持角色口吻一致）；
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
- `recent_tail_chars`（默认 `1800`）：默认纳入的**上一章结尾原文字符数**（承接即时动作与语气）；`--full-recent` 则改为输出 `recent_raw_chapters` 章全文。
- `max_context_characters`（默认 `6`）：人物区默认完整紧凑展开的角色数上限（显式 `--character` 指定的角色与 POV 保证全展开）；其余角色仅一行 `current_state` 或索引。
- `summary_max_chars`（默认 `2000`）：覆盖上一章的分层摘要压缩上限（优先保留标题与 `- ` 要点行）。
- `world_section_budget_chars`（默认 `1800`）：单个世界设定文件最多展开的相关小节字符数；≤700 字小文件直接全带。
- `max_world_total_chars`（默认 `5200`）：世界规则区全部展开小节的总字符预算，**跨所有世界文件按相关度得分统一竞争**，避免文件名排序靠后的重要规则被排在前面的大文件挤掉。
- 事件与冷库保鲜相关配置（`maintain` / `validate` 共用）：`character_history_keep`（默认 `20`）、`character_source_refs_keep`（默认 `30`）、`max_character_ties_warn`（默认 `8`）、`max_loop_notes_chars_warn`（默认 `300`）。

CLI 单块恢复全量开关（不必动整包预算）：`--full-world`、`--full-recent`、`--full-events`、`--full-character-history`、`--world 文件名`、`--max-events N`、`--max-loops N`；`--full` 一键恢复全部原文/完整 JSON 大包。生成时 `--stats` 或查看文件末尾统计行可核对字符数与估算 token。拿到精简上下文包后应按路径+段号定点 Read，严禁再全量 Read 全部设定/人物/正文文件把预算省下的 token 花回去。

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
