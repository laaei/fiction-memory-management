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

### 1. 一次拿上下文（优先复用定稿时已预生成的批量包）
- **先查 `context/` 是否已有覆盖本批的预生成包**：`promote-batch` 定稿收尾默认已生成未来 3 章共享上下文（如定稿到 27 章后生成 `context/第28-30章_基础上下文.md`，等价于 `build-context --chapters 28-30`）。若本次要写的章号都落在该包覆盖范围内、且期间没有新定稿改动正史，**直接 Read 该文件即可，严禁再手动跑一次 `build-context`**。
- 只有以下情况才重跑生成（`--output context/第A-B章_基础上下文.md --force`，单章改用 `--chapter N`）：本批超出预生成包覆盖范围（如要写 4—5 章或从更后章节起写）、或确需追加细纲外 `--character CH-xxxx`：
  `python <NM> build-context <root> --chapters A-B --output context/第A-B章_基础上下文.md --force`
- 拿到包后**只读这个包**，缺漏按包内“路径+段号”定点 `Read` 或小范围 Grep 补，不再整目录重读设定与人物档。预算与 `--full-world` 等局部补全开关见 `references/memory-schema.md` §8.6（默认预算 `max_context_chars: 25000`）。

### 2. 对话内简纲（不落盘）
- 整批 200—400 字理清：各章核心冲突与章末钩、**新名词首现与解释位置**（拿不准的词用 `terms <root> --draft <草稿> --term 词` 查正史首现与窗口）、旧事件回述 ID（`EV-...`）、不可改的既有事实、后续 3—5 章 `planned` 防撞结论，以及最近章节卡 `open_questions` 中本批该答的项。
- **现实逻辑与战力三问**先自答：①事故/立功后的第一处置是否合人情权责（先救治嘉奖、追责真凶，不让功臣先自证不赔）？②机构/赛事层级是否配得上它发的奖励权限（地方小赛不直接决定更高层势力核心序列）？③强敌来源是否撑得起战力天花板（本地普通校不能凭空压过本地第一，强敌须来自更高层级地图或足够强的跨星选手）？

### 3. 写草稿与局部修改
- 单章独立文件落盘：`drafts/第A-B章/第N章.md`（或单章路径），首行 `# 第N章　标题`。也支持把多章写进一个草稿文件，`check-draft` 会自动拆章；但优先单章独立文件，方便逐章 `promote` 与局部修改。
- 改稿优先局部 `Edit`，**禁止为压字数整批重写**。同一文件多处改动顺序执行（或脚本 `assert count==1` 后一次写盘），严禁对同一文件并行 `Edit` 造成写覆盖；但**首次写多章独立草稿文件时可在同一轮并行 `Write` 不同文件**（互不写同一目标），省下逐章分轮落盘的往返。

### 4. 机器预检（进盲审前必须 PASS，一条命令同时跑 `check-draft` 与 `validate`）
```bash
python <NM> check-draft <root> --draft drafts/第A-B章/第A章.md drafts/第A-B章/第B章.md --new-term 新词1 --strict --with-validate
```
通过后须同时满足 `check-draft` PASS 与末尾 `validate 合并检查：0 错误，0 警告`（仅剩警告也要消掉再进盲审）。
**按定位清单一次改全（禁挤牙膏式返工）**：未过时 `逐条定位清单` 一次列出所有超长对话原句（不再只给前3句）以及带精确 `段N`+原句的禁词/元话语/拉丁字母/去味命中项。直接按 `段N` 与原句片段局部 `Edit`，**不要为找句子反复整章 Read 草稿，也不要分批只改前几项**。同一文件多处改动顺序 `Edit`（不并行改同一文件）。`--new-term` 里已登记旧词不再打印空 `{}` 建议块；新词建议只取 `term` 与解释段参考，`reader_definition` 须自己核准通俗定义。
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
1. **生成盲审包**：`python <NM> reader-audit <root> --draft <本批草稿路径...> --force`（别名 `blind-review`；只含 `< 待审最小章号` 的正史与待审稿，物理隔离细纲/设定/账本；循环期间每轮 `--force` 覆盖同一包文件）。把终端打印的 `【干净子代理派发提示】`**原样**交给一个**全新的只读子代理**（派发提示只作索引，完整边界与格式规则已在包内第〇/六节，子代理 Read 包即得，不要自行扩写复述）。**主会话严禁 Read 盲审包全文**；当前环境无子代理能力时请作者在新会话执行。
2. **每轮换全新干净上下文**：**严禁 resume/复用上一轮子代理会话，严禁把上一轮报告喂给新一轮盲审员**。子代理只读盲审包并按提示定点 Grep/Read 前序正史，报告直接在回复里返回、不落盘。
3. **主会话二次裁决（用 `excerpt` 批量核证，禁整章 Read/Grep 轰炸）**：盲审报告是读者第一感数据，**不是照单全改**。先一条命令把报告引用的草稿段与正史段原句批量取回（段号按非空行含标题计，与盲审包一致）：
   ```bash
   python <NM> excerpt <root> --draft <本批草稿路径...> --ref 25:18,24:47,24:53-55
   ```
   核对原句后分三类处理：真穿帮/首现漏解释（局部 `Edit` 修）／B 级伏笔留白（对照细纲，不剧透改走向，只补最小感知锚点）／误报（附正史 `章+段+短引` 驳回）。改完用 `check-draft --strict --with-validate`（或沿用独立 `check-draft`+`validate`）一次复检到 0 错 0 警。汇报按条号+段号引用，不整段转贴子代理原文。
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

**效率铁律**：定稿机械同步全部交给 `promote-batch`。**严禁手写任何临时 `.py` 定稿/同步脚本**；严禁把同一事实在章节卡、人物档案、快照、摘要里手抄三四遍；不要为重算段号或查字段格式去重读草稿全文、整读人物 JSON 或脚本源码（段号、角色名转 CH-ID、账本派生全由脚本完成）。

1. **只写一份紧凑 JSON**（如 `drafts/promote_batch.json`，用一次 `Write` 落盘）：
   ```json
   {
     "character_profiles": {"戈娅": {"aliases": ["阿娅"], "profile": {"身份": "磐石星人族"}, "speech_style": "直爽"}},
     "chapters": [
       {
         "chapter": 25,
         "chapter_file": "drafts/第25-27章/第25章.md",
         "summary": "本章因果概要100—200字（写一次，卡片与区间摘要共用）",
         "time_start": "可选", "time_end": "可选", "location": ["可选"],
         "events": [
           {"fact": "跨章约束事实（2—5条/章）", "quote": "正文连续原句，禁省略号", "supersedes": ["EV-被覆盖旧事件"]},
           {"fact": "第二条约束事实", "quote": "另一处连续原句"}
         ],
         "characters": {"楚不见": {"location": "擂台", "injury": "右肩好转", "ties": ["精简后未结牵挂≤8条"], "history_note": "可选叙事总结"}},
         "knowledge_changes": [{"character": "沈医生", "about_event_id": 2, "note": "知道放行结果"}],
         "foreshadowing": {"FS-0006": {"note": "最新有效结论≤200字", "events": [2]}},
         "new_terms": [{"term": "本章新词", "reader_definition": "通俗定义", "quote": "正文≥8字解释原句"}],
         "open_questions": ["可选未决问题"]
       }
     ],
     "summary_note": "可选，一句话点明本批区间主线",
     "snapshot": {"time": "可选快照时间", "competition_and_university": {"qualifier_status": "可选覆盖子字段"}}
   }
   ```
   速记规则（完整字段见 `references/memory-schema.md` §9.3）：
   - 事件 ID 自动为 `EV-{章:06d}-{序号01起:02d}`；`quote` 自动定位非空行段号（支持跨段，逐字校验）；`about_event_id`/`source_event_ids`/`causes`/`events`/`payoff_event_id` 写**本章整数序号**（如 `2`）自动转本章事件 ID，写 `EV-` 全 ID 则引用其他章事件。
   - `characters` 里非保留键直接补丁进 `current_state` 并自动派生卡片 `state_changes` 与人物 `state_history`；`ties` 替换 `unresolved_ties`；新角色放 `character_profiles`（自动分配 CH-ID，或键写指定 CH-ID）也可直接在章 `characters` 里带 `profile` 首次声明；`chapter_file` 在 `drafts/` 下唯一时可省；`participants` 省略时按姓名/别名自动扫描正文（路人群体写进 summary，别塞名字触发误扫）。
   - 伏笔 `truth_status` 除非显式写否则保持原值；`resolved` 必须给 `payoff_event_id`（可用序号整数）。`new_terms` 只放本章正史首现词（已解释过的旧词不重复塞）。
2. **跑一条命令**：
   ```bash
   python <NM> promote-batch <root> --input drafts/promote_batch.json
   ```
   - 内部逐章调用原生 `promote_chapter`（事务入账正文/卡/事件/terms 并翻细纲 `canon_text`，`last_appearance`/私造词/首现解释/外键 `validate` 硬闸一个不放宽）+ 外层全量字节备份：任一章失败、私造词拦截、`notes`>300 字、`ties`>8 条或收尾出现 `validate` 错误/新增警告，**整批回滚且草稿与输入 JSON 原样保留**，直接按报错修正 JSON 重跑即可。
   - 成功自动收尾：回填术语客观 `first_appearance` → 更新最新快照（`pending_loops` 仅 `open/advanced`）与当前真实区间摘要 → 删除已定稿草稿（仅当该文件所有章都在本批内）与 `context/` 旧缓存，并预生成**下一批未来 3 章共享上下文**（如 `context/第28-30章_基础上下文.md`，`context/` 只留 1 份；默认 3 章，可用 `--context-span N`、JSON `context_span` 或 `project.json` 的 `next_context_span` 调整，传 1 生成单章包）→ `maintain` + `validate` + `audit` → 删除输入清单。其余开关：`--keep-input` / `--keep-drafts` / `--keep-context` / `--no-context`。
3. **只核对终端精简报告**：确认 `0 错 0 警`，按 `audit` 列出的后续 `planned` 细纲行逐条人工核对无赛程/名额/伤病/认知冲突即交付（细纲行内容若与最新正文冲突，同步改该行文字但保持 `planned`）。原单章 `promote --card ... --chapter-file ... --update-outline` 保留，仅用于特殊单章微调。

## 资源

- `references/memory-schema.md`：目录、JSON 字段、信息状态、事件生命周期/冷库、上下文预算、术语账本与 `promote` / `promote-batch`（§9.3）事务规范。
- `references/retrieval-and-audit.md`：场景检索、人物再登场、回述与连续性审校、读者盲审细则（§8，含 §8.6 自动盲审循环与止损判据）。
- `assets/templates/`：章节卡、人物、事件、伏笔、术语等模板（`init` 时自动复制到小说项目）。
- `scripts/novel_memory.py`：CLI 入口（`init` / `build-context` / `check-draft` / `excerpt` / `reader-audit`（别名 `blind-review`）/ `terms` / `promote` / `promote-batch` / `validate` / `audit` / `maintain`），核心拆在 `scripts/novel_mem/` 包，仅用标准库。改脚本后须在 skill 根目录跑 `python -m unittest discover -s scripts -p "test_*.py" -v` 全过。
