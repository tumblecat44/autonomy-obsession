#!/usr/bin/env python3
"""Extract condensed rules (no evidence) for pretend-as-me.md generation."""

import yaml
from pathlib import Path

RULES = Path(__file__).parent.parent / "analysis" / "rules.yaml"
OUTPUT = Path(__file__).parent.parent / "analysis" / "rules_condensed.yaml"

def condense_rule(r):
    """Keep only rule text, confidence, frequency, and exceptions (without evidence)."""
    condensed = {
        'id': r.get('id', ''),
        'rule': r.get('rule', ''),
        'confidence': r.get('confidence', ''),
        'frequency': r.get('frequency', 0),
    }
    exceptions = r.get('exceptions', [])
    if exceptions:
        condensed['exceptions'] = []
        for ex in exceptions:
            if isinstance(ex, dict):
                condensed['exceptions'].append({
                    'condition': ex.get('condition', ''),
                    'behavior': ex.get('behavior', ''),
                })
    return condensed

def main():
    with open(RULES, 'r') as f:
        data = yaml.safe_load(f)

    condensed = {
        'meta': data['meta'],
        'layers': []
    }

    for layer in data['layers']:
        rules = [condense_rule(r) for r in layer.get('rules', [])]
        condensed['layers'].append({
            'id': layer['id'],
            'name': layer['name'],
            'rules': rules,
        })

    with open(OUTPUT, 'w') as f:
        yaml.dump(condensed, f, allow_unicode=True, default_flow_style=False, width=200, sort_keys=False)

    size = OUTPUT.stat().st_size / 1024
    print(f"Condensed rules: {size:.1f}KB (evidence removed)")

if __name__ == "__main__":
    main()
