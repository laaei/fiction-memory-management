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
- **确定性校验**：检查 JSON、重复 ID、章节编号、正文连续引文及段落号区间、章节卡与事件账双写一致性、外键引用、人物 `last_appearance`、状态快照与细纲状态同步。
- **事务式入账（`promote`）**：正文、章节卡、事件账与细纲状态一次写入，漏更新角色或校验失败自动全量回滚并保留旧正文版本。
- **规划审校（`audit`）**：汇总结构校验，并提醒过期伏笔窗口、旧上下文缓存与后续细纲衔接核对清单。
- **预算受控且防饿死的上下文组装（`build-context`）**：默认硬预算 `max_context_chars: 25000` 字符（约 1.5—1.8 万 token，较旧版 10 万字符/约 7 万 token 的全量倒包缩减约 75%）；超预算时在各板块预生成的多档无损 Markdown 版本间按价值降级（不切碎 JSON、不丢 `current_state`/上一章结尾/本章与后续细纲）。世界规则跨文件按相关度竞争小节额度（附未展开目录索引），上一章只默认带结尾 1800 字原文，卡片合并速览，事件单行紧凑格式按关键词+近期因果排序，人物保留完整 `current_state` 与近期历史。**全量能力不丢失**：`--full` 一键恢复全量原文/完整 JSON 大包，`--full-world`/`--full-recent`/`--full-events` 单独恢复某块，`--budget N` 自定义预算，`--stats` 打印各板块字数与 token 估算。拿到精简包后应按路径+段号定点 Read，禁止再全量重读所有设定/人物/正文把省下的 token 花回去。
- **新名词/术语首现解释账本（`terms.jsonl`）**：专治“设定文档里写了、模型知道，正文第一次冒出来却不解释（如星元、星兽、破限），读者看懵”。自动从正文计算真实首现位置（支持别名与防子串误伤 `exclude_patterns`），强校验首现当章就近解释引文（≥8字连续原文、段号区间、窗口含词）与读者一句话定义 `reader_definition`；跨章延后解释须作者批准（`author_approved: true`）并受兑现期限约束。配套 `terms` 命令提供账本检查、客观首现 `--autofill` 回填与草稿首现窗口预检 `--draft`；`promote` 原子合并章节卡 `new_terms` 并对未解释首现词自动回滚。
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
检索相关记忆并续写第181章
检查这一章是否虚构了过往情节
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

### 4. 事务式定稿入账（`promote`）

当作者确认草稿定稿后，先写好该章完整章节卡并更新出场人物档案（含 `last_appearance`），再执行：

```bash
python scripts/novel_memory.py promote "/path/to/your/novel" \
  --card drafts/card_000019.json \
  --chapter-file drafts/chapter_000019.md \
  --update-outline
```

若覆盖已有正史，旧正文先备份至 `manuscript/revisions/`；若漏更新出场角色 `last_appearance`、章节卡 `new_terms` 未在账本登记、本章检出疑似私造未登记新名词（`coined_term_gate` 默认 `error`）或入账后 `validate` 报错（含新首现术语未解释），所有改动自动回滚。`new_terms` 既支持术语名字符串（须已在 `terms.jsonl`），也支持直接写 `{term, reader_definition, explanation}` 对象由 `promote` 一并原子合并入账。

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
  characters/                # 人物当前状态与历史
  events.jsonl               # 事件流水账
  foreshadowing.jsonl        # 伏笔与未结关系
  terms.jsonl                # 术语/设定名词账本（读者定义与首现解释引文）
  world/                     # 世界设定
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

## 运行测试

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
- `check-draft <root> --draft ... [--new-term 词 ...] [--write-qc-report ...] [--suggestions-out ...] [--strict]`：一条命令完成自动拆章、字数/质检/去味/钩子复刻评分、红线与私造词检查、跨章顺序术语首现验证，并自动生成可直接过 `inspect_terms` 强校验的 `new_terms` JSON 与完整 Markdown 质检报告。详见 `SKILL.md`《批量续写 2—4 章极速路径》与阈值速查表。
