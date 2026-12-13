"""The final settings of the three applications: settings/{genes,stocks,haplotypes}.json."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def settings(app: str) -> dict:
    return json.loads((ROOT / "settings" / f"{app}.json").read_text())
