---
name: long-novel-memory
description: 长篇小说、网文多章节连续叙事的记忆与创作流程管理。维护带原文出处的章节卡、分层摘要、人物状态、事件、伏笔、术语首现与角色认知账本；续写、改稿、回收伏笔、人物再登场时检索正史并校验连续性；章节草稿写完后自动进入“读者盲审—二次裁决修订—复检”闭环（最多 3 轮、争取第 2 轮收工），定稿确认后再事务式入账。触发词：小说记忆、章节摘要、人物档案、伏笔管理、时间线、术语首现、续写一致性、读者盲审、盲读审校。
agent_created: true
---

# 长篇小说记忆管理

## 目标

定稿正文（`manuscript/chapters/`）是唯一最高事实源；账本与细纲只是带引文的索引和计划。允许创造新情节，禁止把无出处的新设定伪装成已发生事实，禁止让草稿污染正史。

## 核心铁律

1. **五种状态分清**：`canon_text` / `author_setting` 是既有事实；`planned`（计划）、`inferred`（推测）、`retconned`（已废弃）不得当已发生事实写。
2. **事实必须带出处**：记录 `第X章 + 段号（非空行含标题从 1 计）+ 连续原文短引`；引文不得用省略号拼接两处。检索只用于找候选，断言前回查正文。“正文没写”等于未知，不等于否定。
3. **角色认知 ≠ 客观事实**：角色可撒谎、误解或不知情，不因此改客观事件。伏笔的 `fact_status: canon_text` 只表示“埋设这一幕发生过”，`true_meaning` 能否写要看 `truth_status`（默认 `planned`，正文揭示或作者拍板前角色不得断言）。
4. **细纲状态不背书细节**：细纲行标 `canon_text` 只是索引，其中正文没有的解读仍是错误记录。定稿新章后必查后续 3—5 章 `planned` 行是否被本章新赛程/伤病/积分/位置/知情范围撞车。
5. **草稿隔离**：草稿只进 `drafts/`、细纲保持 `planned`；未经作者确认定稿，绝不改账本/角色状态/时间历法、绝不 `promote`。
6. **作者懂 ≠ 读者懂（首现解释）**：设定性名词在正史首次出现时，须在首现同段或就近窗口（默认后 10 个非空段内）用一两句自然话讲清“是什么/干什么用/代价”。只有作者本人能批准 `deferred`（`author_approved: true` + `explain_by_chapter`），模型严禁代填。
7. **不私造名词**：不随手发明设定里没有的器物/药剂/功法名（`coined_term_gate` 会在 `promote` 拦截回滚）。确为设定新物先补设定并登记 `terms.jsonl` 或卡内 `new_terms`；误写已有词按提示改回；普通日用品豁免须作者知情同意。严禁为过关把真设定词塞进 `term_discovery_ignore`。
8. **事件账只记跨章约束事实**：每章 `events` 记 2—5 条后文有约束力的事件（积分名次、医嘱伤病、资格得失、立场约定、规则生效），并与 `events.jsonl` 同步双写同 ID 同内容。单章动作流水写进卡片 `summary` 或标 `durability: "episodic"`；被覆盖的旧事件用新事件 `"supersedes": ["EV-旧ID"]` 退役（只改生命周期元数据，不删 ID）。
9. **省上下文纪律**：不整目录全量 Read `memory/world/`、人物 JSON、章节卡、`events.jsonl`、`memory/character_history/` 冷库、摘要或 `terms.jsonl`；不读脚本源码查阈值（`check-draft` 会打印全部结果）。确需核对只按路径+段号 `Read(offset, limit)` 或小范围 Grep（带 `head_limit`）。
10. **零过程文档税**：不生成 `写作简报.md`、`_质检汇总.md`、`_连续性与回述审校.md`、`盲审报告.md` 等中间文档；简纲、裁决和汇报直接在对话内给。

## 任务路由与初始化补建

- **续写/改稿章节**：走下方《写章节默认流程》（含默认自动盲审闭环）。
- **单独审已发正史/点名审某稿**：走下方《单独读者盲审》。
- **新建项目**：确认目录后运行 `python scripts/novel_memory.py init <小说根目录>`（只建缺失文件，不覆盖已有内容）。
- **补建记忆**：按章序读定稿正文（不靠摘要生成卡片）→ 填章节卡并双写事件 → 一次更新人物档案全套字段（`current_state`/`state_history`/`last_appearance`/`relationships`/`knowledge`/`unresolved_ties`/`source_refs`）→ 每十章闭区间摘要（临时摘要写真实覆盖区间名）→ `validate` + `audit`。已有项目结构不同先映射或非破坏迁移，不移动原稿。字段细节读 `references/memory-schema.md`，连续性核对清单读 `references/retrieval-and-audit.md`。

## 写章节默认流程（单章与批量 2—4 章通用）

> 单章或一次 2—4 章批量续写**共用这一条链**。不要“写一章入账一章再写下一章”，也不要跳过自动盲审闭环直接交稿。下文 `<NM>` 指 `scripts/novel_memory.py`（用本机 Python 运行）。

### 1. 一次拿上下文
- 批量只跑一次：`python <NM> build-context <root> --chapters A-B --output context/第A-B章_基础上下文.md --force`（共享打包后 5 章前瞻细纲、角色 `current_state`、相关事件/伏笔/术语与世界小节；细纲外确定出场角色可加 `--character CH-xxxx`）。单章改用 `--chapter N`。
- 拿到包后**只读这个包**，缺漏按包内“路径+段号”定点 `Read` 或小范围 Grep 补，不再整目录重读设定与人物档。预算与 `--full-world` 等局部补全开关见 `references/memory-schema.md` §8.6（默认预算 `max_context_chars: 25000`）。

### 2. 对话内简纲（不落盘）
- 整批 200—400 字理清：各章核心冲突与章末钩、**新名词首现与解释位置**（拿不准的词用 `terms <root> --draft <草稿> --term 词` 查正史首现与窗口）、旧事件回述 ID（`EV-...`）、不可改的既有事实、后续 3—5 章 `planned` 防撞结论，以及最近章节卡 `open_questions` 中本批该答的项。
- **现实逻辑与战力三问**先自答：①事故/立功后的第一处置是否合人情权责（先救治嘉奖、追责真凶，不让功臣先自证不赔）？②机构/赛事层级是否配得上它发的奖励权限（地方小赛不直接决定更高层势力核心序列）？③强敌来源是否撑得起战力天花板（本地普通校不能凭空压过本地第一，强敌须来自更高层级地图或足够强的跨星选手）？

### 3. 写草稿与局部修改
- 单章独立文件落盘：`drafts/第A-B章/第N章.md`（或单章路径），首行 `# 第N章　标题`。也支持把多章写进一个草稿文件，`check-draft` 会自动拆章；但优先单章独立文件，方便逐章 `promote` 与局部修改。
- 改稿优先局部 `Edit`，**禁止为压字数整批重写**。同一文件多处改动顺序执行（或脚本 `assert count==1` 后一次写盘），严禁对同一文件并行 `Edit` 造成写覆盖。

### 4. 机器预检（进盲审前必须 PASS）
```bash
python <NM> check-draft <root> --draft drafts/第A-B章/第A章.md drafts/第A-B章/第B章.md --new-term 新词1 --strict
python <NM> validate <root>
```
硬指标速记（详细问题段号以 `check-draft` 输出为准，不要打开脚本源码查；可用 `--write-qc-report` 打印全套报告，非必要不落盘）：
- 纯汉字 2000—3000（`min_chinese_chars`/`max_chinese_chars` 可调；含题 ≤3000 最稳）；对话占比 20%—55%；`quality_selfcheck` ≥85（`--qc-min-score` 可调）；去味率 ≥85；钩分单章 ≥7.5 且批次均分 ≥7.5。
- 对话单句 ≤32 字（**按 `。！？` 切分**，分号/省略号不切；`max_dialogue_sentence_chars` 可调）；>120 字长段占比 ≤15%。
- 末段用**非对话陈述句**收钩（脚本常漏检引号收尾的钩子），末 80 字带钩信号（`？`/`！` 收尾或转折/突发词），末 200 字带强钩（5★ 如刀/血/倒计时，4★ 如却/必须/下一个）或爽点词。
- 去味避开机械对仗（`不是……而是……`）、`不由得/忍不住/不禁`、整段 >200 字无句号等。
- 正文零拉丁字母（`ban_latin_in_body`）、零元话语（`第X章/本章/前文/上文/读者/作者/剧情/细纲`）、零 `project.json` `banned_phrases` 项目禁词、零“认”字 AI 腔（`也没认/还没认/都没认/我认了/认栽`）。
- `--new-term` 会验证首现解释窗口（`max_lag` 默认 10 个非空段、含词且引文 ≥8 字）并生成 `new_terms` JSON；定稿前把 `reader_definition` 核成准确通俗定义（不照抄自动截取的残缺句），必要时配 `exclude_patterns` 防复合词子串误伤。

### 5. 自动读者盲审—修复闭环（默认必跑，不等作者开口）
草稿 `check-draft --strict` PASS、`validate` 0 错 0 警后，**必须自行完成盲审闭环再交付**。严禁把第一遍机器质检稿直接交给作者、或等作者说“盲审一下”才做。仅当作者明说“这次免盲审”时才跳过。

每轮四步（细则与裁决表见 `references/retrieval-and-audit.md` §8）：
1. **生成盲审包**：`python <NM> reader-audit <root> --draft <本批草稿路径...> --force`（别名 `blind-review`；只含 `< 待审最小章号` 的正史与待审稿，物理隔离细纲/设定/账本；循环期间每轮 `--force` 覆盖同一包文件）。把终端打印的 `【干净子代理派发提示】`**原样**交给一个**全新的只读子代理**；当前环境无子代理能力时请作者在新会话执行。
2. **每轮换全新干净上下文**：**严禁 resume/复用上一轮子代理会话，严禁把上一轮报告喂给新一轮盲审员**。子代理只读盲审包并按提示定点 Grep/Read 前序正史，报告直接在回复里返回、不落盘。
3. **主会话二次裁决**：盲审报告是读者第一感数据，**不是照单全改**。回查正史段号后分三类处理：真穿帮/首现漏解释（局部 `Edit` 修）／B 级伏笔留白（对照细纲，不剧透改走向，只补最小感知锚点）／误报（附正史引文驳回）。改完重跑 `check-draft --strict` 与 `validate`。汇报按条号+段号引用，不整段转贴子代理原文。
4. **成本收益与轮次硬上限（80/20 原则：用十分成本拿八分效果，不花九成成本追最后一分）**：
   - **一轮 = 一次子代理盲读 + 一次裁决修订。最多 3 轮，争取第 2 轮收工，严禁第 4 轮。**
   - **第 1 轮后**：优先修确证穿帮（时间/数字/积分/赛制/伤病道具/越权知情/首现零解释/与正史矛盾）和卡剧情的因果断点；无伤大雅的口吻洁癖少纠缠。
   - **第 2 轮后（目标收工点）**：重点核“上轮采纳项是否修净 + 有没有改出新矛盾 + 有无新的 A 级硬伤”。只要**无新增 A 级硬伤、上轮采纳项已闭环、机器质检 PASS**，**立即收工**；第二轮新冒出的 C 级措辞建议与可选 B 级点作为可选建议汇报作者即可，不再开第三轮。
   - **第 3 轮（仅兜底）**：仅当第 2 轮仍有未清 A 级硬伤或改稿引入新穿帮时才修并做第 3 次盲读。第 3 次盲审后只把残留 A 级硬伤在主会话直接改掉并复检 `check-draft`/`validate`，**不再跑第 4 次盲审，直接强制收工**。
5. **收尾清理**：loop 全部结束后统一删除 `context/盲读审校包_*.md` 临时包（除非作者要求保留），不在循环中途留多份包。

### 6. 交付草稿
- 保持细纲 `planned`、不改账本、不 `promote`（也不把细纲临时改成 `draft` 再擦回）。若细纲行中的对手/赛制等描述因修订与正文不符，可同步更新该行文字，但状态保持 `planned`。
- 对话内简明汇报：草稿路径、字数/质检/钩分结果、盲审轮次与各轮采纳/驳回要点、遗留可选建议与待作者拍板项。作者确认定稿后再走《定稿后写回》。

## 单独读者盲审（非创作后自检）

作者单独要求审已定稿章节或某份旧稿时，同样用 `reader-audit` + 全新只读子代理 + 主会话二次裁决（`--chapters A-B` 审正史，`--recent-full N`、`--budget 48000` 可调，`--budget 0` 不限预算）。**审已定稿正史时默认只交 A/B/C 报告与修改建议，不直接改已定稿正文**（除非作者明确让改）；独立审校不强制跑多轮 loop，只有作者要求闭环修改时才按上面轮次上限执行。

## 定稿后写回（仅作者确认定稿后）

严格顺序执行，完整字段规范与回滚语义见 `references/memory-schema.md` §8.5—9.2：

1. **建卡与 `new_terms`**：按定稿正文填章节卡（事件 2—5 条、引文与段号逐字核对并双写 `events.jsonl`）；本章首现术语写进卡 `new_terms` 对象（`reader_definition` 手写准确定义，`explanation.paragraphs/quote` 指向本章真实解释句，前章已解释过的词不重复塞）。
2. **先更新人物与伏笔**：全部出场角色更新 `current_state`、`state_history`（引用新事件 ID）、`last_appearance = 本章`、`relationships`、`knowledge`、`unresolved_ties`、`source_refs`；伏笔按正文更新 `status`、`development_event_ids`、`payoff_event_id`、`truth_status`。
3. **事务入账**：
   ```bash
   python <NM> promote <root> --card drafts/card_N.json --chapter-file drafts/chN.md --update-outline
   ```
   `promote` 原子写入正文、卡片、`events.jsonl`、`terms.jsonl` 并翻转细纲状态（覆盖正史不留 `manuscript/revisions/` 备份文件，回滚靠内存快照）；旧状态被覆盖的事件在新事件写 `"supersedes": ["EV-..."]` 同事务退役。漏更新出场角色 `last_appearance`、`new_terms` 未登记、检出私造词或入账后 `validate` 报错会自动整体回滚（纯路人章确需豁免须人工确认后用 `--allow-unupdated-characters`）。入账后可跑 `terms <root> --autofill` 补客观首现章段。
4. **闭环收尾**：核对/更新 `state/` 快照（`pending_loops` 不含已闭合伏笔）→ 重建受影响区间摘要（满十章用标准闭区间名）→ 删除已定稿草稿、`context/` 下对应旧上下文包与临时脚本，为下一章 `build-context --force` 生成新缓存（`context/` 平时只留 1 份下一章上下文）→ 依次运行：
   ```bash
   python <NM> maintain <root>
   python <NM> validate <root>
   python <NM> audit <root>
   ```
   达到 `validate` 0 错误 0 警告；逐条处理 `audit` 提醒，人工核后续 `planned` 细纲与最新正史无冲突，并用 `terms` 查看未登记候选词提示（手工精简超长 `unresolved_ties` >8 与伏笔 `notes` >300 字，不用关键词脚本盲删）。

## 资源

- `references/memory-schema.md`：目录、JSON 字段、信息状态、事件生命周期/冷库、上下文预算、术语账本与 `promote` 事务规范。
- `references/retrieval-and-audit.md`：场景检索、人物再登场、回述与连续性审校、读者盲审细则（§8，含 §8.6 自动盲审循环与止损判据）。
- `assets/templates/`：章节卡、人物、事件、伏笔、术语等模板（`init` 时自动复制到小说项目）。
- `scripts/novel_memory.py`：CLI 入口（`init` / `build-context` / `check-draft` / `reader-audit`（别名 `blind-review`）/ `terms` / `promote` / `validate` / `audit` / `maintain`），核心拆在 `scripts/novel_mem/` 包，仅用标准库。改脚本后须在 skill 根目录跑 `python -m unittest discover -s scripts -p "test_*.py" -v` 全过。
