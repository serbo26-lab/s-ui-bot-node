"""Rebuild the approved historical default fingerprints from this repository."""

import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path

BASE = "19656a0a56a4b91ff938f3a0fb4f88747a04a703"
DISTRIBUTED = (
    "c74980718a9a52ca4da8bff1b0bb79a5aeab617a",
    "ebc957c290d068e8beb3bd7bef2686998ab6a689",
    "02094560a23d50c5ab2cbb826845bdfad968a5fa",
    "761b27ca35ec35f13a6d306e385557d23bd70ad2",
)
SOURCE = "resources/prototype.ru.json"
TARGET = Path("src/sui_bot/content/defaults.v63.json")


def main():
    commits = subprocess.check_output(["git", "rev-list", BASE, "--", SOURCE], text=True)
    bundles = set()
    by_key = defaultdict(set)
    # Only reviewed post-migration bundles are trusted.
    for commit in [*commits.splitlines(), *DISTRIBUTED]:
        blob = subprocess.check_output(["git", "show", f"{commit}:{SOURCE}"])
        bundles.add(hashlib.sha256(blob).hexdigest())
        for key, raw in json.loads(blob).items():
            if raw["text"].strip():
                value = json.dumps([raw["text"], raw.get("entities", [])], sort_keys=True)
                by_key[key].add(hashlib.sha256(value.encode()).hexdigest())
    record = {key: sorted(values) for key, values in by_key.items()}
    record["$bundles"] = sorted(bundles)
    TARGET.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
