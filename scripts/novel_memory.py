#!/usr/bin/env python3
"""Initialize, inspect, validate, promote, audit, and build context for long-form novel memory."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from collections import Counter
from typing import Any, Iterable


DEFAULT_CONFIG = {
    "schema_version": 1,
    "chapter_digits": 6,
    "summary_chunk_size": 10,
    "recent_raw_chapters": 2,
    "max_context_events": 50,
    "max_open_loops": 20,
    "max_source_excerpts": 20,
    "outline_lookahead": 5,
    "max_world_chars_per_file": 15000,
    "recent_card_summaries": 3,
    "term_explanation_max_lag_paragraphs": 10,
    "max_term_candidate_warnings": 20,
    "term_candidates_as_errors": False,
    "term_candidate_stopwords": [],
    "max_context_chars": 25000,
    "recent_tail_chars": 1800,
    "max_context_characters": 6,
    "summary_max_chars": 2000,
    "world_section_budget_chars": 1800,
    "term_candidate_stopwords": [],
    "coined_term_gate": "error",
    "coined_term_extra_suffixes": [],
    "term_discovery_extra_cut_chars": [],
    "term_discovery_ignore": [],
    "term_discovery_extra_generic_stop": [],
}

TERM_MODES = {
    "inline", "same_scene", "contextual",
    "previously_explained", "deferred", "delayed_payoff",
}
TERM_STATUS_VALUES = {"active", "archived"}
TERM_CANDIDATE_STOPWORDS = {
    "正史", "草稿", "作者", "读者", "主角", "本章", "正文", "设定", "章节", "事件",
    "伏笔", "人物", "世界观", "状态", "引文", "账本", "模板", "摘要", "大纲", "细纲",
    "修订", "版本", "回填", "上下文", "校验", "规则补丁", "故事", "剧情", "章节卡",
    "不会", "不能", "不要", "必须", "可以", "只有", "没有", "不是", "就是", "禁止",
    "注意", "核心", "关键", "原则", "例外", "唯一", "前提", "限制", "规则",
}
TERM_EXPLAIN_CUE_RE = re.compile(
    r"(是[一那这]?[种个位只头座本幅块把项门]?|就是|指的?是?|叫[做称]?|所谓|也就是|简单说|说白了|相当于|属于|代价|用来|专门用来|作用是|消耗|能量)"
)

DIRECTORIES = [
    "manuscript/chapters",
    "manuscript/revisions",
    "drafts",
    "context",
    "memory/chapter_cards",
    "memory/summaries",
    "memory/characters",
    "memory/world",
    "memory/state",
    "memory/templates",
]

CANON_STATUSES = {"canon_text", "author_setting", "planned", "inferred", "retconned"}
OUTLINE_STATUSES = {"canon_text", "draft", "planned"}
TRUTH_STATUSES = {"canon_text", "author_setting", "planned"}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def load_config(root: Path) -> dict[str, Any]:
    config_path = root / "memory" / "project.json"
    if not config_path.is_file():
        raise ValueError(f"缺少项目配置：{config_path}；请先运行 init")
    config = DEFAULT_CONFIG | load_json(config_path)
    return config


def chapter_path(root: Path, chapter: int, config: dict[str, Any] | None = None) -> Path:
    digits = int((config or DEFAULT_CONFIG)["chapter_digits"])
    return root / "manuscript" / "chapters" / f"{chapter:0{digits}d}.md"


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", "", value)


def create_if_missing(path: Path, content: str = "") -> bool:
    if path.exists():
        return False
    path.write_text(content, encoding="utf-8")
    return True


def init_project(root: Path) -> list[str]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    messages: list[str] = []
    for relative in DIRECTORIES:
        (root / relative).mkdir(parents=True, exist_ok=True)

    config_path = root / "memory" / "project.json"
    if create_if_missing(config_path, json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2) + "\n"):
        messages.append(f"已创建 {config_path}")

    for name in ("events.jsonl", "foreshadowing.jsonl", "terms.jsonl"):
        path = root / "memory" / name
        if create_if_missing(path):
            messages.append(f"已创建 {path}")

    template_source = Path(__file__).resolve().parents[1] / "assets" / "templates"
    if not template_source.is_dir():
        raise ValueError(f"缺少 Skill 模板目录：{template_source}")
    for source in sorted(template_source.iterdir()):
        if source.is_file():
            target = root / "memory" / "templates" / source.name
            if not target.exists():
                shutil.copyfile(source, target)
                messages.append(f"已复制 {target.name}")

    messages.append("初始化完成；已有文件均未覆盖")
    return messages


def iter_jsonl(path: Path) -> Iterable[tuple[int, Any]]:
    if not path.is_file():
        return
    for line_number, line in enumerate(read_text(path).splitlines(), start=1):
        if line.strip():
            yield line_number, json.loads(line)


def safe_project_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"出处路径超出项目目录：{relative}")
    return path


def quote_in_paragraphs(text: str, paragraphs: Any, quote: str) -> bool | None:
    """Return None when paragraphs shape is absent/unsupported; True/False when checkable.

    Single canonical convention: non-empty lines numbered from 1, including the leading
    '# 第X章' title line when present. Files without headings naturally number body lines 1..N.
    """
    if not isinstance(paragraphs, list) or not paragraphs:
        return None
    if len(paragraphs) == 1 and isinstance(paragraphs[0], int):
        p1 = p2 = paragraphs[0]
    elif len(paragraphs) == 2 and all(isinstance(x, int) for x in paragraphs):
        p1, p2 = paragraphs
    else:
        return None
    if p1 < 1 or p2 < p1:
        return False
    lines = [line for line in text.splitlines() if line.strip()]
    if p1 > len(lines):
        return False
    segment = normalize_space("\n".join(lines[p1 - 1:p2]))
    return normalize_space(quote) in segment


def validate_source(root: Path, source: Any, label: str, config: dict[str, Any], errors: list[str]) -> None:
    if not isinstance(source, dict):
        errors.append(f"{label}：canon_text 事件缺少 source 对象")
        return
    chapter = source.get("chapter")
    quote = source.get("quote")
    if not isinstance(chapter, int) or chapter < 1:
        errors.append(f"{label}：source.chapter 必须是正整数")
        return
    if not isinstance(quote, str) or not quote.strip():
        errors.append(f"{label}：source.quote 不能为空")
        return
    relative = source.get("path") or str(chapter_path(Path(""), chapter, config))
    try:
        path = safe_project_path(root, relative)
    except ValueError as exc:
        errors.append(f"{label}：{exc}")
        return
    if not path.is_file():
        errors.append(f"{label}：出处正文不存在：{relative}")
        return
    text = read_text(path)
    if normalize_space(quote) not in normalize_space(text):
        errors.append(f"{label}：引文未在 {relative} 中找到；不得使用拼接引文")
        return
    in_range = quote_in_paragraphs(text, source.get("paragraphs"), quote)
    if in_range is False:
        errors.append(f"{label}：引文存在，但不在 source.paragraphs 标注的段落 {source.get('paragraphs')} 内：{relative}")


def validate_event(root: Path, event: Any, label: str, config: dict[str, Any], errors: list[str]) -> None:
    if not isinstance(event, dict):
        errors.append(f"{label}：事件必须是JSON对象")
        return
    if not event.get("id"):
        errors.append(f"{label}：缺少事件ID")
    status = event.get("status")
    if status not in CANON_STATUSES:
        errors.append(f"{label}：无效 status：{status}")
    if not isinstance(event.get("fact"), str) or not event.get("fact", "").strip():
        errors.append(f"{label}：fact 不能为空")
    if status == "canon_text":
        validate_source(root, event.get("source"), label, config, errors)


def parse_outline_rows(root: Path) -> list[dict[str, Any]]:
    """Extract per-chapter outline table rows: | N | ... | `status` | (last cell status)."""
    rows: list[dict[str, Any]] = []
    outlines_dir = root / "outlines"
    if not outlines_dir.is_dir():
        return rows
    for path in sorted(outlines_dir.glob("*.md")):
        for line_no, line in enumerate(read_text(path).splitlines(), start=1):
            match = re.match(r"^\|\s*(\d+)\s*\|", line)
            if not match:
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not cells:
                continue
            raw_status = cells[-1].strip("`").strip()
            if raw_status not in OUTLINE_STATUSES:
                continue
            rows.append({
                "chapter": int(match.group(1)),
                "status": raw_status,
                "line": line.strip(),
                "file": path,
                "path": str(path.relative_to(root)),
                "line_no": line_no,
            })
    return rows


def event_resolution_chapter(loop: dict[str, Any], global_events: dict[str, dict[str, Any]]) -> int | None:
    payoff_id = loop.get("payoff_event_id")
    if payoff_id and payoff_id in global_events:
        src = global_events[payoff_id].get("source") or {}
        ch = src.get("chapter")
        if isinstance(ch, int):
            return ch
    return None


def validate_project(root: Path) -> tuple[list[str], list[str]]:
    root = root.resolve()
    errors: list[str] = []
    warnings: list[str] = []
    try:
        config = load_config(root)
    except (ValueError, json.JSONDecodeError) as exc:
        return [str(exc)], warnings

    for relative in DIRECTORIES:
        if not (root / relative).is_dir():
            warnings.append(f"缺少目录：{relative}")

    manuscript_dir = root / "manuscript" / "chapters"
    manuscript_numbers: set[int] = set()
    if manuscript_dir.is_dir():
        for path in manuscript_dir.glob("*.md"):
            if path.stem.isdigit():
                manuscript_numbers.add(int(path.stem))

    cards_by_chapter: dict[int, dict[str, Any]] = {}
    card_ids: set[str] = set()
    card_dir = root / "memory" / "chapter_cards"
    for path in sorted(card_dir.glob("*.json")):
        label = f"chapter_cards/{path.name}"
        try:
            card = load_json(path)
        except json.JSONDecodeError as exc:
            errors.append(f"{label}：JSON错误：{exc}")
            continue
        if not isinstance(card, dict):
            errors.append(f"{label}：章节卡必须是JSON对象")
            continue
        chapter = card.get("chapter")
        if not isinstance(chapter, int) or chapter < 1:
            errors.append(f"{label}：chapter 必须是正整数")
            continue
        if path.stem != f"{chapter:0{int(config['chapter_digits'])}d}":
            errors.append(f"{label}：文件名与 chapter 不一致")
        cards_by_chapter[chapter] = card
        if chapter not in manuscript_numbers:
            errors.append(f"{label}：章节卡对应的正史正文不存在（第{chapter}章）")
        if not isinstance(card.get("summary"), str) or not card.get("summary", "").strip():
            warnings.append(f"{label}：summary 为空")
        events = card.get("events", [])
        if not isinstance(events, list):
            errors.append(f"{label}：events 必须是数组")
            continue
        for index, event in enumerate(events, start=1):
            event_label = f"{label} events[{index}]"
            validate_event(root, event, event_label, config, errors)
            if isinstance(event, dict):
                src = event.get("source")
                if event.get("status") == "canon_text" and isinstance(src, dict) and src.get("chapter") != chapter:
                    errors.append(f"{event_label}：card 章节为 {chapter}，但 source.chapter 为 {src.get('chapter')}")
            if isinstance(event, dict) and event.get("id"):
                event_id = str(event["id"])
                if event_id in card_ids:
                    errors.append(f"{event_label}：事件ID在其他章节卡中重复：{event_id}")
                card_ids.add(event_id)

    for missing_ch in sorted(manuscript_numbers - set(cards_by_chapter)):
        warnings.append(f"正史正文缺少对应章节卡：第{missing_ch}章（若尚在分批补建可暂忽略）")

    global_ids: set[str] = set()
    global_events: dict[str, dict[str, Any]] = {}
    events_path = root / "memory" / "events.jsonl"
    if events_path.is_file():
        try:
            for line_number, event in iter_jsonl(events_path):
                label = f"events.jsonl:{line_number}"
                validate_event(root, event, label, config, errors)
                if isinstance(event, dict) and event.get("id"):
                    event_id = str(event["id"])
                    if event_id in global_ids:
                        errors.append(f"{label}：重复事件ID：{event_id}")
                    global_ids.add(event_id)
                    global_events[event_id] = event
        except json.JSONDecodeError as exc:
            errors.append(f"events.jsonl：JSON错误：{exc}")
    else:
        warnings.append("缺少 events.jsonl")

    # Cross-check card events vs events.jsonl (both must be in sync).
    for ch, card in sorted(cards_by_chapter.items()):
        card_event_ids = {str(e.get("id")) for e in card.get("events", []) if isinstance(e, dict) and e.get("id")}
        card_events_list = card.get("events") if isinstance(card.get("events"), list) else []
        for event in card_events_list:
            if not isinstance(event, dict) or not event.get("id"):
                continue
            eid = str(event["id"])
            if eid not in global_events:
                errors.append(f"章节卡事件未同步写入 events.jsonl：{eid}（第{ch}章）")
            else:
                ge = global_events[eid]
                if ge.get("fact") != event.get("fact") or ge.get("source") != event.get("source") or ge.get("status") != event.get("status"):
                    errors.append(f"事件 {eid} 在章节卡与 events.jsonl 中的 status/fact/source 不一致")
        for geid, gevent in global_events.items():
            src = gevent.get("source") or {}
            if src.get("chapter") == ch and gevent.get("status") == "canon_text" and geid not in card_event_ids:
                errors.append(f"events.jsonl 中属于第{ch}章的事件未写入该章章节卡：{geid}")

    loops_path = root / "memory" / "foreshadowing.jsonl"
    loops: dict[str, dict[str, Any]] = {}
    if loops_path.is_file():
        try:
            for line_number, loop in iter_jsonl(loops_path):
                label = f"foreshadowing.jsonl:{line_number}"
                if not isinstance(loop, dict):
                    errors.append(f"{label}：伏笔必须是JSON对象")
                    continue
                loop_id = loop.get("id")
                if not loop_id:
                    errors.append(f"{label}：缺少伏笔ID")
                    continue
                loop_id = str(loop_id)
                if loop_id in loops:
                    errors.append(f"{label}：重复伏笔ID：{loop_id}")
                    continue
                loops[loop_id] = loop
                if loop.get("status") not in {"open", "advanced", "resolved", "abandoned"}:
                    errors.append(f"{label}：无效伏笔状态：{loop.get('status')}")
                truth_status = loop.get("truth_status")
                if truth_status is not None and truth_status not in TRUTH_STATUSES:
                    errors.append(f"{label}：无效 truth_status：{truth_status}（须为 canon_text/author_setting/planned）")
        except json.JSONDecodeError as exc:
            errors.append(f"foreshadowing.jsonl：JSON错误：{exc}")
    else:
        warnings.append("缺少 foreshadowing.jsonl")

    character_ids: set[str] = set()
    characters: dict[str, dict[str, Any]] = {}
    for path in sorted((root / "memory" / "characters").glob("*.json")):
        try:
            character = load_json(path)
        except json.JSONDecodeError as exc:
            errors.append(f"characters/{path.name}：JSON错误：{exc}")
            continue
        character_id = character.get("id") if isinstance(character, dict) else None
        if not character_id:
            errors.append(f"characters/{path.name}：缺少人物ID")
            continue
        character_id = str(character_id)
        if character_id in character_ids:
            errors.append(f"characters/{path.name}：重复人物ID：{character_id}")
            continue
        character_ids.add(character_id)
        characters[character_id] = character

    # Foreign keys and state consistency checks (second pass once all IDs loaded).
    for eid, event in global_events.items():
        for ref in list(event.get("causes") or []) + list(event.get("consequences") or []):
            if ref not in global_ids:
                errors.append(f"事件 {eid} 引用了不存在的事件ID：{ref}")
        for pid in event.get("participants") or []:
            if isinstance(pid, str) and pid.startswith("CH-") and pid not in character_ids:
                warnings.append(f"事件 {eid} 参与人 {pid} 没有对应人物档案文件")

    for ch, card in sorted(cards_by_chapter.items()):
        for sc in card.get("state_changes") or []:
            if not isinstance(sc, dict):
                continue
            for ref in sc.get("source_event_ids") or []:
                if ref not in global_ids:
                    errors.append(f"第{ch}章 state_changes 引用不存在的事件ID：{ref}")
        for kc in card.get("knowledge_changes") or []:
            if not isinstance(kc, dict):
                continue
            aid = kc.get("about_event_id")
            if aid and isinstance(aid, str) and aid not in global_ids:
                errors.append(f"第{ch}章 knowledge_changes 引用不存在的事件ID：{aid}")
            for ref in kc.get("source_event_ids") or []:
                if ref not in global_ids:
                    errors.append(f"第{ch}章 knowledge_changes source_event_ids 引用不存在的事件ID：{ref}")
        for fc in card.get("foreshadowing_changes") or []:
            if isinstance(fc, dict) and fc.get("id") and str(fc.get("id")) not in loops:
                errors.append(f"第{ch}章 foreshadowing_changes 引用不存在的伏笔ID：{fc.get('id')}")

    for fid, loop in loops.items():
        for eid in list(loop.get("setup_event_ids") or []) + list(loop.get("development_event_ids") or []):
            if eid not in global_ids:
                errors.append(f"伏笔 {fid} 引用了不存在的事件ID：{eid}")
        payoff = loop.get("payoff_event_id")
        if payoff and payoff not in global_ids:
            errors.append(f"伏笔 {fid} 引用了不存在的 payoff_event_id：{payoff}")
        if loop.get("status") == "resolved" and not payoff:
            warnings.append(f"伏笔 {fid} 状态为 resolved 但未填 payoff_event_id")
        if loop.get("status") in {"open", "advanced"} and payoff:
            errors.append(f"伏笔 {fid} 状态为 {loop.get('status')} 却已填写 payoff_event_id（状态冲突）")

    for cid, character in characters.items():
        last_app = character.get("last_appearance")
        if isinstance(last_app, str) and last_app.isdigit():
            last_app = int(last_app)
        hist_chs = [h.get("chapter") for h in (character.get("state_history") or []) if isinstance(h, dict) and isinstance(h.get("chapter"), int)]
        ref_chs = [r.get("chapter") for r in (character.get("source_refs") or []) if isinstance(r, dict) and isinstance(r.get("chapter"), int)]
        max_seen = max(hist_chs + ref_chs, default=0)
        if isinstance(last_app, int) and last_app > 0 and last_app < max_seen:
            errors.append(f"人物 {cid} last_appearance={last_app} 落后于 state_history/source_refs 最大章节 {max_seen}（漏更新出场记录）")
        for h in character.get("state_history") or []:
            if isinstance(h, dict):
                for ref in h.get("source_event_ids") or []:
                    if ref not in global_ids:
                        errors.append(f"人物 {cid} state_history 引用不存在的事件ID：{ref}")
        for k in character.get("knowledge") or []:
            if isinstance(k, dict):
                aid = k.get("about_event_id")
                if isinstance(aid, str) and aid.startswith("EV-") and aid not in global_ids:
                    errors.append(f"人物 {cid} knowledge 引用不存在的事件ID：{aid}")
        for tie in character.get("unresolved_ties") or []:
            if isinstance(tie, str) and not any(w in tie for w in ("闭合", "已结", "已解", "resolved")):
                for m in re.findall(r"FS-\d{4,}", tie):
                    if m in loops and loops[m].get("status") == "resolved":
                        warnings.append(f"人物 {cid} unresolved_ties 仍挂着已闭合伏笔 {m}：{tie[:40]}")

    # State snapshots: pending_loops must reference existing FS; only flag already-resolved at that time.
    snapshots: list[tuple[int, Path, dict[str, Any]]] = []
    state_dir = root / "memory" / "state"
    if state_dir.is_dir():
        for path in sorted(state_dir.glob("*.json")):
            try:
                snap = load_json(path)
            except json.JSONDecodeError as exc:
                errors.append(f"state/{path.name}：JSON错误：{exc}")
                continue
            if not isinstance(snap, dict):
                continue
            snap_ch = snap.get("chapter")
            if isinstance(snap_ch, int):
                snapshots.append((snap_ch, path, snap))
            for lid in snap.get("pending_loops") or []:
                if str(lid) not in loops:
                    errors.append(f"state/{path.name}：pending_loops 引用不存在的伏笔ID：{lid}")
    if snapshots:
        latest_ch = max(s[0] for s in snapshots)
        for snap_ch, path, snap in snapshots:
            if snap_ch != latest_ch:
                continue  # historical snapshots legitimately predate later resolutions
            for lid in snap.get("pending_loops") or []:
                loop = loops.get(str(lid))
                if loop and loop.get("status") in {"resolved", "abandoned"}:
                    res_ch = event_resolution_chapter(loop, global_events)
                    if loop.get("status") == "abandoned" or res_ch is None or res_ch <= snap_ch:
                        errors.append(f"最新状态快照 {path.name} 的 pending_loops 仍挂有截至第{snap_ch}章已闭合/废弃的伏笔 {lid}")

    # Outline status consistency against canon manuscript and chapter cards.
    outline_rows = parse_outline_rows(root)
    for row in outline_rows:
        rch, rst = row["chapter"], row["status"]
        if rst == "canon_text" and rch not in manuscript_numbers:
            errors.append(f"细纲 {row['path']} 将第{rch}章标为 canon_text，但正史正文文件不存在")
        if rch in cards_by_chapter and cards_by_chapter[rch].get("status") == "canon_text" and rst != "canon_text":
            errors.append(f"细纲 {row['path']} 第{rch}章已有 canon_text 正史与章节卡，但细纲状态仍为 {rst}（漏同步）")

    # Term / proper-noun first-appearance reader explanation checks.
    _, term_errors, cand_warnings, _ = inspect_terms(root, config)
    errors.extend(term_errors)
    warnings.extend(cand_warnings)

    coined_gate = str(config.get("coined_term_gate", "error"))
    if coined_gate != "off" and manuscript_numbers:
        # Audit each chapter's first-appearance candidates against PRIOR chapters only (so multi-chapter coinages still get caught).
        hard_all: list[str] = []
        for ch in sorted(manuscript_numbers):
            cp = chapter_path(root, ch, config)
            if not cp.is_file():
                continue
            hard_ch, _ = discover_coined_terms_in_text(
                root, read_text(cp), config, exclude_prior_chapter=ch
            )
            for it in hard_ch:
                ex_line = it["examples"][0][1][:45] if it["examples"] else ""
                hard_all.append(
                    f"疑似私造/未登记新名词「{it['word']}」（首现引入于第{ch}章第{it['first_para']}段，设定文档与先前正史均无记录；例句：{ex_line}…）"
                )
        if hard_all:
            if coined_gate == "error_everywhere":
                errors.extend("【未登记新名词硬校验】" + m for m in hard_all)
            else:
                for m in hard_all:
                    warnings.append(m + "（新章定稿 promote 默认会硬拦截此类词；请补 terms.jsonl 与正文解释、补入设定文档，或经作者确认后加入 project.json term_discovery_ignore）")

    return errors, warnings


DEFAULT_COINED_SUFFIXES = (
    "液", "剂", "丹", "膏", "丸", "粉", "浆", "髓",
    "晶", "胶", "符", "诀", "甲", "铠",
)
_COINED_BOUNDARY_CHARS = set(
    "的了着过你我他她它们这那哪一些几每各半全也都又再还很更不没无未曾已将要能会要去来在是有和跟同与或"
    "把被让叫从向往到给对按依靠凭用拿抓握攥喝吞服吃灌递塞掏摸取买卖换借还分倒装盛推拉拽抬扛背抱"
    "踢打砸撞劈砍刺射扔抛甩飞冲跑跳走奔站坐躺趴蹲跪低仰转回偏侧斜正竖"
    "瓶支管盒包袋箱块枚颗粒滴杯壶桶罐条根张片件套餐双副只头匹尾群批堆叠"
    "上下里外中前后旁边内间处边点一二三四五六七八九十百千万第号炉锅碗瓢盆勺扎捆摞针就出租掷种"
)
_COINED_STRIP_LEFT_CHARS = set("涂蘸抹擦敷")
_COINED_BAD_FIRST_CHARS = set("级性质类型量率度感值态")
_COINED_RIGHT_VERB_CHARS = set(
    "住下起来开入化散完尽掉成了着过中里时后前把被给向到和与或同稳运转发挥爆冲轰击伤杀死灭护防守攻防"
)
_COINED_GENERIC_STOP = {
    "液体", "血液", "汗液", "眼泪", "药水", "溶液", "药剂", "丹药", "弹药", "干粉",
    "晶石", "晶体", "水晶", "味精", "花粉", "面粉", "粉末", "脂粉", "米粉", "奶粉",
    "糖浆", "血浆", "脑浆", "岩髓", "精髓", "骨髓", "符纸", "音符", "口诀", "秘诀",
    "膏药", "药膏", "药丸", "泥丸", "丹田", "膏肓", "脂膏", "民脂", "胶着", "胶泥",
    "胶布", "胶囊",
}
_COINED_NAME_RES = (
    re.compile(r"(?:名叫|叫做|称作|称为|称之为|谓之|俗称|代号是|代号叫|命名为)[“「]?([\u4e00-\u9fff]{2,8})"),
)


def collect_setting_corpus(root: Path) -> str:
    """Text of setting sources where a coined noun already having basis is considered grounded."""
    parts: list[str] = []
    for sub in ("memory/world", "outlines"):
        d = root / sub
        if d.is_dir():
            for p in sorted(d.rglob("*.md")):
                try:
                    parts.append(read_text(p))
                except OSError:
                    continue
    for p in sorted(root.glob("*.md")):
        try:
            parts.append(read_text(p))
        except OSError:
            continue
    return "\n".join(parts)


def extract_coined_candidates(text: str, config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Discover unknown proper-noun candidates from prose without jieba or external models.

    Uses conservative boundary splitting + high-purity coined-noun suffixes + explicit naming clauses.
    Designed for high precision on setting nouns (e.g. 淬体液, 筑基丹, 太虚诀, 聚灵符, 破空梭).
    """
    config = config or {}
    suffix_set = set(DEFAULT_COINED_SUFFIXES)
    for x in config.get("coined_term_suffixes") or []:
        if isinstance(x, str) and len(x) == 1:
            suffix_set.add(x)
    for x in config.get("coined_term_extra_suffixes") or []:
        if isinstance(x, str) and len(x) == 1:
            suffix_set.add(x)
    boundary = set(_COINED_BOUNDARY_CHARS)
    for c in config.get("term_discovery_extra_cut_chars") or []:
        if isinstance(c, str):
            boundary.update(c)
    boundary_re = re.compile("[" + re.escape("".join(sorted(boundary))) + "]")
    seg_re = re.compile(r"[，。！？；：、“”‘’（）《》—…·\s#0-9A-Za-z]+")
    generic_stop = set(_COINED_GENERIC_STOP)
    for g in config.get("term_discovery_extra_generic_stop") or []:
        if isinstance(g, str) and g.strip():
            generic_stop.add(g.strip())

    counts: Counter[str] = Counter()
    examples: dict[str, list[tuple[int, str]]] = {}
    first_para: dict[str, int] = {}

    def add_word(w: str, line_idx: int, line: str) -> None:
        w = w.strip()
        while len(w) > 2 and w[0] in _COINED_STRIP_LEFT_CHARS:
            w = w[1:]
        if len(w) < 2 or w[0] in _COINED_BAD_FIRST_CHARS:
            return
        counts[w] += 1
        examples.setdefault(w, [])
        if len(examples[w]) < 3:
            examples[w].append((line_idx, line))
        first_para.setdefault(w, line_idx)

    lines = [l for l in text.splitlines() if l.strip()]
    for line_idx, line in enumerate(lines, start=1):
        for rx in _COINED_NAME_RES:
            for m in rx.finditer(line):
                raw_w = m.group(1)
                cut_m = re.search(r"[是乃则也]", raw_w)
                if cut_m and cut_m.start() >= 2:
                    raw_w = raw_w[:cut_m.start()]
                add_word(raw_w, line_idx, line)
        for seg in seg_re.split(line):
            if not seg:
                continue
            for piece in boundary_re.split(seg):
                if not piece:
                    continue
                for i, ch_c in enumerate(piece):
                    if ch_c in suffix_set and i >= 1:
                        if i + 1 == len(piece) or piece[i + 1] in _COINED_RIGHT_VERB_CHARS:
                            max_l = min(8, i + 1)
                            chosen = piece[i + 1 - 2:i + 1]
                            for L in range(3, max_l + 1):
                                cand = piece[i + 1 - L:i + 1]
                                if cand[0] in _COINED_STRIP_LEFT_CHARS:
                                    continue
                                chosen = cand
                            add_word(chosen, line_idx, line)

    words = sorted(counts.keys(), key=lambda w: (-len(w), -counts[w], w))
    kept: list[str] = []
    for w in words:
        if w in generic_stop:
            continue
        if any(w != k and w in k and counts[w] <= counts[k] for k in kept):
            continue
        kept.append(w)
    kept.sort(key=lambda w: (first_para.get(w, 999999), w))
    return [
        {
            "word": w,
            "count": counts[w],
            "first_para": first_para.get(w, 1),
            "examples": examples.get(w, []),
        }
        for w in kept
    ]


def find_similar_registered_terms(word: str, registered_needles: list[str]) -> list[str]:
    """Suggest existing similar terms (e.g. 淬体液 vs 淬体境/淬体剂) to catch accidental coinages."""
    out: list[str] = []
    for n in registered_needles:
        if not n or len(n) < 2:
            continue
        common = 0
        for a, b in zip(word, n):
            if a == b:
                common += 1
            else:
                break
        if common >= 2 or (n in word) or (word in n and len(word) >= 2):
            if n not in out:
                out.append(n)
    return out[:5]


def discover_coined_terms_in_text(
    root: Path,
    text: str,
    config: dict[str, Any],
    extra_registered: list[str] | None = None,
    allow_words: list[str] | None = None,
    exclude_prior_chapter: int | None = None,
    strict_all_canon_first: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (hard_unknown_coined, setting_doc_only_candidates).

    A candidate is 'hard_unknown_coined' when it appears in the text, has never appeared in prior canon
    chapters (or any prior chapter when strict_all_canon_first is set for full-manuscript audits), is not
    registered in terms.jsonl (term/aliases, plus extra_registered from card new_terms), is not grounded in
    any setting source file, and is not in the project's ignore/allow lists.
    """
    root = root.resolve()
    suffixes_config = config
    raw_cands = extract_coined_candidates(text, suffixes_config)

    # Registered needles from terms.jsonl
    reg_needles: set[str] = set(extra_registered or [])
    tp = root / "memory" / "terms.jsonl"
    if tp.is_file():
        try:
            for _, obj in iter_jsonl(tp):
                if isinstance(obj, dict):
                    if isinstance(obj.get("term"), str) and obj["term"].strip():
                        reg_needles.add(obj["term"].strip())
                    for a in obj.get("aliases") or []:
                        if isinstance(a, str) and a.strip():
                            reg_needles.add(a.strip())
        except Exception:
            pass

    ignore_set = {w.strip() for w in (config.get("term_discovery_ignore") or []) if isinstance(w, str) and w.strip()}
    ignore_set.update(w.strip() for w in (allow_words or []) if isinstance(w, str) and w.strip())

    # Prior canon corpus (chapters strictly before exclude_prior_chapter when given)
    ms_dir = root / "manuscript" / "chapters"
    canon_files: list[tuple[int, Path]] = []
    if ms_dir.is_dir():
        for p in sorted(ms_dir.glob("*.md")):
            if p.stem.isdigit():
                ch = int(p.stem)
                if exclude_prior_chapter is not None and ch >= exclude_prior_chapter:
                    continue
                canon_files.append((ch, p))
    canon_text_all = "\n".join(read_text(p) for _, p in canon_files)

    setting_corpus = collect_setting_corpus(root)

    sim_pool = sorted(reg_needles | set(extract_world_term_candidates(root, config.get("term_candidate_stopwords") or [])))
    b_re = re.compile("[" + re.escape("".join(sorted(_COINED_BOUNDARY_CHARS))) + "]")

    def similar_for(w: str) -> list[str]:
        pool = list(sim_pool)
        if len(w) >= 2 and setting_corpus:
            for mm in re.finditer(r"(?=(" + re.escape(w[:2]) + r"[\u4e00-\u9fff]{0,4}))", setting_corpus):
                part = b_re.split(mm.group(1))[0]
                if 2 <= len(part) <= 8 and part != w and part not in pool:
                    pool.append(part)
        formal = set(reg_needles) | set(extract_world_term_candidates(root, config.get("term_candidate_stopwords") or []))
        filtered = [p for p in pool if p in formal or (len(p) == len(w) and not any(bad in p for bad in ("最", "很", "恢", "极", "训")))]
        ordered = sorted(filtered, key=lambda p: (0 if p in formal else 1, -(len(w) - len(set(w) ^ set(p)))))
        return find_similar_registered_terms(w, ordered)[:4]

    hard_unknown: list[dict[str, Any]] = []
    setting_only: list[dict[str, Any]] = []
    for item in raw_cands:
        w = item["word"]
        if w in reg_needles:
            continue
        if w in ignore_set:
            continue
        if w in canon_text_all:
            continue
        item2 = dict(item)
        item2["similar_registered"] = similar_for(w)
        if w in setting_corpus:
            setting_only.append(item2)
            continue
        hard_unknown.append(item2)
    return hard_unknown, setting_only


def format_coined_candidates_lines(
    hard_unknown: list[dict[str, Any]],
    setting_only: list[dict[str, Any]],
) -> list[str]:
    lines: list[str] = []
    if hard_unknown:
        lines.append("### 【疑似临场新造名词——设定文档、既有正史与 terms.jsonl 中均无记录】")
        lines.append("")
        lines.append("> 这类词没有设定出处背书，AI 写起来往往觉得很合理（如“淬体液”），读者却没见过解释。必须处理或经作者确认豁免，不得忽略。")
        lines.append("")
        for it in hard_unknown:
            w = it["word"]
            sim = f"｜近似已有术语（确认是否笔误/私造）：{'、'.join(it['similar_registered'])}" if it.get("similar_registered") else ""
            lines.append(f"- **{w}**（本章出现 {it['count']} 次，首见第 {it['first_para']} 非空段{sim}）")
            for p_idx, line_txt in it.get("examples", [])[:2]:
                lines.append(f"  - 例句 [{p_idx}]：{line_txt[:90]}")
        lines.append("")
    if setting_only:
        lines.append("### 设定文档中有依据、但未在正史与 terms.jsonl 登记过的候选词（请确认是否需解释或入账登记）")
        lines.append("")
        for it in setting_only[:10]:
            lines.append(f"- {it['word']}（本章出现 {it['count']} 次，首见第 {it['first_para']} 非空段）")
        lines.append("")
    return lines


def norm_para_range(paragraphs: Any) -> tuple[int, int] | None:
    if isinstance(paragraphs, list):
        if len(paragraphs) == 1 and isinstance(paragraphs[0], int):
            p1 = p2 = paragraphs[0]
        elif len(paragraphs) == 2 and all(isinstance(x, int) for x in paragraphs):
            p1, p2 = paragraphs
        else:
            return None
        if 1 <= p1 <= p2:
            return p1, p2
    return None


def _match_spans_in_line(line: str, needles: list[str], compiled_excludes: list[re.Pattern[str]]) -> list[tuple[int, int, str]]:
    excl_spans = [m.span() for rx in compiled_excludes for m in rx.finditer(line)]
    raw: list[tuple[int, int, str]] = []
    for needle in needles:
        if not needle:
            continue
        start = 0
        while True:
            pos = line.find(needle, start)
            if pos < 0:
                break
            raw.append((pos, pos + len(needle), needle))
            start = pos + 1
    raw.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    kept: list[tuple[int, int, str]] = []
    for s, e, needle in raw:
        if any(s < ke and ks < e for ks, ke in excl_spans):
            continue
        if any(s < ke and ks < e for ks, ke, _ in kept):
            continue
        kept.append((s, e, needle))
    return kept


def find_first_in_lines(
    lines: list[str],
    term: str,
    aliases: list[str] | None = None,
    compiled_excludes: list[re.Pattern[str]] | None = None,
) -> tuple[int, str] | None:
    """Return 1-based non-empty line index (including '#' heading) and matched word, or None."""
    needles = sorted({t for t in [term] + list(aliases or []) if isinstance(t, str) and t}, key=len, reverse=True)
    if not needles:
        return None
    excl = compiled_excludes or []
    for idx, line in enumerate(lines, start=1):
        spans = _match_spans_in_line(line, needles, excl)
        if spans:
            return idx, spans[0][2]
    return None


def read_non_empty_lines(path: Path) -> list[str]:
    return [line for line in read_text(path).splitlines() if line.strip()]


def _compile_excludes(patterns: Any, label: str, errors: list[str]) -> list[re.Pattern[str]]:
    if patterns is None:
        return []
    if not isinstance(patterns, list):
        errors.append(f"{label}：exclude_patterns 必须是字符串正则数组")
        return []
    out: list[re.Pattern[str]] = []
    for pat in patterns:
        if not isinstance(pat, str) or not pat:
            errors.append(f"{label}：exclude_patterns 含非法正则：{pat!r}")
            continue
        try:
            out.append(re.compile(pat))
        except re.error as exc:
            errors.append(f"{label}：exclude_patterns 正则编译失败 {pat!r}：{exc}")
    return out


def extract_world_term_candidates(root: Path, extra_stopwords: list[str] | None = None) -> list[str]:
    """High-signal candidates from world docs: **bold** and `backtick` tokens (2-8 Chinese chars).

    Filters out known character names/aliases, personal titles (X医生/老师/教官/校长/主任), and meta/emphasis stopwords.
    """
    root = root.resolve()
    person_names: set[str] = set()
    char_dir = root / "memory" / "characters"
    if char_dir.is_dir():
        for cf in char_dir.glob("*.json"):
            try:
                obj = load_json(cf)
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(obj, dict):
                nm = obj.get("name")
                if isinstance(nm, str) and nm.strip():
                    person_names.add(nm.strip())
                for al in obj.get("aliases") or []:
                    if isinstance(al, str) and al.strip():
                        person_names.add(al.strip())

    stopwords = set(TERM_CANDIDATE_STOPWORDS) | {s for s in (extra_stopwords or []) if isinstance(s, str)}
    world_dir = root / "memory" / "world"
    found: set[str] = set()
    if not world_dir.is_dir():
        return []
    strip_chars = " \t「」“”‘’\"'《》〈〉：:，,、。．（）()【】[]—-·"
    title_suffixes = ("医生", "老师", "教官", "校长", "主任")
    for wf in sorted(world_dir.glob("*.md")):
        text = read_text(wf)
        tokens = re.findall(r"\*\*([^*\n]{2,16})\*\*", text) + re.findall(r"`([^`\n]{2,20})`", text)
        for tok in tokens:
            clean = tok.strip(strip_chars)
            if not re.fullmatch(r"[\u4e00-\u9fff]{2,8}", clean):
                m = re.match(r"^([\u4e00-\u9fff]{2,8})[（(：:]", tok.strip())
                clean = m.group(1) if m else ""
            if not clean or clean in stopwords or clean in person_names:
                continue
            if len(clean) >= 3 and clean.endswith(title_suffixes):
                continue
            found.add(clean)
    return sorted(found)


def inspect_terms(
    root: Path,
    config: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], list[str], list[str]]:
    """Inspect terms.jsonl against canon manuscript.

    Returns (reports, term_errors, candidate_warnings, unintroduced_world_candidates).
    Paragraph indices everywhere follow non-empty lines including a leading '# 第X章' heading.
    """
    root = root.resolve()
    errors: list[str] = []
    candidate_warnings: list[str] = []
    reports: list[dict[str, Any]] = []

    digits = int(config["chapter_digits"])
    lines_cache: dict[int, list[str] | None] = {}

    def chapter_lines(ch: int) -> list[str] | None:
        if ch not in lines_cache:
            p = chapter_path(root, ch, config)
            lines_cache[ch] = read_non_empty_lines(p) if p.is_file() else None
        return lines_cache[ch]

    ms_dir = root / "manuscript" / "chapters"
    ms_nums = sorted(int(p.stem) for p in ms_dir.glob("*.md") if p.stem.isdigit()) if ms_dir.is_dir() else []
    canon_cache: list[tuple[int, list[str]]] = []
    for n in ms_nums:
        ls = chapter_lines(n)
        if ls is not None:
            canon_cache.append((n, ls))
    latest_canon = ms_nums[-1] if ms_nums else 0
    full_canon_text = "\n".join(l for _, ls in canon_cache for l in ls)
    max_lag = max(0, int(config.get("term_explanation_max_lag_paragraphs", 10)))

    terms_path = root / "memory" / "terms.jsonl"
    entries: list[dict[str, Any]] = []
    if terms_path.is_file():
        try:
            for line_no, obj in iter_jsonl(terms_path):
                if not isinstance(obj, dict):
                    errors.append(f"terms.jsonl:{line_no}：术语条目必须是JSON对象")
                    continue
                entries.append(obj)
        except json.JSONDecodeError as exc:
            errors.append(f"terms.jsonl：JSON错误：{exc}")
    else:
        candidate_warnings.append("缺少 memory/terms.jsonl（术语首现解释账本）；运行 init 可补建空文件")

    seen_ids: set[str] = set()
    seen_terms: dict[str, str] = {}
    all_needles_registered: list[str] = []

    # Pre-pass: collect ids/terms/aliases for uniqueness and candidate-overlap filtering.
    for idx, entry in enumerate(entries, start=1):
        eid = entry.get("id")
        term = entry.get("term")
        label = f"terms.jsonl[{idx}]"
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f"{label}：缺少术语ID（如 TERM-0001）")
            eid = f"_missing_{idx}"
        elif eid in seen_ids:
            errors.append(f"{label}：重复术语ID：{eid}")
        else:
            seen_ids.add(eid)
        if not isinstance(term, str) or not term.strip():
            errors.append(f"{label}：term 必须是非空字符串")
            continue
        term = term.strip()
        if term in seen_terms:
            errors.append(f"{label}：重复术语词条「{term}」（已见于 {seen_terms[term]}）")
        else:
            seen_terms[term] = str(eid)
        aliases = entry.get("aliases") or []
        if isinstance(aliases, list):
            for a in aliases:
                if isinstance(a, str) and a.strip():
                    all_needles_registered.append(a.strip())
        all_needles_registered.append(term)

    for idx, entry in enumerate(entries, start=1):
        eid = entry.get("id") if isinstance(entry.get("id"), str) and entry.get("id") else f"_idx_{idx}"
        raw_term = entry.get("term")
        if not isinstance(raw_term, str) or not raw_term.strip():
            continue  # already reported
        term = raw_term.strip()
        label = f"术语「{term}」({eid})"
        status = entry.get("status", "active")
        if status not in TERM_STATUS_VALUES:
            errors.append(f"{label}：status 须为 active 或 archived")
            status = "active"

        aliases_raw = entry.get("aliases", [])
        if not isinstance(aliases_raw, list) or not all(isinstance(a, str) for a in aliases_raw):
            errors.append(f"{label}：aliases 必须是字符串数组")
            aliases = []
        else:
            aliases = [a.strip() for a in aliases_raw if a.strip()]

        explain_required = entry.get("explain_required", True)
        if not isinstance(explain_required, bool):
            errors.append(f"{label}：explain_required 必须是布尔值（默认 true）")
            explain_required = True

        reader_def = entry.get("reader_definition")
        if status != "archived" and explain_required and (not isinstance(reader_def, str) or not reader_def.strip()):
            errors.append(f"{label}：缺少 reader_definition（写给读者看的一句话通俗定义，不能只靠设定文档或术语本身）")

        excl = _compile_excludes(entry.get("exclude_patterns"), label, errors)

        # Compute true first occurrence in canon manuscript.
        computed_first: dict[str, Any] | None = None
        for ch, ls in canon_cache:
            hit = find_first_in_lines(ls, term, aliases, excl)
            if hit is not None:
                p, matched_word = hit
                computed_first = {
                    "chapter": ch,
                    "para": p,
                    "paragraphs": [p, p],
                    "quote": matched_word,
                    "matched_word": matched_word,
                    "path": str(chapter_path(root, ch, config).relative_to(root)).replace("\\", "/"),
                    "line": ls[p - 1],
                }
                break

        # Verify manually recorded first_appearance (if present) matches truth.
        fa = entry.get("first_appearance")
        if fa is not None:
            if not isinstance(fa, dict):
                errors.append(f"{label}：first_appearance 必须是对象")
            else:
                fa_range = norm_para_range(fa.get("paragraphs"))
                fa_quote = fa.get("quote")
                fa_src = {
                    "chapter": fa.get("chapter"),
                    "path": fa.get("path"),
                    "paragraphs": fa.get("paragraphs"),
                    "quote": fa_quote,
                }
                local_errs: list[str] = []
                if not isinstance(fa.get("chapter"), int) or fa_range is None or not isinstance(fa_quote, str) or not fa_quote.strip():
                    errors.append(f"{label}：first_appearance 需含有效 chapter(int)、paragraphs([p]或[p1,p2])、非空连续 quote")
                else:
                    validate_source(root, fa_src, f"{label} first_appearance", config, local_errs)
                    for le in local_errs:
                        errors.append(le)
                if fa_range is None or not isinstance(fa.get("chapter"), int):
                    pass
                elif computed_first is None:
                    errors.append(f"{label}：标注了 first_appearance，但正史正文未检索到该术语或别名")
                elif (fa.get("chapter"), fa_range[0]) != (computed_first["chapter"], computed_first["para"]):
                    errors.append(
                        f"{label}：first_appearance 与正史真实首现不符（账本写第{fa.get('chapter')}章第{fa_range[0]}段，"
                        f"正文实际首现于第{computed_first['chapter']}章第{computed_first['para']}段；段号按含标题非空行计）"
                    )

        def _check_exp_source(exp: dict[str, Any], min_len: int = 8) -> bool:
            exp_ch = exp.get("chapter")
            exp_quote = exp.get("quote")
            exp_range = norm_para_range(exp.get("paragraphs"))
            ok = True
            if not isinstance(exp_ch, int) or exp_range is None:
                errors.append(f"{label}：explanation 需含有效 chapter(int) 与 paragraphs（[p] 或 [p1,p2]）")
                ok = False
            if not isinstance(exp_quote, str) or len(normalize_space(exp_quote)) < min_len:
                errors.append(f"{label}：explanation.quote 至少 {min_len} 字，须为正文连续原文（不能只写术语本身凑数）")
                ok = False
            if ok:
                src = {
                    "chapter": exp_ch,
                    "path": exp.get("path"),
                    "paragraphs": exp.get("paragraphs"),
                    "quote": exp_quote,
                }
                local_errs = []
                validate_source(root, src, f"{label} explanation", config, local_errs)
                if local_errs:
                    for le in local_errs:
                        errors.append(le)
                    ok = False
            return ok

        rep: dict[str, Any] = {
            "id": eid,
            "term": term,
            "aliases": aliases,
            "explain_required": explain_required,
            "reader_definition": reader_def if isinstance(reader_def, str) else "",
            "intro_plan_chapter": entry.get("intro_plan_chapter"),
            "first": computed_first,
            "entry": entry,
            "term_errors": [],
        }

        if status == "archived":
            rep["status_label"] = "archived"
            reports.append(rep)
            continue

        if computed_first is None:
            rep["status_label"] = "unintroduced" if explain_required else "exempt"
            reports.append(rep)
            continue

        if not explain_required:
            rep["status_label"] = "exempt"
            reports.append(rep)
            continue

        exp = entry.get("explanation")
        errs_before = len(errors)
        if not isinstance(exp, dict):
            errors.append(
                f"{label}：首现于第{computed_first['chapter']}章第{computed_first['para']}段（非空行计，原文："
                f"{computed_first['line'][:40]}…），但未登记 explanation 读者解释出处。作者懂≠读者懂："
                f"请回查首现附近是否确有解释并填连续引文，或补写正文解释，或由作者本人批准 deferred 延后解释。"
            )
            rep["status_label"] = "unexplained"
            rep["term_errors"] = errors[errs_before:]
            reports.append(rep)
            continue

        mode = exp.get("mode")
        if mode not in TERM_MODES:
            errors.append(f"{label}：explanation.mode 无效（须为 {sorted(TERM_MODES)} 之一）")
            rep["status_label"] = "unexplained"
            rep["term_errors"] = errors[errs_before:]
            reports.append(rep)
            continue

        first_ch, first_p = computed_first["chapter"], computed_first["para"]

        if mode in {"inline", "same_scene", "contextual"}:
            exp_ch = exp.get("chapter")
            exp_range = norm_para_range(exp.get("paragraphs"))
            if exp_ch != first_ch:
                errors.append(
                    f"{label}：explanation.chapter={exp_ch} 与首现章第{first_ch}章不一致（{mode} 要求首现当章就近解释；"
                    f"跨章才解释请改用 delayed_payoff 且须 author_approved=true）"
                )
            elif exp_range is None:
                errors.append(f"{label}：explanation.paragraphs 非法（首现第{first_p}段）")
            else:
                p1, p2 = exp_range
                ls = chapter_lines(first_ch) or []
                tml = entry.get("max_lag_paragraphs")
                eff_lag = int(tml) if isinstance(tml, int) and tml >= 0 else max_lag
                if p1 < max(1, first_p - 2) or p2 < first_p or (p2 - first_p) > eff_lag or p2 > len(ls):
                    errors.append(
                        f"{label}：解释窗口 paragraphs={exp.get('paragraphs')} 超出首现就近范围"
                        f"（首现第{first_p}段，允许第{max(1, first_p - 2)}—{min(len(ls), first_p + eff_lag)}段内、且须覆盖/承接首现段）"
                    )
                else:
                    window_text = "\n".join(ls[p1 - 1:p2])
                    if term not in window_text and not any(a in window_text for a in aliases):
                        errors.append(f"{label}：解释窗口第{p1}-{p2}段内未出现「{term}」或其别名，疑似拿无关段落充数")
            if _check_exp_source(exp):
                pass
            rep["status_label"] = "explained" if len(errors) == errs_before else "unexplained"

        elif mode == "previously_explained":
            exp_ch = exp.get("chapter")
            if not isinstance(exp_ch, int) or exp_ch >= first_ch:
                errors.append(f"{label}：previously_explained 要求解释章节早于首现章第{first_ch}章，当前 chapter={exp_ch}")
            _check_exp_source(exp)
            rep["status_label"] = "explained" if len(errors) == errs_before else "unexplained"

        elif mode == "deferred":
            if exp.get("author_approved") is not True:
                errors.append(f"{label}：deferred 延后解释缺少 author_approved: true（只有作者本人能批准读者暂时看不懂，模型不得自行批准）")
            ebc = exp.get("explain_by_chapter")
            if not isinstance(ebc, int) or ebc < first_ch:
                errors.append(f"{label}：deferred 必须给出 explain_by_chapter（整数且不早于首现章第{first_ch}章）")
            elif ebc < latest_canon:
                errors.append(
                    f"{label}：延后解释期限 explain_by_chapter={ebc} 已过（当前正史已到第{latest_canon}章），"
                    f"仍标 deferred 未兑现；请补解释或更新为 delayed_payoff"
                )
            rep["status_label"] = "deferred" if len(errors) == errs_before else "unexplained"

        elif mode == "delayed_payoff":
            if exp.get("author_approved") is not True:
                errors.append(f"{label}：delayed_payoff（延后到后章才解释）需 author_approved: true 确认作者认可该延后策略")
            exp_ch = exp.get("chapter")
            if not isinstance(exp_ch, int) or exp_ch <= first_ch:
                errors.append(f"{label}：delayed_payoff 的 chapter 必须晚于首现章第{first_ch}章（同章解释请用 inline/same_scene/contextual）")
            else:
                exp_range = norm_para_range(exp.get("paragraphs"))
                if exp_range is not None:
                    ls = chapter_lines(exp_ch) or []
                    p1, p2 = exp_range
                    if 1 <= p1 <= p2 <= len(ls):
                        window_text = "\n".join(ls[p1 - 1:p2])
                        if term not in window_text and not any(a in window_text for a in aliases):
                            errors.append(f"{label}：delayed_payoff 解释窗口第{p1}-{p2}段内未出现「{term}」或其别名")
            _check_exp_source(exp)
            rep["status_label"] = "explained" if len(errors) == errs_before else "unexplained"

        rep["term_errors"] = errors[errs_before:]
        reports.append(rep)

    # Unregistered world-doc candidates: only warn about terms NOT covered by registered needles.
    candidates = extract_world_term_candidates(root, config.get("term_candidate_stopwords") or [])
    reg_needles = {n for n in all_needles_registered if len(n) >= 2}
    uncovered_candidates: list[str] = []
    unintroduced_candidates: list[str] = []
    for cand in candidates:
        if any(rn in cand or cand in rn for rn in reg_needles):
            continue
        uncovered_candidates.append(cand)
        if cand in full_canon_text:
            pass
        else:
            unintroduced_candidates.append(cand)

    used_candidates = [c for c in uncovered_candidates if c in full_canon_text]
    cap = max(0, int(config.get("max_term_candidate_warnings", 20)))
    as_errors = bool(config.get("term_candidates_as_errors", False))
    shown = used_candidates if cap == 0 else used_candidates[:cap]
    for c in shown:
        # Find first chapter/para for actionable message
        loc = ""
        for ch, ls in canon_cache:
            for i, l in enumerate(ls, start=1):
                if c in l:
                    loc = f"（首见于第{ch}章第{i}段）"
                    break
            if loc:
                break
        msg = (
            f"设定文档候选词「{c}」{loc}已出现在正史正文，但未登记进 memory/terms.jsonl，请确认是否需向读者解释"
            f"（若普通词可忽略，或加入排除/停用规则；若为设定名词请补 reader_definition 与 explanation）。"
        )
        if as_errors:
            errors.append(msg)
        else:
            candidate_warnings.append(msg)
    if cap > 0 and len(used_candidates) > cap:
        candidate_warnings.append(f"另有 {len(used_candidates) - cap} 个未登记设定候选词未展开（可调大 max_term_candidate_warnings 或用 terms 命令查看）。")

    return reports, errors, candidate_warnings, unintroduced_candidates


def autofill_first_appearance(root: Path) -> tuple[int, list[str]]:
    """Fill ONLY objective first_appearance fields for entries missing them. Never invents explanations."""
    root = root.resolve()
    config = load_config(root)
    terms_path = root / "memory" / "terms.jsonl"
    if not terms_path.is_file():
        raise ValueError("缺少 memory/terms.jsonl")
    entries: list[dict[str, Any]] = []
    for _, obj in iter_jsonl(terms_path):
        if isinstance(obj, dict):
            entries.append(obj)

    lines_cache: dict[int, list[str]] = {}
    ms_dir = root / "manuscript" / "chapters"
    canon: list[tuple[int, list[str]]] = []
    for p in sorted(ms_dir.glob("*.md")) if ms_dir.is_dir() else []:
        if p.stem.isdigit():
            ls = read_non_empty_lines(p)
            lines_cache[int(p.stem)] = ls
            canon.append((int(p.stem), ls))

    changed = 0
    msgs: list[str] = []
    for entry in entries:
        if entry.get("first_appearance"):
            continue
        term = entry.get("term")
        if not isinstance(term, str) or not term.strip():
            continue
        aliases = [a for a in (entry.get("aliases") or []) if isinstance(a, str)]
        excl: list[re.Pattern[str]] = []
        for pat in entry.get("exclude_patterns") or []:
            try:
                excl.append(re.compile(pat))
            except re.error:
                pass
        for ch, ls in canon:
            hit = find_first_in_lines(ls, term.strip(), aliases, excl)
            if hit is not None:
                p, matched_word = hit
                entry["first_appearance"] = {
                    "chapter": ch,
                    "path": str(chapter_path(root, ch, config).relative_to(root)).replace("\\", "/"),
                    "paragraphs": [p, p],
                    "quote": matched_word,
                }
                changed += 1
                msgs.append(f"已回填「{term.strip()}」客观首现：第{ch}章第{p}段（匹配词：{matched_word}）——注意：explanation 仍需人工/模型核实正文后填写。")
                break
    if changed:
        terms_path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")
    else:
        msgs.append("没有需要回填的缺失 first_appearance 项（或账本为空）。")
    return changed, msgs


def format_terms_report(
    reports: list[dict[str, Any]],
    term_errors: list[str],
    candidate_warnings: list[str],
) -> str:
    lines: list[str] = ["# 术语首现与读者解释报告", ""]
    tag_map = {
        "explained": "已核实解释",
        "unexplained": "未通过-缺有效解释",
        "deferred": "延后解释(已批准未到期)",
        "unintroduced": "尚未进入正史",
        "exempt": "标记免解释",
        "archived": "已归档停用",
    }
    for r in reports:
        first = r["first"]
        first_str = f"首现第{first['chapter']}章第{first['para']}段（词形：{first['matched_word']}）" if first else "正史未出现"
        lines.append(f"- [{tag_map.get(r['status_label'], r['status_label'])}] {r['term']}（{r['id']}）｜{first_str}｜读者定义：{r['reader_definition'] or '（空）'}")
        if first and r["status_label"] in {"unexplained", "deferred"}:
            lines.append(f"    首现原文：{first['line'][:100]}")
    lines.append("")
    lines.append(f"术语条目问题数：{len(term_errors)}")
    for e in term_errors:
        lines.append(f"错误：{e}")
    if candidate_warnings:
        lines.append("")
        lines.append("候选词与提示（非阻断，需人工筛选）：")
        for w in candidate_warnings:
            lines.append(f"提示：{w}")
    return "\n".join(lines) + "\n"


def check_draft_terms(
    root: Path,
    draft_path: Path,
    extra_terms: list[str] | None = None,
    chapter_hint: int | None = None,
) -> str:
    """Pre-promotion check for a draft chapter: find first-appearance terms and print local context windows."""
    root = root.resolve()
    config = load_config(root)
    draft_path = draft_path.resolve()
    if not draft_path.is_file():
        raise ValueError(f"草稿文件不存在：{draft_path}")
    draft_lines = read_non_empty_lines(draft_path)
    max_lag = max(0, int(config.get("term_explanation_max_lag_paragraphs", 10)))

    reports, term_errors, _, _ = inspect_terms(root, config)
    entries_by_term: dict[str, dict[str, Any]] = {}
    for r in reports:
        entries_by_term[r["term"]] = r["entry"]
        for a in r["aliases"]:
            entries_by_term.setdefault(a, r["entry"])

    # Also check world candidates that would be newly introduced by this draft.
    world_candidates = extract_world_term_candidates(root, config.get("term_candidate_stopwords") or [])
    all_registered = {n for r in reports for n in [r["term"]] + r["aliases"]}

    lines: list[str] = [
        f"# 草稿首现术语预检：{draft_path.name}" + (f"（拟为第{chapter_hint}章）" if chapter_hint else ""),
        "",
        "> 段号按草稿内‘含标题非空行’计（与正史账本一致，单章正文原样 promote 时段号不变）。",
        "> 启发式解释句式检测只作提示，最终以读者是否读得懂和人工登记的真实 explanation.quote 为准。",
        "",
    ]

    check_list: list[tuple[str, dict[str, Any] | None]] = [(r["term"], r["entry"]) for r in reports]
    known_canon = {r["term"] for r in reports}
    for t in extra_terms or []:
        t_clean = t.strip()
        if not t_clean:
            continue
        owner = entries_by_term.get(t_clean)
        if owner is not None:
            canon_t = owner.get("term", t_clean)
            if canon_t not in [c[0] for c in check_list]:
                check_list.append((canon_t, owner))
        elif t_clean not in [c[0] for c in check_list]:
            check_list.append((t_clean, None))

    for term, entry in check_list:
        aliases = [a for a in ((entry or {}).get("aliases") or []) if isinstance(a, str)]
        excl: list[re.Pattern[str]] = []
        for pat in (entry or {}).get("exclude_patterns") or []:
            try:
                excl.append(re.compile(pat))
            except re.error:
                pass
        d_hit = find_first_in_lines(draft_lines, term, aliases, excl)
        if d_hit is None:
            if entry is None:
                lines.append(f"- [草稿未出现] 指定术语「{term}」在该草稿文件中未找到。")
            continue

        # Prior canon check (excludes current manuscript only; drafts are not in manuscript/chapters).
        c_hit: tuple[int, int, str] | None = None
        ms_dir = root / "manuscript" / "chapters"
        for p in sorted(ms_dir.glob("*.md")) if ms_dir.is_dir() else []:
            if p.stem.isdigit():
                ch = int(p.stem)
                hit = find_first_in_lines(read_non_empty_lines(p), term, aliases, excl)
                if hit is not None:
                    c_hit = (ch, hit[0], hit[1])
                    break

        if c_hit is not None:
            rep_status = next((r["status_label"] for r in reports if r["term"] == term), None)
            note = ""
            if rep_status == "unexplained":
                note = f"【注意：该词在正史第{c_hit[0]}章首现时本身尚无合格解释，请勿沿用未解释状态】"
            elif entry is None:
                note = "【该词正史已出现，但未登记 terms.jsonl；若为设定名词建议补登定义】"
            lines.append(f"- [正史已首现] 「{term}」最早在正史第{c_hit[0]}章第{c_hit[1]}段出现（词形 {c_hit[2]}），本草稿非首次引入。{note}")
            continue

        # True first appearance in this draft relative to existing canon!
        dp, matched_word = d_hit
        window_end = min(len(draft_lines), dp + max_lag)
        win_text = "\n".join(draft_lines[dp - 1:window_end])
        has_cue = bool(TERM_EXPLAIN_CUE_RE.search(win_text))
        lines.append("")
        lines.append(f"## 【本草稿首现于正文】「{term}」" + ("" if entry is not None else "（未登记 terms.jsonl！）"))
        if entry is None:
            lines.append("- 风险：该词不在术语账本中。若为设定性名词，定稿前请加入 terms.jsonl（填 reader_definition 与 explanation）并在章节卡 new_terms 声明。")
        elif not (entry.get("reader_definition") or "").strip():
            lines.append("- 风险：账本缺少 reader_definition（读者一句话定义）。")
        if has_cue:
            lines.append(f"- 启发式提示：首现后 {window_end - dp} 段窗口内检出疑似解释句式（需人工确认读者能懂，再登记 explanation.mode/paragraphs/quote）。")
        else:
            lines.append(f"- 【高风险】首现后 {window_end - dp} 段内未检出明显解释句式，读者很可能看不懂「{term}」！请补写自然解释（是什么/干什么用或代价），或由作者本人批准 deferred。")
        lines.append(f"- 草稿首现位置：第 {dp} 段（词形：{matched_word}）")
        for i in range(dp - 1, window_end):
            mark = "→" if i == dp - 1 else " "
            lines.append(f"  {mark} [{i + 1}] {draft_lines[i]}")

    # Newly introduced world candidates in this draft (not in canon, not registered).
    new_cands: list[str] = []
    ms_text_all = "\n".join(
        p.read_text(encoding="utf-8-sig")
        for p in (sorted((root / "manuscript" / "chapters").glob("*.md")) if (root / "manuscript" / "chapters").is_dir() else [])
        if p.stem.isdigit()
    )
    for cand in world_candidates:
        if any(cand in rn or rn in cand for rn in all_registered):
            continue
        if cand not in ms_text_all and cand in "\n".join(draft_lines):
            new_cands.append(cand)
    if new_cands:
        lines.extend([
            "",
            "## 设定文档中出现、正史尚未用过、本草稿首次用到的候选词（未登记账本）",
            "以下词可能在你草稿里是第一次给读者看，逐个确认是否需要解释并登记进 terms.jsonl：",
        ])
        for c in new_cands:
            dp_hit = next(i for i, l in enumerate(draft_lines, start=1) if c in l)
            lines.append(f"- 「{c}」草稿首见第 {dp_hit} 段：{draft_lines[dp_hit - 1][:90]}")

    # Automatic unknown-coinage discovery (no manual --term needed): catches plausible AI-invented nouns like 淬体液
    coin_hard, coin_set = discover_coined_terms_in_text(root, "\n".join(draft_lines), config)
    coin_lines = format_coined_candidates_lines(coin_hard, coin_set)
    if coin_hard:
        lines.append("## 【自动检出疑似未登记私造新名词（无需 --term 指定）】")
        lines.extend(coin_lines)
        if coin_hard:
            lines.append("【疑似私造新名词未处理】" + "、".join(it["word"] for it in coin_hard))
            lines.append("")
    elif coin_set:
        lines.append("## 设定中有依据但未登记的候选词提示")
        lines.extend(coin_lines)

    return "\n".join(lines) + "\n"


def build_term_context_section(
    reports: list[dict[str, Any]],
    unintroduced_candidates: list[str],
    keywords: list[str],
    chapter: int,
    lookahead: int,
) -> list[str]:
    lines = [
        "## 术语与名词首现解释（防止“作者懂、读者不懂”）",
        "",
        "> 铁律：memory/world 设定文档里的名词你写前就知道，但读者只在正史正文里第一次见。设定性名词（能量/境界/星兽/器物/机构/赛事/历法单位等）首次写进正文时，必须在同段或紧接着的少量段落内用自然叙述、对白或动作展示“它是什么、有什么用/什么代价”。跨章才解释或暂不解释必须有作者本人批准的 explanation（author_approved: true）。",
        "",
    ]
    kws = [k for k in keywords if k]

    def kw_hit(r: dict[str, Any]) -> bool:
        hay = r["term"] + " " + " ".join(r["aliases"]) + " " + r["reader_definition"]
        return any(k in hay for k in kws)

    unintroduced = [r for r in reports if r["status_label"] == "unintroduced"]
    unintroduced.sort(
        key=lambda r: (
            0 if kw_hit(r) else 1,
            0 if isinstance(r["intro_plan_chapter"], int) and chapter - 2 <= r["intro_plan_chapter"] <= chapter + lookahead else 1,
            r["intro_plan_chapter"] if isinstance(r["intro_plan_chapter"], int) else 999999,
            r["term"],
        )
    )
    lines.append("### 尚未在正史向读者介绍过的已登记术语（本章一旦写出即首现，必须配解释）")
    lines.append("")
    if unintroduced:
        for r in unintroduced[:30]:
            alias_s = f"（别名：{'、'.join(r['aliases'])}）" if r["aliases"] else ""
            plan_s = f"，计划首现第{r['intro_plan_chapter']}章" if isinstance(r["intro_plan_chapter"], int) else ""
            lines.append(f"- **{r['term']}**{alias_s}{plan_s}：读者定义参考 = {r['reader_definition'] or '（未填）'}")
    else:
        lines.append("（无）")
    lines.append("")

    cand_sorted = sorted(unintroduced_candidates, key=lambda c: (0 if any(k in c for k in kws) else 1, c))
    lines.append("### 设定文档中出现、但正史正文从未用过的候选名词（未登记术语账本）")
    lines.append("")
    if cand_sorted:
        lines.append("以下词来自 memory/world 加粗/反引号标记，读者尚未在正文见过；本章若第一次写出，请先判断是否为设定名词并准备解释、登记 terms.jsonl：")
        for c in cand_sorted[:30]:
            lines.append(f"- {c}")
    else:
        lines.append("（无）")
    lines.append("")

    known = [r for r in reports if r["status_label"] in {"explained", "deferred", "exempt"} and r["reader_definition"]]
    known.sort(key=lambda r: (0 if kw_hit(r) else 1, -(r["first"]["chapter"] if r["first"] else 0)))
    lines.append("### 已进入正史的术语定义速查（后文用法不得偏离原定义）")
    lines.append("")
    if known:
        for r in known[:20]:
            fch = r["first"]["chapter"] if r["first"] else "?"
            lines.append(f"- **{r['term']}**（首现第{fch}章）：{r['reader_definition']}")
    else:
        lines.append("（暂无已登记条目）")
    lines.append("")
    return lines


def markdown_json(data: Any) -> str:
    return "```json\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n```"


def matching_event(event: dict[str, Any], characters: set[str], keywords: list[str]) -> bool:
    participants = set(event.get("participants") or [])
    if characters and participants.intersection(characters):
        return True
    haystack = json.dumps(event, ensure_ascii=False).casefold()
    return any(keyword.casefold() in haystack for keyword in keywords if keyword)


def resolve_characters(root: Path, requested_characters: list[str], previous_card: dict[str, Any] | None) -> tuple[set[str], list[dict[str, Any]]]:
    ids: set[str] = set()
    for item in requested_characters or []:
        if item:
            ids.add(str(item))
    if previous_card:
        for p in previous_card.get("participants") or []:
            ids.add(str(p))
        pov = previous_card.get("pov")
        if isinstance(pov, str):
            if pov:
                ids.add(pov)  # never iterate a string into single characters
        elif isinstance(pov, list):
            for p in pov:
                if p:
                    ids.add(str(p))
    records: list[dict[str, Any]] = []
    for path in sorted((root / "memory" / "characters").glob("*.json")):
        try:
            record = load_json(path)
        except json.JSONDecodeError:
            continue
        names = {str(record.get("id", "")), str(record.get("name", ""))}
        names.update(str(value) for value in record.get("aliases", []))
        if ids.intersection(names):
            records.append(record)
    resolved = {str(record.get("id")) for record in records if record.get("id")}
    return resolved, records


def source_excerpts(root: Path, chapter: int, keywords: list[str], limit: int, pad: int = 120) -> list[tuple[str, str, str]]:
    excerpts: list[tuple[str, str, str]] = []
    if not keywords or limit <= 0:
        return excerpts
    candidates: list[tuple[int, Path]] = []
    for path in (root / "manuscript" / "chapters").glob("*.md"):
        try:
            number = int(path.stem)
        except ValueError:
            continue
        if number < chapter:
            candidates.append((number, path))
    for number, path in sorted(candidates, key=lambda item: item[0], reverse=True):
        text = read_text(path)
        folded = text.casefold()
        for keyword in keywords:
            if not keyword:
                continue
            position = folded.find(keyword.casefold())
            if position < 0:
                continue
            start = max(0, position - pad)
            end = min(len(text), position + len(keyword) + pad)
            excerpt = text[start:end].strip().replace("\n", " ")
            excerpts.append((str(path.relative_to(root)), keyword, excerpt))
            if len(excerpts) >= limit:
                return excerpts
    return excerpts


def compact_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def estimate_tokens(text: str) -> int:
    cjk = sum(1 for ch in text if ord(ch) > 0x2E80)
    return int(cjk * 1.15 + (len(text) - cjk) * 0.3)


TOP_SECTION_RE = re.compile(
    r"(?m)^## (?:写作约束|世界规则与写作约束|术语与名词首现解释|本章与后续细纲衔接|分层摘要|"
    r"最近定稿正文|最近数章|最近世界状态快照|相关人物|相关事件|活跃伏笔|关键词原文定位|写作前待办)"
)


def _top_level_section_sizes(text: str) -> list[tuple[str, int]]:
    matches = list(TOP_SECTION_RE.finditer(text))
    out: list[tuple[str, int]] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        title = m.group(0).strip()
        out.append((title, end - m.start()))
    return out


def compact_character(record: dict[str, Any], keywords: list[str] | None = None) -> dict[str, Any]:
    """Compact context view: current_state intact, brief recent tails of history/relationships."""
    compact: dict[str, Any] = {}
    for key in ("id", "name", "status", "last_appearance", "current_state"):
        if key in record:
            compact[key] = record[key]
    if isinstance(record.get("speech_style"), str) and record["speech_style"].strip():
        compact["speech_style"] = record["speech_style"][:50]
    rel = record.get("relationships")
    if isinstance(rel, list) and rel:
        kws = [k for k in (keywords or []) if len(k) >= 2]
        if kws:
            rel = sorted(rel, key=lambda x: (0 if any(k in json.dumps(x, ensure_ascii=False) for k in kws) else 1))
        compact["relationships"] = [_short_item(x, 65) for x in rel[:3]]
    ties = record.get("unresolved_ties")
    if isinstance(ties, list) and ties:
        compact["unresolved_ties"] = [_short_item(x, 75) for x in ties[-3:]]
    hist = record.get("state_history") or []
    know = record.get("knowledge") or []
    if isinstance(hist, list) and hist:
        compact["recent_state_history"] = [_short_item(x, 70) for x in hist[-4:]]
    if isinstance(know, list) and know:
        compact["recent_knowledge"] = [_short_item(x, 70) for x in know[-2:]]
    return compact


def _short_item(item: Any, max_str: int = 100) -> Any:
    if isinstance(item, dict):
        out = dict(item)
        for k, v in list(out.items()):
            if isinstance(v, str) and len(v) > max_str and k not in ("id", "status"):
                out[k] = v[:max_str] + "…"
        return out
    if isinstance(item, str) and len(item) > max_str + 20:
        return item[:max_str + 20] + "…"
    return item


def _split_md_sections(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in re.split(r"(?m)(?=^#{1,3}\s)", text):
        part = part.strip()
        if not part:
            continue
        first = part.splitlines()[0].strip()
        heading = first if first.startswith("#") else "（引言/前言）"
        out.append((heading, part))
    return out


def select_world_lines(
    root: Path,
    config: dict[str, Any],
    keywords: list[str],
    outline_target: str,
    extra_terms: list[str],
    full_world: bool = False,
    only_world: list[str] | None = None,
) -> list[str]:
    """Relevance-selected world sections with directory index + exact file pointers (or full text)."""
    world_files = sorted((root / "memory" / "world").glob("*.md")) if (root / "memory" / "world").is_dir() else []
    lines: list[str] = []
    if only_world:
        wanted = {w.strip().removesuffix(".md") for w in only_world if w.strip()}
        world_files = [wf for wf in world_files if wf.stem in wanted or wf.name in only_world]
    if not world_files:
        return ["未匹配 memory/world 设定文件（如指定 --world 请核对文件名）。"]

    terms = {k.strip() for k in keywords if k and len(k.strip()) >= 2}
    terms.update(t for t in extra_terms if t and len(t) >= 2)
    terms.update(re.findall(r"\d{1,2}月\d{1,2}日|D\d+", outline_target))
    term_set = sorted(terms, key=len, reverse=True)

    if full_world:
        cap = int(config.get("max_world_chars_per_file", 15000))
        for wf in world_files:
            content = read_text(wf).strip()
            if cap > 0 and len(content) > cap:
                content = content[:cap] + f"\n\n[超 {cap} 字截断；完整见 {wf.relative_to(root)}]"
            lines.extend([f"### {wf.relative_to(root)}", "", content, ""])
        return lines

    cap_per = max(400, int(config.get("world_section_budget_chars", 1800)))
    total_cap = max(1000, int(config.get("max_world_total_chars", 5200)))

    file_meta: list[tuple[str, str, int, list[tuple[int, int, str, str]]]] = []
    candidates: list[tuple[int, str, int, str, str]] = []
    for wf in world_files:
        rel = str(wf.relative_to(root)).replace("\\", "/")
        content = read_text(wf).strip()
        secs = _split_md_sections(content)
        scored: list[tuple[int, int, str, str]] = []
        for idx, (heading, body) in enumerate(secs):
            score = 0
            for t in term_set:
                cnt = body.count(t)
                if cnt:
                    score += cnt + (6 if t in heading else 0)
            scored.append((score, idx, heading, body))
            if score > 0 and len(content) > 700:
                candidates.append((score, rel, idx, heading, body))
        file_meta.append((rel, content, len(secs), scored))

    # Global relevance competition for world-section budget (small files full; sections ranked across files).
    picked: dict[str, set[int]] = {}
    file_used: dict[str, int] = {}
    used = 0
    for rel, content, _, _ in file_meta:
        if len(content) <= 700 and used + len(content) <= total_cap:
            picked[rel] = {-1}
            file_used[rel] = len(content)
            used += len(content)

    for score, rel, idx, heading, body in sorted(candidates, key=lambda x: (-x[0], x[1], x[2])):
        if rel in picked and -1 in picked[rel]:
            continue
        f_u = file_used.get(rel, 0)
        header_overhead = 50
        if f_u + len(body) + header_overhead > cap_per or used + len(body) + header_overhead > total_cap:
            continue
        picked.setdefault(rel, set()).add(idx)
        file_used[rel] = f_u + len(body) + header_overhead
        used += len(body) + header_overhead

    unpicked: list[str] = []
    for rel, content, n_secs, scored in file_meta:
        sel = picked.get(rel)
        if not sel:
            titles = [h.lstrip("#").strip()[:16] for _, _, h, _ in scored if not h.startswith("（")][:4]
            unpicked.append(f"`{rel}`（{'/'.join(titles)}）")
            continue
        lines.append(f"### {rel}")
        lines.append("")
        if -1 in sel:
            lines.extend([content, ""])
        else:
            chosen = [s for s in scored if s[1] in sel]
            chosen.sort(key=lambda x: x[1])
            for _, _, _, body in chosen:
                lines.extend([body, ""])
    if unpicked:
        lines.append("> 其余世界设定小节未展开（按需定点 Read，勿整篇盲读）：" + "；".join(unpicked[:8]) + "\n")
    return lines


def world_index_only_lines(root: Path) -> list[str]:
    lines = ["## 世界规则与写作约束（索引模式：仅列文件与小节标题，需要哪节按路径定点 Read）", ""]
    world_files = sorted((root / "memory" / "world").glob("*.md")) if (root / "memory" / "world").is_dir() else []
    for wf in world_files:
        rel = str(wf.relative_to(root)).replace("\\", "/")
        secs = _split_md_sections(read_text(wf).strip())
        titles = [h.lstrip("#").strip()[:20] for h, _ in secs if not h.startswith("（")][:8]
        lines.append(f"- `{rel}`：{' / '.join(titles)}")
    lines.append("")
    return lines


def format_event_compact(event: dict[str, Any], char_names: dict[str, str]) -> str:
    src = event.get("source") or {}
    ch = src.get("chapter")
    ps = src.get("paragraphs")
    path = src.get("path") or (f"manuscript/chapters/{ch:06d}.md" if isinstance(ch, int) else "memory/events.jsonl")
    fact = (event.get("fact") or "").replace("\n", " ").strip()
    if len(fact) > 145:
        fact = fact[:145] + "…"
    quote = (src.get("quote") or "").replace("\n", "").strip()
    if len(quote) > 36:
        quote = quote[:36] + "…"
    names = [char_names.get(str(p), str(p)) for p in (event.get("participants") or [])][:4]
    pstr = "、".join(names)
    return f"- {event.get('id')}（{path} 段{ps}）｜{fact}" + (f"｜{pstr}" if pstr else "") + (f"｜原句：“{quote}”" if quote else "")


def compact_loop(loop: dict[str, Any]) -> dict[str, Any]:
    ann = annotate_loop(loop)
    out: dict[str, Any] = {}
    for k in ("id", "status", "surface_meaning", "true_meaning", "_true_meaning_status", "due_start", "due_end", "related_entities"):
        if k in ann and ann[k] is not None:
            v = ann[k]
            if k == "true_meaning" and isinstance(v, str) and len(v) > 160:
                v = v[:160] + "…"
            if k == "related_entities" and isinstance(v, list):
                v = v[:5]
            out[k] = v
    return out


def annotate_loop(loop: dict[str, Any]) -> dict[str, Any]:
    item = dict(loop)
    if item.get("true_meaning"):
        ts = item.get("truth_status")
        if ts in {"canon_text", "author_setting"}:
            item["_true_meaning_status"] = "正文/作者设定已确认（仍需结合对应正文理解）"
        else:
            item["_true_meaning_status"] = "拟定真相/推测（truth_status 未标 canon_text 或 author_setting）：非正文已证事实，角色不得当作已知真相断言或回述"
    return item


def _fit_blocks_to_budget(
    blocks: list[tuple[str, list[str], int, str]],
    budget: int,
    footer_reserve: int = 520,
) -> str:
    """Assemble pre-rendered lossless versions (richest -> leanest) per block under budget.

    Each block tuple is (key, versions, priority, hint). priority 0 blocks are never downgraded.
    Downgrades step from lowest-value (highest priority number) blocks first, one clean level at a time.
    """
    def assemble() -> str:
        return "\n".join(blocks[i][1][choices[i]].strip() for i in range(len(blocks)) if blocks[i][1]) + "\n"

    choices = [0 for _ in blocks]
    text = assemble()
    if budget <= 0:
        return text
    order = sorted(range(len(blocks)), key=lambda i: (-blocks[i][2], i))
    for _ in range(2000):
        if len(text) + footer_reserve <= budget:
            return text
        stepped = False
        for idx in order:
            if blocks[idx][2] == 0:
                continue
            if choices[idx] + 1 < len(blocks[idx][1]):
                choices[idx] += 1
                text = assemble()
                stepped = True
                break
        if not stepped:
            break
    return text


def build_context(
    root: Path,
    chapter: int,
    requested_characters: list[str],
    keywords: list[str],
    outline_lookahead: int | None = None,
    full_character_history: bool = False,
    full: bool = False,
    budget: int | None = None,
    full_world: bool = False,
    full_recent: bool = False,
    full_events: bool = False,
    only_world: list[str] | None = None,
    max_events: int | None = None,
    max_loops: int | None = None,
) -> str:
    root = root.resolve()
    config = load_config(root)
    if chapter < 1:
        raise ValueError("chapter 必须是正整数")
    previous = chapter - 1
    lookahead = int(config.get("outline_lookahead", 5)) if outline_lookahead is None else max(0, int(outline_lookahead))
    digits = int(config["chapter_digits"])
    eff_budget = (0 if full else int(config.get("max_context_chars", 30000))) if budget is None else max(0, int(budget))

    header = "\n".join([
        f"# 第{chapter:0{digits}d}章基础上下文",
        "",
        "> 本包是按预算组装的高信号索引与关键原文，不是事实替代品。事实以正史正文与账本原文为准；未知不得补写为既定事实。",
        "> 省钱用法铁律：读完本包后不要全量 Read memory/world、memory/characters、manuscript 全部文件；只按本包给出的精确路径与段号定点 Read（Read 用 offset/limit），需要全量包时用 `build-context --full`。",
        "",
        "## 写作约束",
        "",
        "- 区分 `canon_text`/`author_setting`（既有事实）与 `planned`/`inferred`（拟写/推测）；旧情节回述须有事件ID或正文出处；伏笔 `true_meaning` 标“拟定真相/推测”时角色不得当事实断言。",
        "- 写前对照‘本章与后续细纲衔接’后续 3—5 章 planned 行核对赛程、名额、伤病恢复、人物位置与知情范围。角色认知不等于客观事实。",
        "- 对照‘术语与名词首现解释’：本章凡首次写给读者看的设定名词必须在首现同段/就近段自然解释；定稿前用 `terms --draft` 预检并在章节卡 `new_terms` 声明。",
        "",
    ])

    t_reports, _, _, t_unintro_cands = inspect_terms(root, config)

    # Outline rows (target row extracted first for world-section relevance scoring).
    outline_rows = parse_outline_rows(root)
    selected_rows = [r for r in outline_rows if (chapter - 1) <= r["chapter"] <= (chapter + lookahead)]
    target_rows = [r for r in selected_rows if r["chapter"] == chapter]
    outline_target_text = "\n".join(r["line"] for r in target_rows)
    outline_lines: list[str] = ["## 本章与后续细纲衔接（本章及后续 planned 行前瞻窗口）", ""]
    if selected_rows:
        by_file: dict[str, list[dict[str, Any]]] = {}
        for r in selected_rows:
            by_file.setdefault(r["path"], []).append(r)
        for rel_path, rlist in by_file.items():
            outline_lines.append(f"### {rel_path}（第 {max(1, chapter - 1)}—{chapter + lookahead} 章行；canon_text 仅索引，draft/planned 为未来计划）")
            outline_lines.append("")
            for r in sorted(rlist, key=lambda x: (x["line_no"], x["chapter"])):
                outline_lines.append(r["line"])
            outline_lines.append("")
    else:
        outline_lines.extend(["未在 outlines/ 找到对应区间的细纲表行（可能细纲格式非表格或尚未建立）。", ""])

    # World rules (lean relevance sections by default; full text with --full / --full-world).
    world_lines = ["## 世界规则与写作约束（按本章相关性展开；完整原文按文件路径定点回查）", ""]
    target_terms = [r["term"] for r in t_reports if r["term"] in outline_target_text]
    target_terms += [a for r in t_reports for a in r["aliases"] if a and a in outline_target_text]
    world_lines.extend(select_world_lines(
        root, config, keywords, outline_target_text,
        extra_terms=target_terms,
        full_world=bool(full or full_world), only_world=only_world,
    ))

    terms_v0 = "\n".join(build_term_context_section(t_reports, t_unintro_cands, keywords, chapter, lookahead))
    # Terms v1: only terms matching keywords/outline target + a brief pointer to full ledger.
    t_kw = set(keywords) | {r["term"] for r in t_reports if r["term"] in outline_target_text}
    t_v1 = [
        terms_v0.splitlines()[0],
        "> 精简模式：仅列与本章直接相关/待首现的术语，完整定义速查见 memory/terms.jsonl 与 terms 命令。",
        "",
    ]
    for r in t_reports:
        if r["term"] in t_kw or (r["status_label"] == "unintroduced" and isinstance(r["intro_plan_chapter"], int) and abs(r["intro_plan_chapter"] - chapter) <= 3):
            t_v1.append(f"- {r['term']}（{r['status_label']}）：{r['reader_definition']}")
    t_v1.append("")
    terms_versions = [terms_v0, "\n".join(t_v1)]

    # Summaries versions (bullet-preserving compression so facts survive budget cuts).
    sum_head = "## 分层摘要"
    sum_v0: list[str] = [sum_head, ""]
    sum_v1: list[str] = [sum_head, "> 精简模式（只留要点，全文按文件路径 Read）：", ""]
    sum_v2: list[str] = [sum_head, ""]

    def compress_summary(text: str, cap: int) -> str:
        raw_lines = [l for l in text.splitlines() if l.strip()]
        dense = [l for l in raw_lines if l.startswith("- ") or l.startswith("# ") or (not l.startswith(">") and len(l) < 80 and not l.startswith("|"))]
        body_src = dense if len("\n".join(dense)) > 300 else raw_lines
        joined = "\n".join(body_src)
        if len(joined) <= cap:
            return joined
        cut = joined.rfind("\n", 0, cap)
        return joined[:cut if cut > 200 else cap].rstrip()

    summaries: list[tuple[int, int, Path]] = []
    for path in (root / "memory" / "summaries").glob("*.md"):
        match = re.fullmatch(r"(\d+)-(\d+)", path.stem)
        if match:
            s_n, e_n = int(match.group(1)), int(match.group(2))
            if s_n <= previous <= e_n:
                summaries.append((s_n, e_n, path))
    summaries.sort(key=lambda x: (x[1] - x[0], -x[1]))
    if summaries:
        sum_budget = 999999 if full else max(900, int(config.get("summary_max_chars", 2000)))
        main_s, _, main_sp = summaries[0]
        sum_v0.extend([f"### {main_sp.name}", "", read_text(main_sp).strip() if full else compress_summary(read_text(main_sp).strip(), sum_budget), ""])
        if not full:
            sum_v0.append(f"> 原文路径：memory/summaries/{main_sp.name}")
        sum_v1.extend([f"### {main_sp.name}", compress_summary(read_text(main_sp).strip(), 1100), f"（全文：memory/summaries/{main_sp.name}）", ""])
        sum_v2.append(f"- 覆盖上一章的区间摘要：`memory/summaries/{main_sp.name}`（本包预算内未展开正文，需要时 Read 该文件）")
    else:
        for arr in (sum_v0, sum_v1, sum_v2):
            arr.append("无覆盖上一章的闭区间摘要（见下方最近章节卡速览）。")
    summary_versions = ["\n".join(sum_v0), "\n".join(sum_v1), "\n".join(sum_v2)]

    # Outline versions (protected priority 1: keep all selected rows in lean; only v0 list).
    outline_versions = ["\n".join(outline_lines)]

    # Recent raw manuscript versions (previous tail 1800 default; full chapters in full mode).
    recent_head = "## 最近定稿正文"
    recent_v0: list[str] = [recent_head, ""]
    recent_v1: list[str] = [recent_head, ""]
    tail_chars = max(200, int(config.get("recent_tail_chars", 1800)))
    prev_path = chapter_path(root, previous, config)
    recent_count = int(config["recent_raw_chapters"])
    recent_start = max(1, chapter - recent_count)
    shown_recent_norm = ""
    if prev_path.is_file():
        ptext = read_text(prev_path).strip()
        shown_recent_norm = normalize_space(ptext[-tail_chars:])
        if full or full_recent:
            recent_full_lines = [recent_head, ""]
            for number in range(recent_start, chapter):
                p = chapter_path(root, number, config)
                if p.is_file():
                    recent_full_lines.extend([f"### {str(p.relative_to(root)).replace(chr(92), '/')}", "", read_text(p).strip(), ""])
            recent_versions = ["\n".join(recent_full_lines)]
        else:
            recent_v0.extend([
                f"### {str(prev_path.relative_to(root)).replace(chr(92), '/')}（上一章结尾 {min(len(ptext), tail_chars)} 字原文）",
                "",
                ptext[-tail_chars:], "",
            ])
            recent_v1.extend([
                f"### {str(prev_path.relative_to(root)).replace(chr(92), '/')}（上一章结尾 1000 字；完整正文 Read 此文件）",
                "",
                ptext[-min(len(ptext), 1000):], "",
            ])
            older = [str(chapter_path(root, n, config).relative_to(root)) for n in range(recent_start, previous) if chapter_path(root, n, config).is_file()]
            if older:
                recent_v0.append(f"> 更早近章全文按需 Read：{'、'.join(older)}\n")
            recent_versions = ["\n".join(recent_v0), "\n".join(recent_v1)]
    else:
        recent_versions = [recent_head + "\n\n未找到上一章正文。"]

    # Cards versions (merged compact JSON lines; v1 drops state/knowledge changes; v2 pointer).
    prev_card_path = root / "memory" / "chapter_cards" / f"{previous:0{digits}d}.json"
    previous_card = load_json(prev_card_path) if prev_card_path.is_file() else None
    card_window = max(1, int(config.get("recent_card_summaries", 3)))
    card_head = "## 最近数章卡片速览" if not full else "## 最近数章章节卡"
    c_v0: list[str] = [card_head, "> 紧凑格式；完整事件与引文见对应卡片文件或下方相关事件区。", ""]
    c_v1: list[str] = [card_head + "（仅概要/未决问题）", ""]
    c_v2: list[str] = [card_head, ""]
    c_paths: list[str] = []
    for number in range(max(1, previous - card_window + 1), previous + 1):
        cp = root / "memory" / "chapter_cards" / f"{number:0{digits}d}.json"
        if cp.is_file():
            try:
                c = load_json(cp)
            except json.JSONDecodeError:
                continue
            c_paths.append(str(cp.relative_to(root)))
            if full:
                c_v0.extend([f"### {cp.name}", markdown_json(c), ""])
            else:
                brief = {
                    "ch": c.get("chapter"), "title": c.get("title"),
                    "summary": str(c.get("summary") or "")[:200],
                    "state_changes": [_short_item(x, 70) for x in (c.get("state_changes") or [])[-3:]],
                    "open_questions": [_short_item(x, 60) for x in (c.get("open_questions") or [])[:3]],
                }
                c_v0.append(f"- {compact_json(brief)}")
                c_v1.append(f"- 第{c.get('chapter')}章《{c.get('title', '')}》：{str(c.get('summary') or '')[:180]}" + (f"｜未决：{'；'.join(str(x)[:40] for x in (c.get('open_questions') or [])[:2])}" if c.get("open_questions") else ""))
    c_v0.append("")
    c_v2.append("- 近章卡片文件：" + "、".join(c_paths) if c_paths else "- 无近章卡片")
    card_versions = ["\n".join(c_v0), "\n".join(c_v1), "\n".join(c_v2)] if not full else ["\n".join(c_v0)]

    # Snapshot versions (priority high-number = downgrade to pointer first).
    snap_versions: list[str] = []
    snapshots: list[tuple[int, Path]] = []
    state_dir = root / "memory" / "state"
    if state_dir.is_dir():
        for sp in state_dir.glob("*.json"):
            m = re.fullmatch(r"(\d+)", sp.stem)
            if m and int(m.group(1)) < chapter:
                snapshots.append((int(m.group(1)), sp))
    if snapshots:
        _, latest_sp = max(snapshots, key=lambda item: item[0])
        sh = "## 最近世界状态快照"
        if full:
            snap_versions = [sh + f"\n\n来源：{latest_sp.relative_to(root)}\n\n" + read_text(latest_sp).strip()]
        else:
            snap = load_json(latest_sp)
            keep = {k: snap[k] for k in ("chapter", "time", "pending_loops") if k in snap}
            if isinstance(snap.get("crisis_facts"), dict):
                keep["crisis_facts"] = {k: _short_item(v, 80) for k, v in list(snap["crisis_facts"].items())[:4]}
            sv0 = sh + f"\n> 来源：{latest_sp.relative_to(root)}（与人物 current_state 重叠部分从略）\n" + compact_json(keep)
            sv1 = sh + f"\n> 本包预算内收起快照正文；完整见 {latest_sp.relative_to(root)}（人物 current_state 与活跃伏笔已覆盖主要状态）。"
            snap_versions = [sv0, sv1]

    # Characters versions (every version preserves current_state visibility of non-expanded characters).
    all_char_objs: list[dict[str, Any]] = []
    for cf in sorted((root / "memory" / "characters").glob("*.json")):
        try:
            obj = load_json(cf)
            if isinstance(obj, dict):
                all_char_objs.append(obj)
        except json.JSONDecodeError:
            pass
    char_names = {str(c.get("id")): str(c.get("name", c.get("id"))) for c in all_char_objs}
    req_tokens = {str(x) for x in requested_characters if x}
    pov_val = previous_card.get("pov") if previous_card else None
    pov_tokens = ({pov_val} if isinstance(pov_val, str) and pov_val else (set(pov_val) if isinstance(pov_val, list) else set()))
    explicit_req_ids: set[str] = set()
    for c in all_char_objs:
        names = {str(c.get("id", "")), str(c.get("name", ""))} | {str(a) for a in (c.get("aliases") or [])}
        if names.intersection(req_tokens | pov_tokens):
            explicit_req_ids.add(str(c.get("id")))

    character_ids, characters = resolve_characters(root, requested_characters, previous_card)

    def char_priority(rec: dict[str, Any]) -> int:
        cid = str(rec.get("id"))
        nm = str(rec.get("name", ""))
        if cid in explicit_req_ids or cid in {str(x) for x in requested_characters}:
            return 0
        if any(k and (k in nm or nm in k) for k in keywords):
            return 1
        return 2

    characters = sorted(characters, key=char_priority)
    cap_chars = len(characters) if (full or full_character_history) else max(int(config.get("max_context_characters", 6)), len(explicit_req_ids))
    cap_chars = max(1, cap_chars)
    p_head = "## 相关人物"
    p_v0: list[str] = [p_head, "> 紧凑视图保留完整 current_state 与近期变化；全档见 memory/characters/<ID>.json。", ""]
    for record in characters[:cap_chars]:
        payload = markdown_json(record) if (full or full_character_history) else compact_json(compact_character(record, keywords))
        p_v0.extend([f"### {record.get('id')} {record.get('name', '')}", payload, ""])
    rest0 = characters[cap_chars:]
    if rest0:
        p_v0.append("> 其余关联角色（仅列名，未展开档案；需要时传 `--character <ID>`）：" + "、".join(f"{r.get('id')} {r.get('name', '')}" for r in rest0) + "\n")

    # v1: explicit_req expanded; others get name + compact current_state one-liner (location/injury never lost).
    p_v1: list[str] = [p_head, "> 预算精简：核心指定角色全状态展开，其余角色仅保留当前状态一行。", ""]
    shown_v1 = 0
    for record in characters:
        cid = str(record.get("id"))
        if cid in explicit_req_ids or shown_v1 < min(4, cap_chars) and full_character_history:
            p_v1.extend([f"### {cid} {record.get('name', '')}", compact_json(compact_character(record, keywords)), ""])
            shown_v1 += 1
        else:
            cs = compact_json(record.get("current_state") or {})
            p_v1.append(f"- {cid} {record.get('name', '')}（未展开关系/历史）：{cs[:180]}{'…' if len(cs) > 180 else ''}")
    p_v1.append("")

    # v2: all known relevant characters as one-line current_state summary + relationships count pointer.
    p_v2: list[str] = [p_head, "> 预算紧凑：仅保留角色当前位置/伤病/持有物状态，完整档案 Read 对应文件。", ""]
    target_pool = characters if characters else all_char_objs[:5]
    for record in target_pool[:12]:
        cs = compact_json(record.get("current_state") or {})
        p_v2.append(f"- `{record.get('id')}` {record.get('name', '')}：{cs[:170]}{'…' if len(cs) > 170 else ''}（档案：memory/characters/{record.get('id')}.json）")
    p_v2.append("")
    if characters:
        people_versions = ["\n".join(p_v0), "\n".join(p_v1), "\n".join(p_v2)]
    else:
        people_versions = [p_head + "\n\n未匹配人物档案；按实际出场人物补充 --character。"]

    # Events versions (compact single-line bullets; different count tiers).
    eff_max_events = (int(config["max_context_events"]) if full else min(25, int(config["max_context_events"]))) if max_events is None else max(1, max_events)
    recent_win = max(2, int(config["recent_raw_chapters"]) + 1)
    scored_events: list[tuple[float, int, str, dict[str, Any]]] = []
    events_path = root / "memory" / "events.jsonl"
    if events_path.is_file():
        for _, event in iter_jsonl(events_path):
            if not isinstance(event, dict) or event.get("status") not in {"canon_text", "author_setting"}:
                continue
            src = event.get("source") or {}
            ev_ch = src.get("chapter") if isinstance(src.get("chapter"), int) else 0
            parts = set(str(p) for p in (event.get("participants") or []))
            part_hits = len(parts.intersection(character_ids))
            req_hits = len(parts.intersection(explicit_req_ids))
            kw = [k for k in keywords if k]
            fact_hay = (str(event.get("fact", "")) + " " + " ".join(str(t) for t in (event.get("tags") or []))).casefold()
            json_hay = json.dumps(event, ensure_ascii=False).casefold()
            kw_fact = sum(1 for k in kw if k.casefold() in fact_hay)
            kw_all = sum(1 for k in kw if k.casefold() in json_hay)
            is_recent = ev_ch >= previous - recent_win + 1

            if full or full_events:
                if not matching_event(event, character_ids, keywords):
                    continue
                score = kw_all * 100.0 + part_hits * 5.0 + max(0, 30 - max(0, previous - ev_ch))
            else:
                eligible = (kw_all > 0) or (is_recent and (part_hits > 0 or not character_ids)) or (not kw and part_hits > 0 and ev_ch >= previous - 8)
                if not eligible:
                    continue
                score = kw_fact * 120.0 + kw_all * 40.0 + req_hits * 25.0 + part_hits * 5.0 + max(0, 24 - max(0, previous - ev_ch))
            scored_events.append((score, ev_ch, str(event.get("id")), event))

    scored_events.sort(key=lambda item: (-item[0], -item[1], item[2]))
    events = [item[3] for item in scored_events]
    e_head = "## 相关事件（关键词+近期因果排序）"
    shown_quotes: list[str] = []
    ev_v0: list[str] = [e_head, "> 单行紧凑；完整字段/引文见 memory/events.jsonl 或加 --full-events。", ""]
    ev_v1: list[str] = [e_head + "（预算精选前 14 条）", ""]
    ev_v2: list[str] = [e_head + "（预算精选前 8 条）", ""]

    if full or full_events:
        ev_full_list: list[str] = [e_head + "（全量 JSON）", ""]
        for event in events[:eff_max_events]:
            ev_full_list.extend([markdown_json(event), ""])
        event_versions = ["\n".join(ev_full_list)]
    else:
        n1, n2 = min(14, eff_max_events), min(8, eff_max_events)
        for idx, event in enumerate(events[:eff_max_events]):
            line = format_event_compact(event, char_names)
            ev_v0.append(line)
            if idx < n1:
                ev_v1.append(line)
            if idx < n2:
                src = event.get("source") or {}
                ev_v2.append(f"- {event.get('id')}（第{src.get('chapter')}章段{src.get('paragraphs')}）：{str(event.get('fact', ''))[:85]}")
            q = src.get("quote") or ""
            if q:
                shown_quotes.append(normalize_space(q[:24]))
        if len(events) > eff_max_events:
            ev_v0.append(f"- （另有 {len(events) - eff_max_events} 条相关事件未展开，可调 `--max-events` 或直接检索 events.jsonl）")
        if len(events) > n1:
            ev_v1.append(f"- （预算外另 {len(events) - n1} 条见 memory/events.jsonl 或 --max-events/--full-events）")
        ev_versions_raw = [ev_v0, ev_v1, ev_v2]
        ev_v2.append(f"> 完整事件检索：memory/events.jsonl（或用 `--max-events` 提高条数）")
        event_versions = ["\n".join(a) + "\n" for a in ev_versions_raw]

    # Loops versions (compact_loop drops notes; v1 short surface lines; v2 id+short title).
    loops: list[tuple[int, int, str, dict[str, Any]]] = []
    loops_path = root / "memory" / "foreshadowing.jsonl"
    if loops_path.is_file():
        for _, loop in iter_jsonl(loops_path):
            if not isinstance(loop, dict) or loop.get("status") not in {"open", "advanced"}:
                continue
            related = set(loop.get("related_entities") or [])
            due_start, due_end = loop.get("due_start"), loop.get("due_end")
            due = (due_start is None or chapter >= due_start) and (due_end is None or chapter <= due_end)
            haystack = json.dumps(loop, ensure_ascii=False).casefold()
            relevant = bool(character_ids.intersection(related)) or any(k.casefold() in haystack for k in keywords if k)
            if due or relevant:
                due_score = 1 if due else 0
                ds = due_start if isinstance(due_start, int) else 999999
                loops.append((due_score, -ds, str(loop.get("id")), loop))
    loops.sort(key=lambda item: (-item[0], item[1], item[2]))
    eff_max_loops = int(config["max_open_loops"]) if full else min(12, int(config["max_open_loops"]))
    if max_loops is not None:
        eff_max_loops = max(1, max_loops)
    l_head = "## 活跃伏笔与未结关系"
    l_note = "> `_true_meaning_status` 标“拟定真相/推测”时真相未在正文证实，角色不得当事实说出。完整见 memory/foreshadowing.jsonl。"
    l_v0 = [l_head, l_note, ""] + ["- " + compact_json(annotate_loop(x[3]) if full else compact_loop(x[3])) for x in loops[:eff_max_loops]] + [""]
    l_v1 = [l_head + "（精简）", l_note, ""] + [
        f"- {x[3].get('id')}（{x[3].get('status')}，窗口{x[3].get('due_start')}-{x[3].get('due_end')}）：{str(x[3].get('surface_meaning') or '')[:90]}"
        for x in loops[:min(8, eff_max_loops)]
    ] + ([f"- （其余 {len(loops) - min(8, eff_max_loops)} 条见 foreshadowing.jsonl）"] if len(loops) > min(8, eff_max_loops) else []) + [""]
    l_v2 = [l_head, ""] + [f"- {x[3].get('id')}：{str(x[3].get('surface_meaning') or '')[:40]}" for x in loops[:6]] + [f"> 全部活跃伏笔 Read memory/foreshadowing.jsonl"] + [""]
    if loops:
        loop_versions = ["\n".join(l_v0), "\n".join(l_v1), "\n".join(l_v2)]
    else:
        loop_versions = [l_head + "\n\n无匹配的活跃伏笔。"]

    # Source excerpts versions (skip duplicates already shown in recent tail or event quotes).
    ex_limit = int(config["max_source_excerpts"]) if full else min(8, int(config["max_source_excerpts"]))
    excerpts = source_excerpts(root, chapter, keywords, ex_limit * 2, pad=(120 if full else 65))
    ex_v0: list[str] = ["## 关键词原文定位（补充上文未重复原句）", ""]
    kept_ex = 0
    for path, keyword, excerpt in excerpts:
        norm_ex = normalize_space(excerpt)
        if any(q and q in norm_ex for q in shown_quotes) or (shown_recent_norm and keyword in shown_recent_norm and norm_ex[:30] in shown_recent_norm):
            continue
        ex_v0.append(f"- `{path}`｜{keyword}：{excerpt}")
        kept_ex += 1
        if kept_ex >= ex_limit:
            break
    if kept_ex == 0:
        ex_v0.append("无新增关键词原文命中。")
    ex_versions = ["\n".join(ex_v0) + "\n", "## 关键词原文定位\n> 相关原句已含于上方事件引文与上一章结尾原文；更多检索请用 Grep 查 manuscript/chapters/。\n"]

    header_s = header
    todo_s = "\n".join([
        "## 写作前待办与回查指引",
        "",
        "- 写简报时对照后续 3—5 章 planned 行排查赛事/名额/伤病/日程跨度；回查计划回述原文；新增过去设定交作者拍板。",
        "- 省 token 回查：只按上方给出的 `路径 + 段号` 定点 Read（Read 传 offset/limit），不要整文件、整目录全量重读；需全量上下文包时重跑 `build-context --full`。",
        "",
    ])

    blocks: list[tuple[str, list[str], int, str]] = [
        ("header", [header_s], 0, "SKILL.md"),
        ("world", ["\n".join(world_lines),
                   "\n".join(["## 世界规则与写作约束（按本章相关性展开；紧凑额度）", ""] + select_world_lines(
                       root, config | {"world_section_budget_chars": 1100, "max_world_total_chars": 2600},
                       keywords, outline_target_text, extra_terms=target_terms, only_world=only_world,
                   )),
                   "\n".join(world_index_only_lines(root))] if not (full or full_world) else ["\n".join(world_lines)],
         4, "memory/world/"),
        ("terms", terms_versions, 5, "memory/terms.jsonl"),
        ("outline", outline_versions, 2, "outlines/"),
        ("summaries", summary_versions, 6, "memory/summaries/"),
        ("recent", recent_versions, 3, "manuscript/chapters/"),
        ("cards", card_versions, 9, "memory/chapter_cards/"),
        ("snapshot", snap_versions, 11, "memory/state/"),
        ("people", people_versions, 7, "memory/characters/"),
        ("events", event_versions, 4, "memory/events.jsonl"),
        ("loops", loop_versions, 5, "memory/foreshadowing.jsonl"),
        ("excerpts", ex_versions, 12, "manuscript/chapters/"),
        ("todo", [todo_s], 0, "SKILL.md"),
    ]

    body = _fit_blocks_to_budget(blocks, eff_budget)
    sec_sizes = [f"{name[3:12]}={size}" for name, size in _top_level_section_sizes(body)]
    budget_str = "不限" if eff_budget <= 0 else f"{eff_budget} 字"
    footer = "\n".join([
        "---",
        f"> 上下文体积：占位字符（正文 {len(body)} 字 + 本统计行），估算约 {estimate_tokens(body) + 150} tokens；预算上限 {budget_str}。",
        "> 板块字符速览：" + "、".join(sec_sizes[:10]),
        "> 降档说明：预算紧张时按“快照/原文定位→卡片细节→摘要细节→伏笔详情→术语/事件条数→世界规则→人物次要字段”顺序自动切到精简档，核心 current_state、上一章结尾、本章及后续细纲、真实引文指针全部保留。",
        "> 全量恢复：加 `--full` 恢复全量模式（默认不限预算），或单独用 `--full-world` / `--full-recent` / `--full-events` / `--budget N`。",
        "",
    ])
    final = body.rstrip() + "\n\n" + footer
    final = final.replace("上下文体积：占位字符", f"上下文体积：{len(final)} 字符")
    return final


def promote_chapter(
    root: Path,
    card_path: Path,
    chapter_file: Path | None = None,
    update_outline: bool = False,
    allow_unupdated_characters: bool = False,
    allow_coined_terms: list[str] | None = None,
) -> list[str]:
    """Atomically write chapter text + chapter card + events.jsonl (+ outline status).

    Rolls back every touched file if character updates are missing or validation fails.
    """
    root = root.resolve()
    config = load_config(root)
    card = load_json(card_path)
    if not isinstance(card, dict) or not isinstance(card.get("chapter"), int) or card["chapter"] < 1:
        raise ValueError("章节卡缺少有效 chapter（正整数）")
    chapter = int(card["chapter"])
    if not isinstance(card.get("summary"), str) or not card["summary"].strip():
        raise ValueError("章节卡 summary 不能为空")
    card_events = card.get("events")
    if not isinstance(card_events, list) or not card_events:
        raise ValueError("章节卡 events 不能为空（promote 需要带 source 与原文引文的事件）")

    full_events: list[dict[str, Any]] = []
    for idx, ce in enumerate(card_events, start=1):
        if not isinstance(ce, dict):
            raise ValueError(f"events[{idx}] 必须是对象")
        src = ce.get("source")
        if not isinstance(src, dict) or src.get("chapter") != chapter:
            raise ValueError(f"事件 {ce.get('id', idx)} 的 source.chapter 必须等于 {chapter}")
        full_ev: dict[str, Any] = {
            "status": "canon_text",
            "time_start": None,
            "time_end": None,
            "location_id": None,
            "participants": ce.get("participants") or card.get("participants") or [],
            "causes": [],
            "consequences": [],
            "tags": [],
        }
        full_ev.update(ce)
        full_events.append(full_ev)

    stored_card = dict(card)
    stored_card["status"] = "canon_text"
    stored_card["events"] = full_events

    target_ms = chapter_path(root, chapter, config)
    if chapter_file is not None:
        text = read_text(chapter_file).strip()
        if not text:
            raise ValueError(f"chapter-file 为空：{chapter_file}")
        heading_count = len(re.findall(r"(?m)^#\s*第[^\n]+", text))
        if heading_count > 1:
            raise ValueError("chapter-file 包含多个章标题；请先拆出单章正文，避免把整批草稿误写进一章")
        new_ms_text = text + "\n"
    else:
        if not target_ms.is_file():
            raise ValueError(f"未提供 --chapter-file，且正史正文不存在：{target_ms}")
        new_ms_text = read_text(target_ms)

    old_events: list[dict[str, Any]] = []
    for _, e in iter_jsonl(root / "memory" / "events.jsonl"):
        if isinstance(e, dict):
            old_events.append(e)
    new_event_ids = {e["id"] for e in full_events if e.get("id")}
    retained = [
        e for e in old_events
        if (e.get("source") or {}).get("chapter") != chapter and str(e.get("id")) not in new_event_ids
    ]
    all_events = retained + full_events

    staged_contents: list[tuple[Path, str]] = [
        (target_ms, new_ms_text),
        (root / "memory" / "chapter_cards" / f"{chapter:0{int(config['chapter_digits'])}d}.json",
         json.dumps(stored_card, ensure_ascii=False, indent=2) + "\n"),
        (root / "memory" / "events.jsonl",
         "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in all_events)),
    ]

    if update_outline:
        outline_files = sorted({r["file"] for r in parse_outline_rows(root)})
        for ofile in outline_files:
            lines = read_text(ofile).splitlines()
            changed = False
            new_lines: list[str] = []
            for line in lines:
                m = re.match(r"^(\|\s*" + str(chapter) + r"\s*\|.*\|)\s*([^|]+?)\s*(\|\s*)$", line)
                if m:
                    status_cell = m.group(2).strip().strip("`")
                    if status_cell in {"draft", "planned"}:
                        new_lines.append(f"{m.group(1)} `canon_text` {m.group(3)}")
                        changed = True
                        continue
                new_lines.append(line)
            if changed:
                staged_contents.append((ofile, "\n".join(new_lines) + "\n"))

    # Stage terms.jsonl updates declared in card["new_terms"] (strings reference existing ledger; dicts upsert).
    new_terms_spec = card.get("new_terms", [])
    if not isinstance(new_terms_spec, list):
        raise ValueError("章节卡 new_terms 必须是数组（元素为术语名字符串，或含 term/reader_definition/explanation 的对象）")
    terms_file = root / "memory" / "terms.jsonl"
    merged_terms: list[dict[str, Any]] = []
    if terms_file.is_file():
        for _, t in iter_jsonl(terms_file):
            if isinstance(t, dict):
                merged_terms.append(t)

    declared_new_names: list[str] = []
    dirty_terms = not terms_file.is_file()
    for item in new_terms_spec:
        if isinstance(item, str):
            name = item.strip()
            if not name:
                raise ValueError("章节卡 new_terms 含空字符串")
            declared_new_names.append(name)
        elif isinstance(item, dict):
            name = item.get("term")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("章节卡 new_terms 对象项必须含非空 term")
            name = name.strip()
            declared_new_names.append(name)
            existing_idx = next((i for i, t in enumerate(merged_terms) if t.get("term") == name), None)
            payload = dict(item)
            payload.pop("term", None)
            if existing_idx is not None:
                base = dict(merged_terms[existing_idx])
                base.update(payload)
                base["term"] = name
                merged_terms[existing_idx] = base
            else:
                used_ids = {t.get("id") for t in merged_terms}
                new_id = payload.get("id")
                if not isinstance(new_id, str) or not new_id or new_id in used_ids:
                    seq = len(merged_terms) + 1
                    while f"TERM-{seq:04d}" in used_ids:
                        seq += 1
                    new_id = f"TERM-{seq:04d}"
                new_entry: dict[str, Any] = {
                    "id": new_id,
                    "term": name,
                    "aliases": [],
                    "status": "active",
                    "explain_required": True,
                    "reader_definition": "",
                    "exclude_patterns": [],
                    "first_appearance": None,
                    "explanation": None,
                    "notes": "",
                }
                new_entry.update(payload)
                new_entry["id"] = new_id
                new_entry["term"] = name
                merged_terms.append(new_entry)
            dirty_terms = True
        else:
            raise ValueError("章节卡 new_terms 元素只能是字符串或对象")

    if dirty_terms:
        staged_contents.append((
            terms_file,
            "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in merged_terms),
        ))

    touched: dict[Path, str | None] = {}
    revision_backup: Path | None = None
    if target_ms.exists() and read_text(target_ms) != new_ms_text:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        revision_backup = root / "manuscript" / "revisions" / f"{chapter:0{int(config['chapter_digits'])}d}_{stamp}.md"
        revision_backup.parent.mkdir(parents=True, exist_ok=True)
        revision_backup.write_text(read_text(target_ms), encoding="utf-8")

    try:
        for path, content in staged_contents:
            if path not in touched:
                touched[path] = read_text(path) if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        stale_chars: list[str] = []
        if not allow_unupdated_characters:
            participant_ids: set[str] = set()
            for p in card.get("participants") or []:
                if isinstance(p, str) and p.startswith("CH-"):
                    participant_ids.add(p)
            for e in full_events:
                for p in e.get("participants") or []:
                    if isinstance(p, str) and p.startswith("CH-"):
                        participant_ids.add(p)
            for cid in sorted(participant_ids):
                cp = root / "memory" / "characters" / f"{cid}.json"
                if not cp.is_file():
                    stale_chars.append(f"{cid}（无人物档案）")
                    continue
                cobj = load_json(cp)
                la = cobj.get("last_appearance")
                if isinstance(la, str) and la.isdigit():
                    la = int(la)
                if not isinstance(la, int) or la < chapter:
                    stale_chars.append(f"{cid}（last_appearance={cobj.get('last_appearance')} < {chapter}）")
        if stale_chars:
            raise ValueError("以下出场角色档案尚未更新到本章末，已回滚本次入账：" + "、".join(stale_chars))

        if declared_new_names:
            staged_terms_now = [t for _, t in iter_jsonl(terms_file) if isinstance(t, dict)]
            unresolved_new: list[str] = []
            for nm in declared_new_names:
                found = any(
                    t.get("term") == nm or nm in [a for a in (t.get("aliases") or []) if isinstance(a, str)]
                    for t in staged_terms_now
                )
                if not found:
                    unresolved_new.append(nm)
            if unresolved_new:
                raise ValueError(
                    "章节卡 new_terms 声明的新术语未在 memory/terms.jsonl 登记，已回滚本次入账："
                    + "、".join(unresolved_new)
                    + "。请在 new_terms 中直接给出含 term/reader_definition/explanation 的对象，或先写入 terms.jsonl。"
                )

        coined_gate = str(config.get("coined_term_gate", "error"))
        allowed_coined_this_time = sorted({w.strip() for w in (allow_coined_terms or []) if isinstance(w, str) and w.strip()})
        if coined_gate in {"error", "error_everywhere"}:
            card_extra_terms: list[str] = []
            for item in new_terms_spec:
                if isinstance(item, str):
                    card_extra_terms.append(item.strip())
                elif isinstance(item, dict) and isinstance(item.get("term"), str):
                    card_extra_terms.append(item["term"].strip())
                    for al in item.get("aliases") or []:
                        if isinstance(al, str):
                            card_extra_terms.append(al.strip())
            hard_coin, _ = discover_coined_terms_in_text(
                root, new_ms_text, load_config(root),
                extra_registered=card_extra_terms,
                allow_words=allowed_coined_this_time,
                exclude_prior_chapter=chapter,
            )
            if hard_coin:
                detail = "、".join(
                    f"「{it['word']}」（首见第{it['first_para']}非空段{('，近似已有：' + '/'.join(it['similar_registered'])) if it.get('similar_registered') else ''}，例句：{(it['examples'][0][1][:40] if it['examples'] else '')}…）"
                    for it in hard_coin
                )
                raise ValueError(
                    "本章检出疑似临场私造/未登记新名词（在设定文档、先前正史与 terms.jsonl 中均无记录），已回滚本次入账："
                    + detail
                    + "。处理方式三选一：①确为设定新名词——补进设定文档/terms.jsonl 并在正文首现处向读者解释（可写进本章卡 new_terms 对象）；"
                    + "②只是普通物品或一次性比喻、非设定专名——经作者确认后加入 project.json 的 term_discovery_ignore（或本次加 --allow-coined-terms 临时放行，严禁模型为绕过校验自行豁免真设定）；"
                    + "③本想用设定已有词（注意上方近似术语提示）——改正文用回设定原词。"
                )

        errors, _ = validate_project(root)
        if errors:
            raise ValueError("入账后 validate 未通过，已回滚。首条错误：" + errors[0] + f"（共{len(errors)}条错误）")
    except Exception:
        for path, original in touched.items():
            if original is None:
                if path.exists():
                    path.unlink()
            else:
                path.write_text(original, encoding="utf-8")
        if revision_backup is not None and revision_backup.exists():
            revision_backup.unlink()
        raise

    _, final_warnings = validate_project(root)
    messages = [
        f"已事务式入账第 {chapter} 章：正文、章节卡、{len(full_events)} 条事件已原子同步。",
        f"validate 通过（0 错误，{len(final_warnings)} 警告）。",
    ]
    if revision_backup is not None:
        messages.append(f"覆盖前旧正文已备份至：{revision_backup.relative_to(root)}")
    if update_outline:
        messages.append("细纲对应行状态已同步为 canon_text（若该章存在细纲表行）。")
    messages.extend([
        "后续必做确认：①更新并写回当前出场人物 current_state / unresolved_ties / 认知（last_appearance 仅为底线检查）；②每满十章闭区间或修订旧章后重建受影响摘要与快照；③清理或重建引用本章的 context/ 旧上下文缓存；④运行 audit 核对伏笔窗口与后续细纲漂移。",
    ])
    if dirty_terms or declared_new_names:
        messages.append(f"术语账本已同步：章节卡声明 new_terms {len(declared_new_names)} 项均已核验解释引文通过。可用 `terms --autofill` 补齐缺失的客观 first_appearance。")
    if allowed_coined_this_time:
        messages.append("本次经 --allow-coined-terms 显式豁免入账的候选词（仅限本次，未长期豁免）：" + "、".join(allowed_coined_this_time) + "——请确认它们不是漏登记的真设定名词。")
    _, _, _, unintro_cands = inspect_terms(root, load_config(root))
    new_ch_cands = [c for c in unintro_cands if c in new_ms_text]
    if new_ch_cands:
        messages.append("提醒：本章出现以下设定文档候选词但尚未登记进 terms.jsonl，请确认首现解释是否到位：" + "、".join(new_ch_cands[:20]))
    return messages


def audit_project(root: Path) -> tuple[list[str], list[str], list[str]]:
    """Structural validation plus non-blocking planning/cache advisories."""
    root = root.resolve()
    errors, warnings = validate_project(root)
    advisories: list[str] = []
    try:
        load_config(root)
    except (ValueError, json.JSONDecodeError):
        return errors, warnings, ["项目未初始化，跳过规划审校。"]

    cards: dict[int, dict[str, Any]] = {}
    for p in sorted((root / "memory" / "chapter_cards").glob("*.json")):
        try:
            c = load_json(p)
            if isinstance(c.get("chapter"), int):
                cards[c["chapter"]] = c
        except json.JSONDecodeError:
            continue
    ms_nums = sorted(int(p.stem) for p in (root / "manuscript" / "chapters").glob("*.md") if p.stem.isdigit())
    canon_chs = sorted([n for n in ms_nums if cards.get(n, {}).get("status") == "canon_text"] or ms_nums)
    latest_canon = canon_chs[-1] if canon_chs else 0

    loops: list[dict[str, Any]] = []
    for _, loop in iter_jsonl(root / "memory" / "foreshadowing.jsonl"):
        if isinstance(loop, dict):
            loops.append(loop)

    overdue = [
        l for l in loops
        if l.get("status") in {"open", "advanced"}
        and isinstance(l.get("due_end"), int)
        and l["due_end"] < latest_canon
    ]
    for l in overdue:
        advisories.append(
            f"伏笔 {l.get('id')} 提示窗口（due_end={l.get('due_end')}）已过当前正史第{latest_canon}章但仍为 {l.get('status')}："
            f"窗口非强制回收，请人工确认是延期（改 due_end 并写理由）还是已暗线推进。"
        )

    upcoming = [
        l for l in loops
        if l.get("status") in {"open", "advanced"}
        and isinstance(l.get("due_start"), int)
        and latest_canon < l["due_start"] <= latest_canon + 5
    ]
    if upcoming:
        lines_u = ", ".join(f"{l.get('id')}(due {l.get('due_start')}-{l.get('due_end')})" for l in upcoming)
        advisories.append(f"未来5章内进入提示窗口的伏笔：{lines_u}（写简报时核对是否安排承接）")

    ctx_dir = root / "context"
    if ctx_dir.is_dir():
        for cp in sorted(ctx_dir.glob("*.md")):
            m = re.search(r"第\s*(\d+)\s*章_基础上下文", cp.name)
            if m and int(m.group(1)) <= latest_canon:
                advisories.append(f"context/{cp.name} 是为已定稿第{int(m.group(1))}章生成的旧写作上下文缓存，含当时未定稿状态，建议删除以免误检索。")

    planned_rows = [r for r in parse_outline_rows(root) if r["chapter"] > latest_canon][:10]
    if planned_rows:
        advisories.append("后续细纲状态速览（逐行确认与最新正史无赛程/名额/伤病/认知冲突）：")
        for r in planned_rows:
            cells = [c.strip() for c in r["line"].strip("|").split("|")]
            title = cells[1] if len(cells) > 1 else ""
            advisories.append(f"后续细纲行核对：第{r['chapter']}章《{title}》 [{r['status']}]")

    # Term introduction planning advisories.
    try:
        t_reports, _, _, t_unintro_cands = inspect_terms(root, load_config(root))
        upcoming_terms = [
            r["term"] for r in t_reports
            if r["status_label"] == "unintroduced"
            and isinstance(r["intro_plan_chapter"], int)
            and r["intro_plan_chapter"] <= latest_canon + 5
        ]
        if upcoming_terms:
            advisories.append("近5章计划首次引入但尚未进入正史的术语（写简报时准备自然解释，首现不可默认读者已懂）：" + "、".join(upcoming_terms))
        if t_unintro_cands:
            advisories.append(f"设定文档中尚未在正史正文出现过的未登记候选名词共 {len(t_unintro_cands)} 个（如 {'、'.join(t_unintro_cands[:8])} 等）；本章若首次使用须准备读者解释。")
    except (ValueError, json.JSONDecodeError):
        pass

    return errors, warnings, advisories


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="初始化目录和模板，不覆盖已有文件")
    init_parser.add_argument("root", type=Path)

    validate_parser = subparsers.add_parser("validate", help="校验JSON结构、双写一致性、外键、引文段落、状态与细纲同步")
    validate_parser.add_argument("root", type=Path)

    promote_parser = subparsers.add_parser("promote", help="事务式把定稿章写入正史、章节卡和事件账（漏更新角色或校验失败自动回滚）")
    promote_parser.add_argument("root", type=Path)
    promote_parser.add_argument("--card", type=Path, required=True, help="已填写完整的事件与引文的章节卡 JSON 路径")
    promote_parser.add_argument("--chapter-file", type=Path, help="单章定稿正文 Markdown 文件；省略则使用已存在的正史正文")
    promote_parser.add_argument("--update-outline", action="store_true", help="同时将 outlines/ 中该章 draft/planned 状态改为 canon_text")
    promote_parser.add_argument("--allow-unupdated-characters", action="store_true", help="跳过出场角色 last_appearance 必须更新到本章的检查（仅限纯路人章）")
    promote_parser.add_argument("--allow-coined-terms", action="append", default=[], help="本次入账临时豁免的疑似新造词（可重复传；须作者知情同意，仅本次有效，真设定仍须补 terms.jsonl 与解释）")

    audit_parser = subparsers.add_parser("audit", help="运行 validate 并输出伏笔窗口、旧缓存与后续细纲衔接审校提醒")
    audit_parser.add_argument("root", type=Path)

    context_parser = subparsers.add_parser("build-context", help="按章节、人物和关键词组装基础上下文（含世界规则与后续细纲前瞻）")
    context_parser.add_argument("root", type=Path)
    context_parser.add_argument("--chapter", type=int, required=True)
    context_parser.add_argument("--character", action="append", default=[])
    context_parser.add_argument("--keyword", action="append", default=[])
    context_parser.add_argument("--outline-lookahead", type=int, help="向后收录多少章细纲行（默认取 project.json outline_lookahead=5）")
    context_parser.add_argument("--full-character-history", action="store_true", help="输出人物完整 JSON 历史（默认只输出当前状态+最近几条）")
    context_parser.add_argument("--output", type=Path)
    context_parser.add_argument("--force", action="store_true", help="允许覆盖已生成的上下文文件")
    context_parser.add_argument("--budget", type=int, help="本包字符预算硬上限（默认取 project.json max_context_chars=30000；传 0 表示不限预算）")
    context_parser.add_argument("--full", action="store_true", help="恢复全量模式：整篇世界规则+最近正文全文+完整卡片/事件/快照 JSON，且默认不设预算上限（除非另传 --budget）")
    context_parser.add_argument("--full-world", action="store_true", help="世界规则整篇全量加载（其余板块仍走紧凑与预算）")
    context_parser.add_argument("--full-recent", action="store_true", help="最近 recent_raw_chapters 章正文全量加载（其余板块仍走紧凑）")
    context_parser.add_argument("--full-events", action="store_true", help="相关事件输出完整 JSON（其余板块仍走紧凑）")
    context_parser.add_argument("--world", action="append", default=[], help="只纳入指定世界设定文件（文件名或不含.md的文件名，可重复传）")
    context_parser.add_argument("--max-events", type=int, help="覆盖相关事件收录条数上限")
    context_parser.add_argument("--max-loops", type=int, help="覆盖活跃伏笔收录条数上限")
    context_parser.add_argument("--stats", action="store_true", help="打印上下文体积、估算 token 与各板块字符数")

    terms_parser = subparsers.add_parser("terms", help="术语首现与读者解释账本检查、草稿首现预检与客观首现回填")
    terms_parser.add_argument("root", type=Path)
    terms_parser.add_argument("--draft", type=Path, help="检查草稿文件中的首现新词并打印首现段及后续窗口原文")
    terms_parser.add_argument("--chapter", type=int, help="配合 --draft 指定草稿拟对应的章节号（仅作报告标注）")
    terms_parser.add_argument("--term", action="append", default=[], help="额外检查的术语（可重复传）；不加 --draft 时查它在正史真实首现，加 --draft 时强制纳入首现预检")
    terms_parser.add_argument("--autofill", action="store_true", help="仅为账本中缺失 first_appearance 的条目回填客观首现（绝不自动填写或编造 explanation）")
    terms_parser.add_argument("--strict-draft", action="store_true", help="配合 --draft：草稿含未登记首现词、无解释信号高风险词或自动检出的疑似私造新名词时返回退出码 1")
    terms_parser.add_argument("--json", action="store_true", help="以 JSON 输出术语账本检查结果")

    args = parser.parse_args()
    try:
        if args.command == "init":
            for message in init_project(args.root):
                print(message)
            return 0
        if args.command == "validate":
            errors, warnings = validate_project(args.root)
            for warning in warnings:
                print(f"警告：{warning}")
            for error in errors:
                print(f"错误：{error}")
            if errors:
                print(f"校验失败：{len(errors)} 个错误，{len(warnings)} 个警告")
                return 1
            print(f"校验通过：0 个错误，{len(warnings)} 个警告")
            return 0
        if args.command == "promote":
            card_p = args.card if args.card.is_absolute() else (args.root.resolve() / args.card)
            chap_p = None
            if args.chapter_file is not None:
                chap_p = args.chapter_file if args.chapter_file.is_absolute() else (args.root.resolve() / args.chapter_file)
            for message in promote_chapter(args.root, card_p, chap_p, args.update_outline, args.allow_unupdated_characters, allow_coined_terms=args.allow_coined_terms):
                print(message)
            return 0
        if args.command == "audit":
            errors, warnings, advisories = audit_project(args.root)
            for warning in warnings:
                print(f"警告：{warning}")
            for error in errors:
                print(f"错误：{error}")
            if advisories:
                print("审校与衔接提醒：")
                for item in advisories:
                    print(f"  · {item}")
            if errors:
                print(f"审校未通过：{len(errors)} 个错误，{len(warnings)} 个警告")
                return 1
            print(f"基础校验通过：0 个错误，{len(warnings)} 个警告；另有 {len(advisories)} 条审校提示供核对")
            return 0
        if args.command == "build-context":
            content = build_context(
                args.root, args.chapter, args.character, args.keyword,
                outline_lookahead=args.outline_lookahead,
                full_character_history=args.full_character_history,
                full=args.full,
                budget=args.budget,
                full_world=args.full_world,
                full_recent=args.full_recent,
                full_events=args.full_events,
                only_world=args.world,
                max_events=args.max_events,
                max_loops=args.max_loops,
            )
            if args.output:
                output = args.output
                if not output.is_absolute():
                    output = args.root.resolve() / output
                if output.exists() and not args.force:
                    raise ValueError(f"输出已存在：{output}；如需覆盖请使用 --force")
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成：{output}（{len(content)} 字符，估算约 {estimate_tokens(content)} tokens）")
            else:
                print(content)
            if args.stats:
                for title, size in _top_level_section_sizes(content):
                    print(f"  {size:>6} 字符 | {title}")
            return 0
        if args.command == "terms":
            root = args.root.resolve()
            config = load_config(root)
            if args.autofill:
                _, msgs = autofill_first_appearance(root)
                for m in msgs:
                    print(m)
            if args.draft is not None:
                draft_p = args.draft if args.draft.is_absolute() else (root / args.draft)
                report = check_draft_terms(root, draft_p, args.term, args.chapter)
                print(report)
                if args.strict_draft and ("【高风险】" in report or "（未登记 terms.jsonl！）" in report or "【疑似私造新名词未处理】" in report):
                    return 1
                return 0
            reports, term_errors, cand_warnings, _ = inspect_terms(root, config)
            for t in args.term:
                clean = t.strip()
                if not clean or any(r["term"] == clean or clean in r["aliases"] for r in reports):
                    continue
                # Ad-hoc canon lookup for an unregistered term.
                first_hit = None
                ms_dir = root / "manuscript" / "chapters"
                for p in sorted(ms_dir.glob("*.md")) if ms_dir.is_dir() else []:
                    if p.stem.isdigit():
                        hit = find_first_in_lines(read_non_empty_lines(p), clean, [], [])
                        if hit is not None:
                            first_hit = (int(p.stem), hit[0], read_non_empty_lines(p)[hit[0] - 1])
                            break
                if first_hit:
                    print(f"[临时查询-未登记账本] 「{clean}」正史首现于第{first_hit[0]}章第{first_hit[1]}段：{first_hit[2][:90]}")
                else:
                    print(f"[临时查询-未登记账本] 「{clean}」在正史正文中尚未出现。")
            if args.json:
                compact = [{k: v for k, v in r.items() if k != "entry"} for r in reports]
                print(json.dumps({"terms": compact, "errors": term_errors, "candidate_warnings": cand_warnings}, ensure_ascii=False, indent=2))
            else:
                print(format_terms_report(reports, term_errors, cand_warnings))
            return 1 if term_errors else 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
