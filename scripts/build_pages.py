"""Build a self-contained GitHub Pages artifact from an explicit allowlist."""

import hashlib
import json
import os
from pathlib import Path

from aegis_resolve.ontology.models import Scenario
from aegis_resolve.resolution.blocking import keys
from aegis_resolve.resolution.comparators import FIELDS, LEVELS, prepare
from aegis_resolve.resolution.fellegi_sunter import MATCH, OTHER, START, STRENGTH
from aegis_resolve.resolution.graph import AUTO, REVIEW
from aegis_resolve.simulation.catalog import generate

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "dist" / "aegis-resolve"
STATIC = BASE / "src" / "aegis_resolve" / "static"
PRESETS = (
    Scenario(),
    Scenario(products=40, noise=0.20, seed=42),
    Scenario(products=80, noise=0.45, seed=100),
)


def dataset(config: Scenario) -> dict[str, object]:
    """Export only fake source rows, candidate IDs, grades and shared block names."""
    batch = prepare(generate(config.products, config.noise, config.seed).rows)
    index = {k: set(keys(row)) for k, row in batch.rows.items()}
    return {
        "scenario": config.model_dump(),
        "rows": {k: row.model_dump(mode="json") for k, row in batch.rows.items()},
        "pairs": batch.pairs,
        "values": batch.values.tolist(),
        "keys": [sorted(k[1] for k in index[a] & index[b]) for a, b in batch.pairs],
    }


def build() -> None:
    assets = OUT / "assets"
    payload = {
        "catalogs": [dataset(preset) for preset in PRESETS],
        "config": {
            "fields": FIELDS,
            "levels": LEVELS,
            "match": MATCH.tolist(),
            "other": OTHER.tolist(),
            "strength": STRENGTH,
            "start": START,
            "auto": AUTO,
            "review": REVIEW,
        },
        "benchmark": json.loads((BASE / "docs/benchmark.json").read_text(encoding="utf-8")),
    }
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    engine = (BASE / "pages/engine.js").read_text(encoding="utf-8")
    adapter = (BASE / "pages/demo.js").read_text(encoding="utf-8")
    bundle = (
        '(function (data) {\n"use strict";\n' + engine + "\n" + adapter + "\n})(" + data + ");\n"
    )
    files = {
        "demo.js": bundle.encode(),
        "app.js": (STATIC / "app.js").read_bytes(),
        "style.css": (STATIC / "style.css").read_bytes()
        + b"\n"
        + (BASE / "pages/demo.css").read_bytes(),
        "mark.svg": (STATIC / "mark.svg").read_bytes(),
    }
    allowed = {OUT / "index.html", assets, *(assets / name for name in files)}
    if OUT.is_symlink() or any(p.is_symlink() or p not in allowed for p in OUT.rglob("*")):
        raise SystemExit(f"Unexpected files or links in {OUT}. Check the build directory.")
    assets.mkdir(parents=True, exist_ok=True)
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    if html.count("<!-- pages:runtime -->") != 1:
        raise RuntimeError("Missing the Pages entry point")
    html = html.replace("<!-- pages:runtime -->", '<script src="./assets/demo.js" defer></script>')
    html = html.replace('<html lang="en">', '<html lang="en" data-pages="true">')
    html = html.replace('href="/docs"', 'href="https://github.com/salemmorelli1/aegis-resolve"')
    html = html.replace("API reference ↗", "View source")
    sha = os.environ.get("GITHUB_SHA", "local")
    if sha != "local" and (len(sha) != 40 or not all(c in "0123456789abcdef" for c in sha)):
        raise ValueError("Unexpected Git revision")
    html = html.replace("<head>", f'<head>\n    <meta name="build" content="{sha}" />')
    for filename, content in files.items():
        digest = hashlib.sha256(content).hexdigest()[:12]
        html = html.replace(f'./assets/{filename}"', f'./assets/{filename}?v={digest}"')
        (assets / filename).write_bytes(content)
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"Built {OUT} with {len(PRESETS)} synthetic catalogs")


if __name__ == "__main__":
    build()
