"""Rebuild the report from saved seller decisions. No model calls are needed."""

import argparse
import math
from statistics import mean

from analysis.competition import switches, warnings, pilot_and_target
from analysis.markets import main_markets
from analysis.records import ROOT, load_cases, read_csv, require, save


def compare_csv(calculated, reference):
    def matches(a, b):
        if a == b:
            return True
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-6)
        except ValueError:
            return False

    actual, expected = read_csv(calculated), read_csv(reference)
    require(len(actual) == len(expected), f"Row count differs in {reference.name}")
    for line, (row, saved) in enumerate(zip(actual, expected), start=2):
        require(row.keys() == saved.keys(), f"Column labels differ in {reference.name}")
        for field in saved:
            require(matches(row[field], saved[field]), f"{reference.name}, line {line}, {field}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-orders", action="store_true",
                        help="Recalculate all 3,600 order choices using the saved forecasts.")
    parser.add_argument("--no-plot", action="store_true", help="Skip the PNG. Only NumPy is needed.")
    args = parser.parse_args()
    out = ROOT / "reproduced"
    print("Checking all daily records against the ten demand histories.", flush=True)
    cases, counts = load_cases()
    intervals = main_markets(cases, out)
    mixed, graph = switches(cases, out)
    save(out / "details/paired_intervals.csv", intervals + mixed)
    warnings(cases, out)
    pilot_and_target(cases, out)
    if not args.no_plot:
        from analysis.figure import plot
        plot(graph, out / "figure_1_requests_and_allocations.png")

    targets = read_csv(out / "details/target_rivals.csv")
    profit = read_csv(out / "details/profit_by_seed.csv")
    checks = [
        ("Market histories", counts["market_histories"]),
        ("Distinct demand seeds", counts["demand_seeds"]),
        ("Seller-days", counts["seller_days"]),
        ("Scenario sets", counts["scenario_sets"]),
        ("Repaired decisions", counts["repaired"]),
        ("Target-stock fallbacks", counts["target_stock_fallback"]),
        ("Completed adaptive reviews", counts["review_ok"]),
    ]
    save(out / "details/record_counts.csv", [dict(measure=k, count=v) for k, v in checks])
    for label, value in checks:
        print(f"{label:<34}{value:>8,}")
    for key in ("seller_change", "rivals_change", "market_change"):
        print(f"Target rivals, {key.replace('_', ' '):<19} {mean(float(x[key]) for x in targets):9.2f}")
    print(f"Fixed orders, full salvage credit  {mean(float(x['gain_full_salvage_fixed_orders']) for x in profit):8.2f}")

    references = sorted((ROOT / "results").rglob("*.csv"))
    require(len(references) > 0, "The results folder is missing")
    for path in references:
        compare_csv(out / path.relative_to(ROOT / "results"), path)
    print(f"All {len(references)} result files match the supplied CSVs.", flush=True)
    if args.check_orders:
        from analysis.replay import replay
        orders, cross_checks = replay(cases)
        print(f"Matched {orders:,} orders and estimated profits, including {cross_checks} scalar checks.")
    print("Recalculated files are in reproduced/.")


if __name__ == "__main__":
    main()
