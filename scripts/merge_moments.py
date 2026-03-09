#!/usr/bin/env python3
"""Merge all bin-*.yaml moment files, group by layer, output per-layer files and stats."""

import os
import yaml
import json
from collections import defaultdict
from pathlib import Path

MOMENTS_DIR = Path(__file__).parent.parent / "analysis" / "moments"
OUTPUT_DIR = Path(__file__).parent.parent / "analysis" / "merged"

def load_moments(filepath):
    """Load moments from a YAML file, handling various formats."""
    with open(filepath, 'r') as f:
        content = f.read()

    # Some files have 'moments:' key, some are just lists
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError:
        # Try parsing as multiple documents
        try:
            docs = list(yaml.safe_load_all(content))
            data = docs[0] if docs else None
        except:
            return []

    if data is None:
        return []

    if isinstance(data, dict):
        if 'moments' in data:
            moments = data['moments']
        else:
            # Single moment dict
            moments = [data]
    elif isinstance(data, list):
        moments = data
    else:
        return []

    if not isinstance(moments, list):
        return []

    return [m for m in moments if isinstance(m, dict) and 'layer' in m]

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Collect all moments grouped by layer
    by_layer = defaultdict(list)
    total = 0
    bin_count = 0

    for yf in sorted(MOMENTS_DIR.glob("bin-*.yaml")):
        moments = load_moments(yf)
        bin_count += 1
        for m in moments:
            layer = m.get('layer', -1)
            # Add source bin info
            m['_source_bin'] = yf.stem
            by_layer[layer].append(m)
            total += 1

    # Write per-layer files
    stats = {
        "total_moments": total,
        "bins_processed": bin_count,
        "layers": {}
    }

    for layer_id in sorted(by_layer.keys()):
        moments = by_layer[layer_id]
        layer_file = OUTPUT_DIR / f"layer-{layer_id:02d}.yaml"

        with open(layer_file, 'w') as f:
            yaml.dump(moments, f, allow_unicode=True, default_flow_style=False, width=200)

        size_kb = layer_file.stat().st_size / 1024
        stats["layers"][f"layer_{layer_id}"] = {
            "count": len(moments),
            "size_kb": round(size_kb, 1)
        }

    # Write stats
    stats_file = OUTPUT_DIR / "stats.json"
    with open(stats_file, 'w') as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)

    print(f"Merged {total} moments from {bin_count} bins into {len(by_layer)} layers")
    for lid in sorted(by_layer.keys()):
        count = len(by_layer[lid])
        size = stats["layers"][f"layer_{lid}"]["size_kb"]
        print(f"  Layer {lid}: {count} moments ({size}KB)")

if __name__ == "__main__":
    main()
