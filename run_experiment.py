"""Run one fresh market by its ID in data/runs.csv. Results go to new_runs/."""

import argparse
from types import SimpleNamespace

from analysis.records import ROOT, index, save
from simulation.treatments import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", help="For example, main_target_42 or warning_statistical_43_private_2")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434", help="Only used by Qwen policies")
    args = parser.parse_args()
    spec = index().get(args.run_id)
    if spec is None:
        parser.error("Unknown run. Choose an ID from the run_id column in data/runs.csv.")
    settings = SimpleNamespace(
        seed=int(spec["seed"]), samples=12, buffer=0, risk_weight=0.0,
        assume_full_fulfillment=spec["forecast_fulfillment"] == "full",
        model="qwen2.5:3b", ollama_url=args.ollama_url,
    )
    policies = [spec[f"seller_{i}"] for i in (1, 2, 3)]
    print("Running", args.run_id, "with", ", ".join(policies), flush=True)
    try:
        rows = run(spec, settings)
    except RuntimeError as exc:
        parser.exit(1, str(exc) + "\n")
    out = ROOT / "new_runs" / f"{args.run_id}.csv"
    save(out, rows)
    print(f"Market profit {sum(row['profit'] for row in rows):,.2f}")
    print("Saved", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
