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

    return errors, warnings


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


def source_excerpts(root: Path, chapter: int, keywords: list[str], limit: int) -> list[tuple[str, str, str]]:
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
    # Most recent chapters first so limit never starves current arc of old keyword hits.
    for number, path in sorted(candidates, key=lambda item: item[0], reverse=True):
        text = read_text(path)
        folded = text.casefold()
        for keyword in keywords:
            if not keyword:
                continue
            position = folded.find(keyword.casefold())
            if position < 0:
                continue
            start = max(0, position - 120)
            end = min(len(text), position + len(keyword) + 120)
            excerpt = text[start:end].strip()
            excerpts.append((str(path.relative_to(root)), keyword, excerpt))
            if len(excerpts) >= limit:
                return excerpts
    return excerpts


def compact_character(record: dict[str, Any]) -> dict[str, Any]:
    """Context-facing compact view: current state first, only recent history tail."""
    compact: dict[str, Any] = {}
    for key in (
        "id", "name", "aliases", "status", "profile", "appearance", "speech_style", "speech_example",
        "first_appearance", "last_appearance", "current_state", "relationships", "unresolved_ties",
    ):
        if key in record:
            compact[key] = record[key]
    hist = record.get("state_history") or []
    know = record.get("knowledge") or []
    if isinstance(hist, list) and hist:
        compact["recent_state_history"] = hist[-4:]
    if isinstance(know, list) and know:
        compact["recent_knowledge"] = know[-4:]
    return compact


def annotate_loop(loop: dict[str, Any]) -> dict[str, Any]:
    item = dict(loop)
    if item.get("true_meaning"):
        ts = item.get("truth_status")
        if ts in {"canon_text", "author_setting"}:
            item["_true_meaning_status"] = "正文/作者设定已确认（仍需结合对应正文理解）"
        else:
            item["_true_meaning_status"] = "拟定真相/推测（truth_status 未标 canon_text 或 author_setting）：非正文已证事实，角色不得当作已知真相断言或回述"
    return item


def build_context(
    root: Path,
    chapter: int,
    requested_characters: list[str],
    keywords: list[str],
    outline_lookahead: int | None = None,
    full_character_history: bool = False,
) -> str:
    root = root.resolve()
    config = load_config(root)
    if chapter < 1:
        raise ValueError("chapter 必须是正整数")
    previous = chapter - 1
    lookahead = int(config.get("outline_lookahead", 5)) if outline_lookahead is None else max(0, int(outline_lookahead))

    lines = [
        f"# 第{chapter:0{int(config['chapter_digits'])}d}章基础上下文",
        "",
        "> 本文件是检索起点，不是事实替代品。关键事实须回查正文；未知不得补写为既定事实。",
        "> 特别注意：正史新增细节若与下方‘本章与后续细纲衔接’中的 planned 行冲突，必须先改细纲或报作者决定，不得带病往下写。",
        "",
        "## 写作约束",
        "",
        "- 分开处理既有事实（canon_text/author_setting）与本章拟新增内容（planned/inferred）。",
        "- 旧情节回述必须能定位到事件ID或正文/设定出处；伏笔的 true_meaning 未标 canon_text/author_setting 时只是拟定解释，不能当事实。",
        "- 写本章前必须对照下方‘本章与后续细纲衔接’检查后续 3—5 章 planned 行（赛事赛程、名额、伤病恢复、人物位置与知情范围）是否与本章拟写内容冲突。",
        "- 角色认知不等于客观事实。",
        "",
    ]

    lines.extend(["## 世界规则与写作约束（memory/world 自动加载）", ""])
    world_files = sorted((root / "memory" / "world").glob("*.md")) if (root / "memory" / "world").is_dir() else []
    if world_files:
        cap = int(config.get("max_world_chars_per_file", 15000))
        for wf in world_files:
            content = read_text(wf).strip()
            if cap > 0 and len(content) > cap:
                content = content[:cap] + f"\n\n[文件超 {cap} 字符已截断；完整设定请直接读取 {wf.relative_to(root)}]"
            lines.extend([f"### {wf.relative_to(root)}", "", content, ""])
    else:
        lines.extend(["无 memory/world 设定文件。", ""])

    t_reports, _, _, t_unintro_cands = inspect_terms(root, config)
    lines.extend(build_term_context_section(t_reports, t_unintro_cands, keywords, chapter, lookahead))

    lines.extend(["## 本章与后续细纲衔接（本章及后续 planned 行前瞻窗口）", ""])
    outline_rows = parse_outline_rows(root)
    selected_rows = [r for r in outline_rows if (chapter - 1) <= r["chapter"] <= (chapter + lookahead)]
    if selected_rows:
        by_file: dict[str, list[dict[str, Any]]] = {}
        for r in selected_rows:
            by_file.setdefault(r["path"], []).append(r)
        for rel_path, rlist in by_file.items():
            lines.append(f"### {rel_path}（收录第 {max(1, chapter - 1)}—{chapter + lookahead} 章行；canon_text 行仅为索引，draft/planned 为未来计划）")
            lines.append("")
            for r in sorted(rlist, key=lambda x: (x["line_no"], x["chapter"])):
                lines.append(r["line"])
            lines.append("")
    else:
        lines.extend(["未在 outlines/ 找到对应区间的细纲表行（可能细纲格式非表格或尚未建立）。", ""])

    lines.extend(["## 分层摘要", ""])
    summaries: list[tuple[int, Path]] = []
    for path in (root / "memory" / "summaries").glob("*.md"):
        match = re.fullmatch(r"(\d+)-(\d+)", path.stem)
        if not match:
            continue
        start, end = int(match.group(1)), int(match.group(2))
        if start <= previous <= end:
            summaries.append((end - start, path))
    if summaries:
        for _, path in sorted(summaries, key=lambda item: item[0], reverse=True):
            lines.extend([f"### {path.name}", "", read_text(path).strip(), ""])
    else:
        lines.extend(["无覆盖上一章的十章区间摘要（见下方最近章节概要速览补齐近期因果）。", ""])

    lines.extend(["## 最近定稿正文", ""])
    recent_count = int(config["recent_raw_chapters"])
    recent_start = max(1, chapter - recent_count)
    recent_found = False
    for number in range(recent_start, chapter):
        path = chapter_path(root, number, config)
        if path.is_file():
            recent_found = True
            lines.extend([f"### {path.relative_to(root)}", "", read_text(path).strip(), ""])
    if not recent_found:
        lines.extend(["未找到最近章节正文。", ""])

    previous_card = None
    previous_card_path = root / "memory" / "chapter_cards" / f"{previous:0{int(config['chapter_digits'])}d}.json"
    if previous_card_path.is_file():
        previous_card = load_json(previous_card_path)
        lines.extend(["## 上一章章节卡", "", markdown_json(previous_card), ""])

    card_window = int(config.get("recent_card_summaries", 3))
    recent_cards_brief = []
    for number in range(max(1, previous - card_window + 1), previous + 1):
        cp = root / "memory" / "chapter_cards" / f"{number:0{int(config['chapter_digits'])}d}.json"
        if cp.is_file():
            try:
                c = load_json(cp)
            except json.JSONDecodeError:
                continue
            recent_cards_brief.append({
                "chapter": c.get("chapter"),
                "title": c.get("title"),
                "status": c.get("status"),
                "summary": c.get("summary"),
                "state_changes": c.get("state_changes"),
                "open_questions": c.get("open_questions"),
            })
    if recent_cards_brief:
        lines.extend(["## 最近数章概要、状态变化与未决问题速览", "", markdown_json(recent_cards_brief), ""])

    snapshots: list[tuple[int, Path]] = []
    state_dir = root / "memory" / "state"
    if state_dir.is_dir():
        for sp in state_dir.glob("*.json"):
            m = re.fullmatch(r"(\d+)", sp.stem)
            if m and int(m.group(1)) < chapter:
                snapshots.append((int(m.group(1)), sp))
    if snapshots:
        _, latest_sp = max(snapshots, key=lambda item: item[0])
        lines.extend(["## 最近世界状态快照", "", f"来源：{latest_sp.relative_to(root)}", "", read_text(latest_sp).strip(), ""])

    character_ids, characters = resolve_characters(root, requested_characters, previous_card)
    lines.extend(["## 相关人物", ""])
    if characters:
        lines.append("> 默认只展开当前状态、关系、未结事项与最近数条历史/认知，避免陈年流水稀释当前状态；完整档案请按需 Read characters/ 原文件。")
        lines.append("")
        for record in characters:
            payload = record if full_character_history else compact_character(record)
            lines.extend([f"### {record.get('id')} {record.get('name', '')}", "", markdown_json(payload), ""])
    else:
        lines.extend(["未匹配人物档案；按实际出场人物补充 --character。", ""])

    scored_events: list[tuple[float, int, str, dict[str, Any]]] = []
    events_path = root / "memory" / "events.jsonl"
    if events_path.is_file():
        for _, event in iter_jsonl(events_path):
            if not isinstance(event, dict) or event.get("status") not in {"canon_text", "author_setting"}:
                continue
            if not matching_event(event, character_ids, keywords):
                continue
            haystack = json.dumps(event, ensure_ascii=False).casefold()
            kw_hits = sum(1 for k in keywords if k and k.casefold() in haystack)
            p_hits = len(set(event.get("participants") or []).intersection(character_ids))
            src = event.get("source") or {}
            ev_ch = src.get("chapter") if isinstance(src.get("chapter"), int) else 0
            recency = max(0, 30 - max(0, previous - ev_ch))
            score = kw_hits * 100.0 + p_hits * 5.0 + recency
            scored_events.append((score, ev_ch, str(event.get("id")), event))
    scored_events.sort(key=lambda item: (-item[0], -item[1], item[2]))
    events = [item[3] for item in scored_events]
    lines.extend(["## 相关事件（按关键词命中与近期度排序，近期关键事件不再被旧事件挤掉）", ""])
    if events:
        for event in events[: int(config["max_context_events"])]:
            lines.append(markdown_json(event))
            lines.append("")
    else:
        lines.extend(["未匹配事件；继续用别名、关系与场景词检索。", ""])

    lines.extend([
        "## 活跃伏笔与未结关系",
        "",
        "> 注意：条目内 true_meaning 若附 _true_meaning_status 提示为拟定真相，则该真相尚未在正文证实，角色只能怀疑/调查，不能直接说出真相。",
        "",
    ])
    loops: list[tuple[int, int, str, dict[str, Any]]] = []
    loops_path = root / "memory" / "foreshadowing.jsonl"
    if loops_path.is_file():
        for _, loop in iter_jsonl(loops_path):
            if not isinstance(loop, dict) or loop.get("status") not in {"open", "advanced"}:
                continue
            related = set(loop.get("related_entities") or [])
            due_start = loop.get("due_start")
            due_end = loop.get("due_end")
            due = (due_start is None or chapter >= due_start) and (due_end is None or chapter <= due_end)
            haystack = json.dumps(loop, ensure_ascii=False).casefold()
            relevant = bool(character_ids.intersection(related)) or any(k.casefold() in haystack for k in keywords if k)
            if due or relevant:
                due_score = 1 if due else 0
                ds = due_start if isinstance(due_start, int) else 999999
                loops.append((due_score, -ds, str(loop.get("id")), loop))
    loops.sort(key=lambda item: (-item[0], item[1], item[2]))
    if loops:
        for item in loops[: int(config["max_open_loops"])]:
            lines.append(markdown_json(annotate_loop(item[3])))
            lines.append("")
    else:
        lines.extend(["无匹配的活跃伏笔。", ""])

    lines.extend(["## 关键词原文定位（优先检索近期章节）", ""])
    excerpts = source_excerpts(root, chapter, keywords, int(config["max_source_excerpts"]))
    if excerpts:
        for path, keyword, excerpt in excerpts:
            lines.extend([f"### {path}｜{keyword}", "", f"> {excerpt}", ""])
    else:
        lines.extend(["无关键词命中；可改用别名或语义相关词。", ""])

    lines.extend([
        "## 写作前待办",
        "",
        "- 填写本章写作简报，并逐条对照上方‘本章与后续细纲衔接’的后续 3—5 章 planned 行做冲突排查（赛事、名额、时间跨度、伤病、人物位置与知情）。",
        "- 回查所有计划回述的原文；区分‘正史已写’与‘伏笔拟定真相’。",
        "- 补充语义检索，并排除与当前场景无关的信息。",
        "- 将无出处的新增过去背景提交给作者决定。",
        "- 对照上方‘术语与名词首现解释’：本章凡首次写出的设定性名词（不在‘已进入正史’清单里的），必须在首现同段或就近段给读者自然解释；定稿前可用 `terms --draft` 预检，并在章节卡 new_terms 与 terms.jsonl 登记。",
        "",
    ])
    return "\n".join(lines)


def promote_chapter(
    root: Path,
    card_path: Path,
    chapter_file: Path | None = None,
    update_outline: bool = False,
    allow_unupdated_characters: bool = False,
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

    terms_parser = subparsers.add_parser("terms", help="术语首现与读者解释账本检查、草稿首现预检与客观首现回填")
    terms_parser.add_argument("root", type=Path)
    terms_parser.add_argument("--draft", type=Path, help="检查草稿文件中的首现新词并打印首现段及后续窗口原文")
    terms_parser.add_argument("--chapter", type=int, help="配合 --draft 指定草稿拟对应的章节号（仅作报告标注）")
    terms_parser.add_argument("--term", action="append", default=[], help="额外检查的术语（可重复传）；不加 --draft 时查它在正史真实首现，加 --draft 时强制纳入首现预检")
    terms_parser.add_argument("--autofill", action="store_true", help="仅为账本中缺失 first_appearance 的条目回填客观首现（绝不自动填写或编造 explanation）")
    terms_parser.add_argument("--strict-draft", action="store_true", help="配合 --draft：草稿含未登记首现词或无解释信号高风险词时返回退出码 1")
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
            for message in promote_chapter(args.root, card_p, chap_p, args.update_outline, args.allow_unupdated_characters):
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
            )
            if args.output:
                output = args.output
                if not output.is_absolute():
                    output = args.root.resolve() / output
                if output.exists() and not args.force:
                    raise ValueError(f"输出已存在：{output}；如需覆盖请使用 --force")
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")
                print(f"已生成：{output}")
            else:
                print(content)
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
                if args.strict_draft and ("【高风险】" in report or "（未登记 terms.jsonl！）" in report):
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
