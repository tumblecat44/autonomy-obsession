#!/usr/bin/env python3
"""
Phase 1: JSONL 세션 정제
- user/assistant 텍스트 + 도구 사용 내역만 추출
- 379MB → ~39MB (96.5% 노이즈 제거)
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
HISTORY_INDEX = PROJECT_ROOT / "history" / "index.json"
OUTPUT_DIR = PROJECT_ROOT / "analysis" / "cleaned"


def clean_session(jsonl_path: Path) -> list[dict] | None:
    """JSONL에서 대화 턴만 추출"""
    turns = []
    try:
        with open(jsonl_path, "r", errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue

                msg_type = d.get("type")
                if msg_type not in ("user", "assistant"):
                    continue

                content = d.get("message", {}).get("content", "")

                if isinstance(content, str):
                    if content.strip():
                        turns.append({"role": msg_type, "text": content})

                elif isinstance(content, list):
                    for c in content:
                        if not isinstance(c, dict):
                            continue

                        if c.get("type") == "text":
                            text = c.get("text", "").strip()
                            if text:
                                turns.append({"role": msg_type, "text": text})

                        elif c.get("type") == "tool_use":
                            name = c.get("name", "")
                            inp = c.get("input", {})
                            # 도구 입력은 2KB로 제한
                            inp_str = json.dumps(inp, ensure_ascii=False)
                            if len(inp_str) > 2048:
                                inp_str = inp_str[:2048] + "..."
                            turns.append({
                                "role": "tool_use",
                                "tool": name,
                                "input": inp_str,
                            })

                        elif c.get("type") == "tool_result":
                            result = str(c.get("content", ""))
                            # 도구 결과는 2KB로 제한
                            if len(result) > 2048:
                                result = result[:2048] + "..."
                            turns.append({
                                "role": "tool_result",
                                "content": result,
                            })

    except Exception as e:
        print(f"  ERROR {jsonl_path.name}: {e}", file=sys.stderr)
        return None

    return turns if turns else None


def main():
    if not HISTORY_INDEX.exists():
        print("ERROR: history/index.json not found. Run collect-history.py first.")
        sys.exit(1)

    index = json.loads(HISTORY_INDEX.read_text())
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    total = 0
    cleaned = 0
    total_raw = 0
    total_clean = 0

    for project, sessions in sorted(index.items()):
        project_dir = OUTPUT_DIR / project
        project_dir.mkdir(exist_ok=True)

        for s in sessions:
            total += 1
            src = Path(s["file"])
            if not src.exists():
                continue

            raw_size = src.stat().st_size
            total_raw += raw_size

            turns = clean_session(src)
            if turns is None:
                continue

            out = {
                "session_id": s["session_id"],
                "project": project,
                "source": s.get("source", "main"),
                "total_turns": len(turns),
                "turns": turns,
            }

            out_path = project_dir / f"{s['session_id']}.json"
            out_text = json.dumps(out, ensure_ascii=False)
            out_path.write_text(out_text)

            total_clean += len(out_text.encode("utf-8"))
            cleaned += 1

        print(f"  {project}: {len(sessions)} sessions")

    print(f"\n{'='*50}")
    print(f"Phase 1 완료: {cleaned}/{total} sessions cleaned")
    print(f"  원본: {total_raw/1024/1024:.1f}MB")
    print(f"  정제: {total_clean/1024/1024:.1f}MB")
    print(f"  압축: {(1-total_clean/total_raw)*100:.1f}% 노이즈 제거")
    print(f"  출력: {OUTPUT_DIR}/")


if __name__ == "__main__":
    main()
