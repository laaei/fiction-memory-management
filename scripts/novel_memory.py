#!/usr/bin/env python3
"""Initialize, inspect, and validate a long-form novel memory project."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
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
}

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

    for name in ("events.jsonl", "foreshadowing.jsonl"):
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
    if normalize_space(quote) not in normalize_space(read_text(path)):
        errors.append(f"{label}：引文未在 {relative} 中找到；不得使用拼接引文")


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
        elif path.stem != f"{chapter:0{int(config['chapter_digits'])}d}":
            errors.append(f"{label}：文件名与 chapter 不一致")
        if not isinstance(card.get("summary"), str) or not card.get("summary", "").strip():
            warnings.append(f"{label}：summary 为空")
        events = card.get("events", [])
        if not isinstance(events, list):
            errors.append(f"{label}：events 必须是数组")
            continue
        for index, event in enumerate(events, start=1):
            event_label = f"{label} events[{index}]"
            validate_event(root, event, event_label, config, errors)
            if isinstance(event, dict) and event.get("id"):
                event_id = str(event["id"])
                if event_id in card_ids:
                    errors.append(f"{event_label}：事件ID在其他章节卡中重复：{event_id}")
                card_ids.add(event_id)

    global_ids: set[str] = set()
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
        except json.JSONDecodeError as exc:
            errors.append(f"events.jsonl：JSON错误：{exc}")
    else:
        warnings.append("缺少 events.jsonl")

    loops_path = root / "memory" / "foreshadowing.jsonl"
    loop_ids: set[str] = set()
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
                elif str(loop_id) in loop_ids:
                    errors.append(f"{label}：重复伏笔ID：{loop_id}")
                else:
                    loop_ids.add(str(loop_id))
                if loop.get("status") not in {"open", "advanced", "resolved", "abandoned"}:
                    errors.append(f"{label}：无效伏笔状态：{loop.get('status')}")
        except json.JSONDecodeError as exc:
            errors.append(f"foreshadowing.jsonl：JSON错误：{exc}")
    else:
        warnings.append("缺少 foreshadowing.jsonl")

    character_ids: set[str] = set()
    for path in sorted((root / "memory" / "characters").glob("*.json")):
        try:
            character = load_json(path)
        except json.JSONDecodeError as exc:
            errors.append(f"characters/{path.name}：JSON错误：{exc}")
            continue
        character_id = character.get("id") if isinstance(character, dict) else None
        if not character_id:
            errors.append(f"characters/{path.name}：缺少人物ID")
        elif str(character_id) in character_ids:
            errors.append(f"characters/{path.name}：重复人物ID：{character_id}")
        else:
            character_ids.add(str(character_id))

    return errors, warnings


def markdown_json(data: Any) -> str:
    return "```json\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n```"


def matching_event(event: dict[str, Any], characters: set[str], keywords: list[str]) -> bool:
    participants = set(event.get("participants") or [])
    if characters and participants.intersection(characters):
        return True
    haystack = json.dumps(event, ensure_ascii=False).casefold()
    return any(keyword.casefold() in haystack for keyword in keywords)


def resolve_characters(root: Path, requested: list[str], previous_card: dict[str, Any] | None) -> tuple[set[str], list[dict[str, Any]]]:
    ids = set(requested)
    if previous_card:
        ids.update(previous_card.get("participants") or [])
        ids.update(previous_card.get("pov") or [])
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
    for path in sorted((root / "manuscript" / "chapters").glob("*.md")):
        try:
            number = int(path.stem)
        except ValueError:
            continue
        if number >= chapter:
            continue
        text = read_text(path)
        folded = text.casefold()
        for keyword in keywords:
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


def build_context(root: Path, chapter: int, requested_characters: list[str], keywords: list[str]) -> str:
    root = root.resolve()
    config = load_config(root)
    if chapter < 1:
        raise ValueError("chapter 必须是正整数")
    previous = chapter - 1
    lines = [
        f"# 第{chapter:0{int(config['chapter_digits'])}d}章基础上下文",
        "",
        "> 本文件是检索起点，不是事实替代品。关键事实须回查正文；未知不得补写为既定事实。",
        "",
        "## 写作约束",
        "",
        "- 分开处理既有事实与本章新增内容。",
        "- 旧情节回述必须能定位到事件或作者设定。",
        "- planned 与 inferred 不得作为已经发生的过去。",
        "- 角色认知不等于客观事实。",
        "",
    ]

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
        lines.extend(["无覆盖上一章的摘要。", ""])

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

    character_ids, characters = resolve_characters(root, requested_characters, previous_card)
    lines.extend(["## 相关人物", ""])
    if characters:
        for record in characters:
            lines.extend([f"### {record.get('id')} {record.get('name', '')}", "", markdown_json(record), ""])
    else:
        lines.extend(["未匹配人物档案；按实际出场人物补充 --character。", ""])

    events: list[dict[str, Any]] = []
    events_path = root / "memory" / "events.jsonl"
    if events_path.is_file():
        for _, event in iter_jsonl(events_path):
            if isinstance(event, dict) and event.get("status") in {"canon_text", "author_setting"}:
                if matching_event(event, character_ids, keywords):
                    events.append(event)
    lines.extend(["## 相关事件", ""])
    if events:
        for event in events[: int(config["max_context_events"])]:
            lines.append(markdown_json(event))
            lines.append("")
    else:
        lines.extend(["未匹配事件；继续用别名、关系与场景词检索。", ""])

    lines.extend(["## 活跃伏笔与未结关系", ""])
    loops: list[dict[str, Any]] = []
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
            relevant = bool(character_ids.intersection(related)) or any(k.casefold() in haystack for k in keywords)
            if due or relevant:
                loops.append(loop)
    if loops:
        for loop in loops[: int(config["max_open_loops"])]:
            lines.append(markdown_json(loop))
            lines.append("")
    else:
        lines.extend(["无匹配的活跃伏笔。", ""])

    lines.extend(["## 关键词原文定位", ""])
    excerpts = source_excerpts(root, chapter, keywords, int(config["max_source_excerpts"]))
    if excerpts:
        for path, keyword, excerpt in excerpts:
            lines.extend([f"### {path}｜{keyword}", "", f"> {excerpt}", ""])
    else:
        lines.extend(["无关键词命中；可改用别名或语义相关词。", ""])

    lines.extend([
        "## 写作前待办",
        "",
        "- 填写本章写作简报。",
        "- 回查所有计划回述的原文。",
        "- 补充语义检索，并排除与当前场景无关的信息。",
        "- 将无出处的新增过去背景提交给作者决定。",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="初始化目录和模板，不覆盖已有文件")
    init_parser.add_argument("root", type=Path)

    validate_parser = subparsers.add_parser("validate", help="校验JSON结构、ID与正文引文")
    validate_parser.add_argument("root", type=Path)

    context_parser = subparsers.add_parser("build-context", help="按章节、人物和关键词组装基础上下文")
    context_parser.add_argument("root", type=Path)
    context_parser.add_argument("--chapter", type=int, required=True)
    context_parser.add_argument("--character", action="append", default=[])
    context_parser.add_argument("--keyword", action="append", default=[])
    context_parser.add_argument("--output", type=Path)
    context_parser.add_argument("--force", action="store_true", help="允许覆盖已生成的上下文文件")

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
        if args.command == "build-context":
            content = build_context(args.root, args.chapter, args.character, args.keyword)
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
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
