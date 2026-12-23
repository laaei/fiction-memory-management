# 记忆结构与字段规范

## 1. 目录约定

```text
manuscript/
  chapters/000001.md             # 定稿正文
  revisions/                     # 可选：旧版正文与修订说明
drafts/                          # 未定稿内容，不进入正史
context/                         # 为具体章节组装的临时上下文
memory/
  project.json                   # 项目配置
  chapter_cards/000001.json      # 每章结构化记忆
  summaries/
    000001-000010.md
    000001-000100.md
  characters/CH-0001.json        # 人物档案与状态历史
  events.jsonl                   # 每行一个事件
  foreshadowing.jsonl            # 每行一个伏笔或未结关系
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

## 4. 章节卡

章节卡由定稿正文直接抽取，包含：

- `chapter`：整数章节号，与六位文件名一致。
- `title`、`status`：章节标题与记忆状态。
- `summary`：通常100至300字，以完整表达因果为准，不机械限制。
- `pov`、`time_start`、`time_end`、`location`。
- `participants`：稳定实体ID数组。
- `events`：本章事件数组，事件ID建议为 `EV-000037-01`。
- `state_changes`：变化前后的字段及来源事件ID。
- `knowledge_changes`：知道、误解、怀疑、遗忘等认知变化。
- `foreshadowing_changes`：伏笔的埋设、推进、回收或废弃。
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
- `tags`：供检索使用，不代替事实描述。

对对话事件记录“某角色声称某事”，除非正文另有证据，不直接记录为客观事实。

## 6. 人物档案

保存稳定身份和随时间变化的历史：

- `id`、姓名、别名、称呼、外貌和基础设定；
- `first_appearance`、`last_appearance`；
- `current_state`：位置、伤病、持有物、目标、关系等当前值；
- `state_history`：每次变化的章节、值和来源事件；
- `relationships`：对象ID、关系、认知偏差和变化历史；
- `knowledge`：知道或误判的事件；
- `unresolved_ties`：承诺、债务、误会、仇怨、共同秘密；
- `source_refs`：相关章节和事件ID。

更新当前状态时不得删除历史。小人物再登场前同时读取 `current_state`、相关历史和 `unresolved_ties`。

## 7. 伏笔与未结关系

统一使用伏笔账追踪：

- `id`、`type`：`foreshadowing`、`promise`、`debt`、`mystery`、`misunderstanding` 等；
- `status`：`open`、`advanced`、`resolved`、`abandoned`；
- `setup_event_ids`、`development_event_ids`、`payoff_event_id`；
- `surface_meaning`、`true_meaning`；后者仍属计划时标为 `planned`；
- `related_entities`；
- `due_start`、`due_end`：仅表示提示窗口，不是强制机械回收；
- `source`、`notes`。

废弃伏笔需要说明原因；不要在正文中假装它从未存在。

## 8. 分层摘要

采用固定闭区间：1—10、11—20，再汇总为1—100。每个摘要文件头部记录覆盖范围、来源章节和生成版本。

摘要分为：

- 章节概要：保留具体因果和关键细节；
- 区间摘要：故事线推进、主要转折、人物状态变化、活跃伏笔；
- 高层摘要：卷级目标和长线变化，并保留关键事件ID。

摘要是导航和压缩层，不是独立事实源。下层修订后，标记所有覆盖该章的上层摘要为过期并重建。定期从正文抽样核对摘要，防止误差逐层累积。

## 9. 修订与写回

修订旧章前复制到 `manuscript/revisions/`，记录修订原因和影响范围。修订后：

1. 重新生成该章章节卡；
2. 标记受影响事件和人物历史，区分替代与新增；
3. 把被替代记录改为 `retconned`，不物理删除审计历史；
4. 重建后续状态快照及覆盖该区间的摘要；
5. 检查后续章节是否引用旧事实，列出需要联动修改的位置。

只有定稿内容进入正式账本。草稿中的新人物、新事件和新背景保持 `planned`，直到定稿或作者明确确认为设定。
