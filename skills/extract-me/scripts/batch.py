#!/usr/bin/env python3
"""
Phase 2: 정제된 세션을 400KB 이하 bin으로 묶기
- First-fit decreasing bin packing
- 600KB 초과 세션은 50턴 슬라이딩 윈도우로 분할
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
CLEANED_DIR = PROJECT_ROOT / "analysis" / "cleaned"
OUTPUT_PATH = PROJECT_ROOT / "analysis" / "batches.json"

LIMIT_BYTES = 400 * 1024  # 400KB per bin
WINDOW_SIZE = 50          # 슬라이딩 윈도우 턴 수
WINDOW_OVERLAP = 10       # 겹치는 턴 수


def split_large_session(session_path: Path, size: int) -> list[dict]:
    """600KB 초과 세션을 슬라이딩 윈도우로 분할"""
    data = json.loads(session_path.read_text())
    turns = data["turns"]
    chunks = []
    start = 0

    while start < len(turns):
        end = min(start + WINDOW_SIZE, len(turns))
        chunk_data = {
            "session_id": data["session_id"],
            "project": data["project"],
            "source": data.get("source", "main"),
            "chunk": len(chunks),
            "total_turns": end - start,
            "turns": turns[start:end],
        }
        chunk_text = json.dumps(chunk_data, ensure_ascii=False)
        chunks.append({
            "path": str(session_path),
            "size": len(chunk_text.encode("utf-8")),
            "chunk_index": len(chunks),
            "chunk_start": start,
            "chunk_end": end,
        })
        start += WINDOW_SIZE - WINDOW_OVERLAP

    return chunks


def main():
    if not CLEANED_DIR.exists():
        print("ERROR: analysis/cleaned/ not found. Run clean.py first.")
        sys.exit(1)

    # 모든 정제된 세션 수집
    items = []  # (path, size)
    split_count = 0

    for json_file in sorted(CLEANED_DIR.rglob("*.json")):
        size = json_file.stat().st_size

        if size > 600 * 1024:
            # 큰 세션은 분할
            chunks = split_large_session(json_file, size)
            for chunk in chunks:
                items.append({
                    "path": chunk["path"],
                    "size": chunk["size"],
                    "is_chunk": True,
                    "chunk_index": chunk["chunk_index"],
                    "chunk_start": chunk["chunk_start"],
                    "chunk_end": chunk["chunk_end"],
                })
            split_count += 1
            print(f"  SPLIT {json_file.name}: {size/1024:.0f}KB → {len(chunks)} chunks")
        else:
            items.append({
                "path": str(json_file),
                "size": size,
                "is_chunk": False,
            })

    # First-fit decreasing bin packing
    items.sort(key=lambda x: x["size"], reverse=True)

    bins = []
    for item in items:
        placed = False
        for b in bins:
            if b["total_bytes"] + item["size"] <= LIMIT_BYTES:
                b["items"].append(item)
                b["total_bytes"] += item["size"]
                placed = True
                break
        if not placed:
            bins.append({
                "bin_id": len(bins),
                "items": [item],
                "total_bytes": item["size"],
            })

    # 결과 저장
    output = {
        "total_bins": len(bins),
        "total_sessions": len(list(CLEANED_DIR.rglob("*.json"))),
        "total_items": len(items),
        "split_sessions": split_count,
        "limit_kb": LIMIT_BYTES // 1024,
        "strategy": "first-fit-decreasing",
        "bins": [
            {
                "bin_id": b["bin_id"],
                "total_kb": round(b["total_bytes"] / 1024, 1),
                "item_count": len(b["items"]),
                "items": [
                    {
                        "path": it["path"],
                        "size_kb": round(it["size"] / 1024, 1),
                        "is_chunk": it.get("is_chunk", False),
                        "chunk_index": it.get("chunk_index"),
                        "chunk_start": it.get("chunk_start"),
                        "chunk_end": it.get("chunk_end"),
                    }
                    for it in b["items"]
                ],
            }
            for b in bins
        ],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2))

    # 통계
    bin_sizes = [b["total_bytes"] / 1024 for b in bins]
    bin_counts = [len(b["items"]) for b in bins]

    print(f"\n{'='*50}")
    print(f"Phase 2 완료: {len(bins)} bins")
    print(f"  세션: {output['total_sessions']}개 ({split_count}개 분할)")
    print(f"  bin당 크기: {min(bin_sizes):.0f}~{max(bin_sizes):.0f}KB (avg {sum(bin_sizes)/len(bins):.0f}KB)")
    print(f"  bin당 항목: {min(bin_counts)}~{max(bin_counts)}개 (avg {sum(bin_counts)/len(bins):.1f})")
    print(f"  출력: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
