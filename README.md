# Aegis Resolve

**[Open the live demo](https://salemmorelli1.github.io/aegis-resolve/)** · [Walkthrough](docs/reviewer-guide.md) · [Run locally](#run-the-demo) · [Architecture](docs/ADR-001-catalog.md) · [Model](docs/ADR-002-linkage.md) · [Benchmark JSON](docs/benchmark.json)

**Which catalog rows describe the same part?** A stockroom reviewer has five exports, inconsistent part numbers and a choice to make. Merging two different variants hides a stock discrepancy. Keeping duplicate rows inflates the catalog.

Aegis Resolve shows the evidence behind each match and lets a reviewer accept or reject uncertain pairs. Each decision refits the model and rebuilds the groups. All five fire equipment catalogs are fictional.

Start with the [first decision](#try-the-first-decision). The live demo runs in your browser without an account or installation. **New demo** offers three sample datasets. **Benchmarks** shows the separate held-out experiment described below.

Reviews stay in the current browser tab and normally survive a refresh. Use **Decision log → Export JSON** before closing the tab or starting a new demo. For custom scenarios, a persistent SQLite history and the FastAPI endpoints, run the Python version locally.

## Run the demo

With Docker Compose, run `docker compose up --build` and open [the workbench](http://127.0.0.1:8000/). Stop it with `docker compose down`. Decisions persist in the `catalog` volume.

For a local install, open Git Bash in the repository. Use Python 3.11 or later.

```bash
python -m venv .venv
if [ -f .venv/Scripts/activate ]; then
  source .venv/Scripts/activate
else
  source .venv/bin/activate
fi
python -m pip install -e ".[dev]"
aegis-resolve
```

Open [the workbench](http://127.0.0.1:8000/) or [the interactive API](http://127.0.0.1:8000/docs). The application initializes its database on first start. Stop it with Ctrl+C. Set `AEGIS_DB=:memory:` before launch for a disposable session.

## Try the first decision

1. Start with seed 25, 60 products and 30% noise. The five sources contribute 300 rows. The first pair contains two **hose clamps**. Their part numbers end in different letters, and one series name is missing an “i.”
2. Open **Why this pair?** to see how the rows entered the candidate set. Read the signed log odds. The conflicting suffixes lower the score, while agreement on material raises it.
3. Select **Link graph**. Click a supporting row to inspect its original values and the links that put it in the group.
4. Choose **Confirm match** or **Keep separate** and record a short note. The model refits and the graph rebuilds. Open **Decision log** to compare the original evidence, model versions and group counts. Export JSON to keep a copy.

The [reviewer guide](docs/reviewer-guide.md) includes the answer key for this example and a local API exercise.

## How the pieces fit

The diagram shows the local Python application. For GitHub Pages, the [build script](scripts/build_pages.py) exports synthetic records, candidate pairs and comparison grades. The [browser implementation](pages/engine.js) fits the model and rebuilds the constrained groups in JavaScript. It runs entirely within the tab. The published files exclude the SQLite database and the simulator's answer key.

```mermaid
flowchart TD
    A["Five synthetic catalogs"] --> B["Frozen Pydantic records"]
    B --> I["SQLite source snapshots"]
    I --> C["Indexed candidate pairs"]
    C --> D["Fellegi–Sunter model"]
    D --> E["Constrained NetworkX groups"]
    E --> F["Catalog and review queue"]
    F --> G["Reviewer decision"]
    G --> H["SQLite event log"]
    H --> D
    H --> E
```

| Layer | Responsibility |
| --- | --- |
| [Simulation](src/aegis_resolve/simulation/catalog.py) | Generate related variants, omitted fields, clipped part numbers, suffix errors and spelling changes. Store ground truth outside the matching inputs. |
| [Ontology](src/aegis_resolve/ontology/models.py) | Keep source rows, pair evidence, resolved parts and decisions distinct. |
| [Resolution](src/aegis_resolve/resolution) | Block candidates, compare fields, fit a regularized mixture and build groups subject to cross-record constraints. |
| [Persistence](src/aegis_resolve/ontology/repository.py) | Append source snapshots and decisions. Serialize writes and check run IDs and revisions. |
| [Application](src/aegis_resolve/api/main.py) | Serve the same review workflow through FastAPI and a [bundled web client](src/aegis_resolve/static). |

## What the benchmark found

The benchmark fits on one synthetic catalog and scores a separately generated catalog. Each has **1,000 products**, 5,000 rows and a 30% field noise setting. The test catalog contains 10,000 true pairs among 12,497,500 possible pairs. Blocking retained 9,794 of those true pairs in 28,409 candidates, a **99.77% reduction** and **97.94% blocking recall**.

| Held-out measure | Initial fit | After 20 training reviews |
| --- | ---: | ---: |
| Direct pair precision at 0.85 | 84.92% | 84.92% |
| Direct pair recall across all true pairs | 86.95% | 86.95% |
| Precision within final groups | 98.67% | 98.67% |
| Recall within final groups | 90.79% | 90.79% |
| F1 within final groups | 94.57% | 94.57% |
| Candidate Brier score, lower is better | 0.079052 | 0.079173 |

The grouped catalog recovered **9,079** true pairs with **122** false joins and **921** missed pairs. Group constraints exclude some high-scoring conflicts. Paths through other rows can also reunite pairs missed by direct scoring. Group precision and pair probability calibration answer different questions.

The 20 most uncertain eligible training pairs included 19 matches and one nonmatch. Labeling them changed the fitted probabilities but left the reported classification counts unchanged. The Brier score worsened slightly. This single synthetic trial gives no evidence that feedback improves generalization. Read the [evaluation protocol and assumptions](docs/ADR-002-linkage.md) before interpreting the figures.

## Reproduce and verify

From the activated environment above, run the following commands.

```bash
ruff check src tests scripts
ruff format --check src tests scripts
mypy src
python -m pytest -q
aegis-benchmark > benchmark-local.json
python scripts/check_benchmark.py benchmark-local.json
```

For a browser test, install `python -m pip install -e ".[ui]"`, then run `python -m playwright install chromium` and `python scripts/browser_smoke.py`. It starts a separate in-memory server and checks desktop and phone layouts. The [CI workflow](.github/workflows/ci.yml) also exercises the packaged app and Docker Compose.

### GitHub Pages

After installing the browser test dependencies, build and verify the static version with these commands.

```bash
python scripts/build_pages.py
python scripts/pages_smoke.py
python -m http.server 8080 --bind 127.0.0.1 --directory dist
```

Open the [static preview](http://127.0.0.1:8080/aegis-resolve/) and press Ctrl+C in the terminal when finished. The test compares review order, evidence, scores, edges and groups with Python for each preset before and after reviews. It also checks tab isolation and verifies that decisions generate no network requests.

[GitHub Actions](https://github.com/salemmorelli1/aegis-resolve/actions/workflows/ci.yml) publishes only the tested `dist/aegis-resolve/` artifact from `main` after the Python, browser and container checks pass. A final job checks the deployed commit and repeats the review workflow against the public URL at desktop and mobile widths.

## Scope and limitations

This portfolio demo supports one reviewer per browser tab on Pages or a single local workshop with SQLite. All sizes, part names and source rows are fictional. A match represents catalog identity only. It provides no guidance on physical fit or suitability for service.

The generator assumes each product appears once in every source. The grouping rules depend on that assumption. The API has no user authentication, the log records self-reported reviewer names, and anyone with database administration access can change the file. Keep the service on localhost and use synthetic notes. A real catalog deployment would first need measured source error rates, a process for reversing reviews, authenticated access and separate validation.
