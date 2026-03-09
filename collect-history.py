#!/usr/bin/env python3
"""
Claude 대화 기록 수집기
- ~/.claude/projects/ 의 모든 JSONL 을 스캔
- history/{project}/ 에 심볼릭 링크 생성 (복사 없음)
- history/index.json 에 메타데이터 인덱스 생성
"""

import json
import os
import sys
from pathlib import Path
from datetime import datetime

SOURCES = {
    "projects": Path.home() / ".claude" / "projects",
    "transcripts": Path.home() / ".claude" / "transcripts",
}
HISTORY_INDEX = Path.home() / ".claude" / "history.jsonl"
DEST = Path(__file__).parent / "history"


def extract_meta(jsonl_path: Path) -> dict | None:
    """JSONL 파일에서 메타데이터 추출"""
    counts = {}
    first_user_msg = None
    first_ts = None
    last_ts = None

    try:
        with open(jsonl_path, "r") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue

                t = d.get("type", "unknown")
                counts[t] = counts.get(t, 0) + 1

                # 첫 user 메시지 캡처
                if t == "user" and first_user_msg is None:
                    msg = d.get("message", {})
                    content = msg.get("content", "")
                    if isinstance(content, list):
                        content = " ".join(
                            c.get("text", "") for c in content if isinstance(c, dict)
                        )
                    first_user_msg = content[:200]

                # 타임스탬프 추적
                ts = d.get("timestamp")
                if ts:
                    if first_ts is None:
                        first_ts = ts
                    last_ts = ts
    except Exception as e:
        print(f"  SKIP {jsonl_path.name}: {e}", file=sys.stderr)
        return None

    user_count = counts.get("user", 0)
    assistant_count = counts.get("assistant", 0)

    # 대화가 없는 파일은 스킵
    if user_count == 0 and assistant_count == 0:
        return None

    return {
        "file": str(jsonl_path),
        "session_id": jsonl_path.stem,
        "counts": counts,
        "user_messages": user_count,
        "assistant_messages": assistant_count,
        "total_turns": user_count + assistant_count,
        "first_user_message": first_user_msg,
        "first_timestamp": first_ts,
        "last_timestamp": last_ts,
    }


def collect_from_projects(source: Path, index: dict, dest: Path):
    """projects/ 디렉토리에서 수집 (메인 + subagent)"""
    stats = {"files": 0, "linked": 0, "skipped": 0}

    for project_dir in sorted(source.iterdir()):
        if not project_dir.is_dir():
            continue

        project_name = project_dir.name
        clean_name = project_name.replace("-Users-dgsw67-", "").replace("-Users-dgsw67", "root")
        if not clean_name:
            clean_name = "root"

        # 모든 JSONL 재귀 탐색 (subagents 포함)
        jsonl_files = sorted(project_dir.rglob("*.jsonl"))

        if not jsonl_files:
            continue

        main_files = [f for f in jsonl_files if "subagents" not in str(f)]
        sub_files = [f for f in jsonl_files if "subagents" in str(f)]
        print(f"\n📁 {clean_name} ({len(main_files)} main + {len(sub_files)} subagent)")

        project_sessions = index.get(clean_name, [])
        link_dir = dest / clean_name
        link_dir.mkdir(exist_ok=True)

        for jf in jsonl_files:
            stats["files"] += 1
            meta = extract_meta(jf)

            if meta is None:
                stats["skipped"] += 1
                continue

            # subagent 태그
            is_sub = "subagents" in str(jf)
            meta["is_subagent"] = is_sub

            # 심볼릭 링크 (subagent는 sub- 접두어)
            link_name = f"sub-{jf.name}" if is_sub else jf.name
            link_path = link_dir / link_name
            if link_path.exists() or link_path.is_symlink():
                link_path.unlink()
            link_path.symlink_to(jf)

            meta["link"] = str(link_path)
            meta["project"] = clean_name
            meta["source"] = "subagent" if is_sub else "main"
            project_sessions.append(meta)
            stats["linked"] += 1

            turns = meta["total_turns"]
            tag = "[sub]" if is_sub else ""
            preview = (meta["first_user_message"] or "")[:50]
            print(f"  ✓ {tag}{jf.stem[:8]}... ({turns} turns) {preview}")

        if project_sessions:
            project_sessions.sort(key=lambda x: x["total_turns"], reverse=True)
            index[clean_name] = project_sessions

    return stats


def collect_from_transcripts(source: Path, index: dict, dest: Path):
    """transcripts/ 디렉토리에서 수집"""
    stats = {"files": 0, "linked": 0, "skipped": 0}

    if not source.exists():
        return stats

    jsonl_files = sorted(source.rglob("*.jsonl"))
    if not jsonl_files:
        return stats

    print(f"\n📁 _transcripts ({len(jsonl_files)} files)")

    transcript_sessions = index.get("_transcripts", [])
    link_dir = dest / "_transcripts"
    link_dir.mkdir(exist_ok=True)

    for jf in jsonl_files:
        stats["files"] += 1
        meta = extract_meta(jf)

        if meta is None:
            stats["skipped"] += 1
            continue

        link_path = link_dir / jf.name
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        link_path.symlink_to(jf)

        meta["link"] = str(link_path)
        meta["project"] = "_transcripts"
        meta["source"] = "transcript"
        transcript_sessions.append(meta)
        stats["linked"] += 1

        turns = meta["total_turns"]
        preview = (meta["first_user_message"] or "")[:50]
        print(f"  ✓ {jf.stem[:8]}... ({turns} turns) {preview}")

    if transcript_sessions:
        transcript_sessions.sort(key=lambda x: x["total_turns"], reverse=True)
        index["_transcripts"] = transcript_sessions

    return stats


def main():
    DEST.mkdir(exist_ok=True)
    index = {}

    # 1. projects/ (메인 + subagent)
    s1 = collect_from_projects(SOURCES["projects"], index, DEST)

    # 2. transcripts/
    s2 = collect_from_transcripts(SOURCES["transcripts"], index, DEST)

    total_linked = s1["linked"] + s2["linked"]
    total_skipped = s1["skipped"] + s2["skipped"]
    total_files = s1["files"] + s2["files"]

    # 인덱스 저장
    index_path = DEST / "index.json"
    with open(index_path, "w") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)

    # 요약 통계 저장
    summary = {
        "generated_at": datetime.now().isoformat(),
        "source": str(SOURCES),
        "total_projects": len(index),
        "total_sessions": total_linked,
        "total_skipped": total_skipped,
        "top_projects": sorted(
            [(k, sum(s["total_turns"] for s in v), len(v)) for k, v in index.items()],
            key=lambda x: x[1],
            reverse=True,
        )[:10],
    }
    summary_path = DEST / "summary.json"
    with open(summary_path, "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"\n{'='*50}")
    print(f"✅ 완료: {total_linked} sessions linked, {total_skipped} skipped")
    print(f"📊 {len(index)} projects indexed")
    print(f"📁 {DEST}/")
    print(f"📋 {index_path}")
    print(f"\n🏆 Top projects by conversation volume:")
    for name, turns, sessions in summary["top_projects"]:
        print(f"   {name}: {turns} turns across {sessions} sessions")


if __name__ == "__main__":
    main()
