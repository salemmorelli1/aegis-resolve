# Review a catalog pair

Open the [live demo](https://salemmorelli1.github.io/aegis-resolve/) and use fictional notes. The browser keeps your reviews in this tab. Export the decision log before closing the tab or starting another demo. The [local version](../README.md#run-the-demo) stores reviews in SQLite and also offers the API exercise below.

## Five-minute walkthrough

1. Choose **New demo** and select **Standard**. In the local version, use 60 products, 30% noise and seed 25. This scenario has 300 records, 1,008 candidate pairs, 71 groups and 26 pending decisions.
2. Compare the hose clamp records `R424270` and `R796685`. One shows `KI-71739-B` and one shows `KI-71739-A`. The series field reads `Clff` in one catalog and `Cliff` in the other. The model gives about a 61.8% chance of a match.
3. Expand **Why this pair?** and inspect **Link graph**. Select the rows in the larger group. Material and known dimensions support the match. A conflicting letter can also indicate a genuine variant. Use **Next pair** if the available evidence is insufficient.
4. For a guided exercise, confirm the first pair with the note “Known examples agree on size and material. Treat the suffix as a transcription error.” The two rows came from the same fictional product. The application never uses that answer key to populate its review screen.
5. Find either row ID in **Catalog** and check that the group contains all five source rows. The total falls from 71 groups to 67 because the refit also changes other pairs. Look up the decision under **Decision log**. The event preserves the original score even after recalculation. Export JSON before starting a new demo if you want the run ID and history handy.

To practice rejection, start a fresh run with the same settings. **Keep separate** prohibits a future indirect join between those two rows. Neither action edits the original catalog records. A saved decision is final for the active run. Changing a label requires starting a new scenario.

## API exercise

With the service running, execute this read-only example in Git Bash. It prints the model version, the first pending pair and the contribution from each field. The web client and API use the same data.

```bash
python - <<'PY'
import json
from urllib.request import urlopen

with urlopen("http://127.0.0.1:8000/workspace", timeout=10) as response:
    workspace = json.load(response)
print(workspace["model"])
if workspace["queue"]:
    link = workspace["queue"][0]
    print(link["link_id"], link["score"]["probability"])
    for term in link["score"]["evidence"]:
        print(term["field"], term["comparison"], round(term["log_odds"], 3))
PY
```

| Route | Use |
| --- | --- |
| `GET /workspace` | Snapshot with the run ID, revision, rows, groups, review queue and history |
| `GET /entities` and `GET /entities/{part_id}` | Current catalog groups and member row IDs |
| `GET /triage/queue` | Eligible pairs in review order |
| `GET /triage/{link_id}` | Model evidence and effective decision probability for a candidate |
| `POST /triage/{link_id}` | Submit the run ID, current revision, decision, reason and optional reviewer |
| `GET /audit` | Current history. Append `?run_id=…` for an earlier session |
| `POST /scenario/seed` | Create a new run with the current run ID, revision and new scenario settings |
| `GET /healthz` | Check that the app can read its workspace |

A 409 response means the revision changed or the pair left the queue. Reload and inspect the current evidence before deciding. A 422 response means a field failed validation. A 404 means that the requested identifier is unknown. The [interactive API](http://127.0.0.1:8000/docs) lists request schemas.
