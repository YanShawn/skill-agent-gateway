#!/usr/bin/env python3
"""
Standalone index builder for the Skill & Agent Gateway.

Usage:
    python indexer.py              # Build index and print stats
    python indexer.py --json       # Output raw JSON to stdout
    python indexer.py --validate   # Validate existing index
"""

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

from gateway import build_index, save_index, load_index, INDEX_PATH


def main():
    parser = argparse.ArgumentParser(description="Skill & Agent Gateway — Index Builder")
    parser.add_argument("--json", action="store_true", help="Output index as JSON to stdout")
    parser.add_argument("--validate", action="store_true", help="Validate existing index")
    parser.add_argument("--stats", action="store_true", help="Show statistics only")
    args = parser.parse_args()

    if args.validate:
        if not INDEX_PATH.exists():
            print("❌ No index.json found. Run without --validate to build one.")
            sys.exit(1)
        idx = load_index()
        broken = []
        for item in idx.get("skills", []) + idx.get("agents", []):
            if not Path(item["path"]).exists():
                broken.append(item)
        if broken:
            print(f"⚠️  {len(broken)} items with missing files:")
            for b in broken[:10]:
                print(f"   [{b['type']}] {b['name']}: {b['path']}")
            if len(broken) > 10:
                print(f"   … and {len(broken) - 10} more")
        else:
            print(f"✅ Index valid — {idx['total_skills']} skills, {idx['total_agents']} agents")
        return

    print("🔄 Scanning directories …", file=sys.stderr)
    index = build_index()

    if args.json:
        json.dump(index, sys.stdout, ensure_ascii=False, indent=2)
        print()
        return

    save_index(index)
    print(f"✅ Index built → {INDEX_PATH}")
    print(f"   Skills: {index['total_skills']}")
    print(f"   Agents: {index['total_agents']}")

    if args.stats:
        cats = {}
        for item in index["skills"] + index["agents"]:
            c = item.get("category", "other")
            cats.setdefault(c, {"skill": 0, "agent": 0})[item["type"]] += 1
        print("\n   Category breakdown:")
        for cname in sorted(cats):
            s, a = cats[cname]["skill"], cats[cname]["agent"]
            print(f"     {cname}: {s}S / {a}A")

        sources = {}
        for item in index["skills"] + index["agents"]:
            src = item.get("source", "unknown")
            sources[src] = sources.get(src, 0) + 1
        print("\n   Source breakdown:")
        for src, cnt in sorted(sources.items()):
            print(f"     {src}: {cnt}")


if __name__ == "__main__":
    main()
