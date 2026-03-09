#!/usr/bin/env python3
"""Assemble all layer synthesis files into final rules.yaml"""

import yaml
from pathlib import Path
from datetime import date

SYNTHESIS_DIR = Path(__file__).parent.parent / "analysis" / "synthesis"
OUTPUT = Path(__file__).parent.parent / "analysis" / "rules.yaml"

LAYER_NAMES = {
    0: "목표 함수",
    1: "금지 규칙",
    2: "트레이드오프 가중치",
    3: "예외 조건",
    4: "불확실성 처리",
    5: "상태 변화",
    6: "감정 방향성",
    7: "실패 패턴",
    8: "자기 수정 루프",
    9: "서사적 자아",
}

def main():
    layers = []
    total_rules = 0

    for layer_id in range(10):
        filepath = SYNTHESIS_DIR / f"layer-{layer_id:02d}.yaml"
        with open(filepath, 'r') as f:
            data = yaml.safe_load(f)

        # Handle both formats: dict with 'rules' key or direct list
        if isinstance(data, dict):
            rules = data.get('rules', [])
            layer_name = data.get('name', LAYER_NAMES[layer_id])
        elif isinstance(data, list):
            rules = data
            layer_name = LAYER_NAMES[layer_id]
        else:
            rules = []
            layer_name = LAYER_NAMES[layer_id]

        total_rules += len(rules)
        layers.append({
            'id': layer_id,
            'name': layer_name,
            'rules': rules,
        })

    output = {
        'meta': {
            'total_sessions_analyzed': 1196,
            'total_moments_extracted': 1379,
            'total_rules_synthesized': total_rules,
            'generated_at': str(date.today()),
            'confidence_note': '빈도(frequency)가 높을수록 confidence가 높다. high=7+, medium=4-6, low=1-3.',
            'pipeline': 'Phase1(정제) → Phase2(배치) → Phase3(Haiku추출) → Phase4(Opus종합)',
        },
        'layers': layers,
    }

    with open(OUTPUT, 'w') as f:
        yaml.dump(output, f, allow_unicode=True, default_flow_style=False, width=200, sort_keys=False)

    print(f"rules.yaml generated: {total_rules} rules across {len(layers)} layers")
    print(f"File size: {OUTPUT.stat().st_size / 1024:.1f}KB")

if __name__ == "__main__":
    main()
