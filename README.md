# Fiction Memory Management

一个用于长篇小说创作的 WorkBuddy Skill：以定稿正文为事实源，通过分层摘要、结构化账本、场景检索和原文引文校验，降低多章节创作中的遗忘、状态冲突与“虚构既有情节”。

**English summary:** A WorkBuddy skill for continuity-aware, long-form fiction writing with evidence-backed memory, structured story state, and chapter-specific context assembly.

仓库名为 `fiction-memory-management`，安装后的 Skill 名称为 `long-novel-memory`。

## 核心能力

- **分层摘要**：按十章等固定区间组织概要，支持逐层汇总与修订后重建。
- **章节卡**：记录事件、状态变化、角色认知和伏笔变化，并保留原文出处。
- **结构化账本**：维护人物、事件、伏笔、未结关系、物品与世界设定。
- **场景化检索**：按章节、人物和关键词组装上下文，避免把整本书塞入提示词。
- **正史隔离**：区分正文事实、作者设定、未来计划、模型推测和已废弃设定。
- **连续性审校**：检查回述、时间线、人物状态、物品归属、角色认知与伏笔回收。
- **确定性校验**：检查 JSON、重复 ID、章节编号及正文连续引文。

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

可以重复传入 `--character` 和 `--keyword`。生成的上下文是检索起点，关键事实仍需回查正文；实际创作时还应补充别名和语义相关检索。

### 3. 校验记忆文件

```bash
python scripts/novel_memory.py validate "/path/to/your/novel"
```

校验通过表示结构和引文可验证，不等于语义连续性完全正确。人物动机、视角可知性、时间逻辑等仍需单独审校。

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
- 章节写作简报

初始化项目时，这些模板会复制到小说的 `memory/templates/`。

## 运行测试

```bash
python -m unittest discover -s scripts -p "test_*.py" -v
```

测试覆盖非破坏性初始化、上下文组装、正文引文校验及伪引文拒绝。

## 贡献

欢迎提交 Issue 和 Pull Request。修改脚本时请运行测试；修改字段规范时请同步更新模板与参考文档。不要提交私人小说正文、访问令牌或其他敏感信息。

## 许可证

本项目采用 [MIT License](LICENSE)。
