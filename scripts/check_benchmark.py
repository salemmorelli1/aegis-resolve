"""Verify a full benchmark run and flag changes to the published results."""

import json
import sys
from pathlib import Path


def main() -> None:
    observed = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    reference = json.loads(
        (Path(__file__).resolve().parents[1] / "docs" / "benchmark.json").read_text(
            encoding="utf-8"
        )
    )
    if observed != reference:
        raise SystemExit(
            "The benchmark changed. Inspect the new counts and update the report if justified."
        )
    for stage in ("before", "after"):
        result = observed[stage]
        if not result["converged"] or result["true_pairs"] != 10000:
            raise SystemExit("Expected convergence and 10,000 true pairs.")
        if result["reduction"] <= 0.98 or result["blocking_recall"] <= 0.97:
            raise SystemExit("Candidate reduction or recall is below the demo goal.")
    print("Both stages reproduce the published synthetic benchmark.")


if __name__ == "__main__":
    main()
