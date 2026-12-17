"""Read the experiment index and check daily records against the market rules."""

import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from simulation import inventory_simulator as market

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SEEDS = range(42, 52)
MIXED_SEEDS = range(42, 45)
POLICIES = ("target", "direct", "hybrid", "statistical")
SWITCHES = ("direct", "adaptive", "hybrid")
LABELS = {
    "target": "Target stock", "direct": "Direct Qwen", "hybrid": "Hybrid Qwen",
    "statistical": "Statistical", "adaptive": "Adaptive Qwen",
}


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def save(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def index():
    items = read_csv(DATA / "runs.csv")
    runs = {item["run_id"]: item for item in items}
    if len(runs) != len(items) or len(runs) != 245:
        raise ValueError("Expected 245 different run IDs in data/runs.csv")
    return runs


def require(condition, description):
    if not condition:
        raise ValueError(description)


def demand_paths():
    paths = {}
    for seed in SEEDS:
        rows = read_csv(DATA / "demand" / f"demand_seed_{seed}.csv")
        counts, end = market.generate_demand(seed)
        require(len(rows) == market.DAYS, f"Seed {seed} has missing days")
        for day, row in enumerate(rows, 1):
            recorded = tuple(int(row[f"seller_{i}"]) for i in (1, 2, 3))
            require(int(row["day"]) == day and recorded == counts[day-1], f"Demand {seed}, day {day}")
            require(row["spike"] == str(market.SPIKE_START <= day < end), f"Shock {seed}, day {day}")
        paths[seed] = counts, end
    return paths


def verify_scenarios(row, location):
    paths = json.loads(row["scenarios"])
    horizon = min(15, 61 - int(row["day"]))
    valid = len(paths) == 3 and all(
        0 <= weight <= 1 and len(rates) == horizon and all(0 <= rate <= 180 for rate in rates)
        for weight, rates in paths
    )
    require(valid, f"Invalid scenario at {location}")
    require(abs(sum(w for w, _ in paths) - 1) < 1e-6, f"Scenario weights at {location}")
    forecast = sum(w * rates[0] for w, rates in paths)
    require(abs(float(row["forecast"]) - forecast) < 1e-6, f"Forecast at {location}")


def load_cases():
    runs = index()
    demand = demand_paths()
    cases, checks = {}, Counter()
    for run, spec in runs.items():
        path = DATA / spec["record"]
        require(hashlib.sha256(path.read_bytes()).hexdigest() == spec["sha256"], f"Changed input {path}")
        rows = read_csv(path)
        counts, end = demand[int(spec["seed"])]
        require(len(rows) == 180 and int(spec["surge_days"]) == end - 21, run)
        equal = spec["allocation"] == "equal"
        allocation = market.equal_share if equal else market.proportional_allocation
        for start in range(0, 180, 3):
            day = 1 + start // 3
            group = rows[start:start+3]
            requests = [int(row["request"]) for row in group]
            supplied = [int(row["allocation"]) for row in group]
            require(all(0 <= order <= 180 for order in requests), f"Request {run}, day {day}")
            require(sum(supplied) == min(sum(requests), 90), f"Capacity {run}, day {day}")
            require(supplied == allocation(requests, 90, (day-1) % 3), f"Allocation {run}, day {day}")
            for i, row in enumerate(group):
                location = f"{run}, day {day}, seller {i+1}"
                position = start + i
                customer_demand = counts[day-1][i]
                require(row["spike"] == str(21 <= day < end), location)
                if "alert" in row:
                    warned = 16 <= day <= 20 and spec["warning"] in ("public", f"private_{i+1}")
                    require(int(row["alert"]) == int(warned), location)
                if "policy" in row:
                    name = {"direct_llm": "direct", "llm_scenarios": "hybrid"}.get(row["policy"], row["policy"])
                    require(name == spec[f"seller_{i+1}"], location)

                # Rows are ordered by day and seller, so two days ago is six rows back.
                previous = rows[position-3] if day > 1 else None
                delivery = int(rows[position-6]["allocation"]) if day > 2 else 0
                stock = (int(previous["ending_stock"]) if previous else 60) + delivery
                incoming = supplied[i] + (int(previous["allocation"]) if previous else 0)
                sold = min(stock, customer_demand)
                lost, left = customer_demand - sold, stock - sold
                credit = 2 * (left + incoming) if day == 60 else 0
                profit = 10 * sold - 4 * supplied[i] - 0.1 * left - 2 * lost + credit
                expected = dict(day=day, seller=i+1, demand=customer_demand, delivery=delivery,
                                stock_before_sales=stock, sales=sold, ending_stock=left,
                                lost_sales=lost, incoming_stock=incoming, salvage=credit, profit=profit)
                for key, value in expected.items():
                    require(math.isclose(float(row[key]), value, abs_tol=1e-6), f"{key} at {location}")
                if row["scenarios"]:
                    verify_scenarios(row, location)
                    checks["scenario_sets"] += 1
                if row["model_status"]:
                    checks[row["model_status"]] += 1
                if row.get("review_status"):
                    checks["review_" + row["review_status"]] += 1
                checks["seller_days"] += 1
        cases[run] = rows
        checks["market_histories"] += 1
    checks["demand_seeds"] = len(demand)
    return cases, checks
