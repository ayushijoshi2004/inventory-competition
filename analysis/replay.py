"""Reconstruct the state behind each forecast and score its 19 possible orders again."""

import json
import math
from collections import deque

from simulation import inventory_simulator as market
from simulation.rollouts import score_orders
from .records import SEEDS, require


def replay(cases):
    decisions = comparisons = 0
    for policy in ("statistical", "hybrid"):
        for seed in SEEDS:
            rows = cases[f"main_{policy}_{seed}"]
            for index, row in enumerate(rows):
                day = int(row["day"])
                seller = int(row["seller"]) - 1
                past = rows[max(seller, index-21):index:3]
                state = market.Seller(
                    stock=int(row["stock_before_sales"]),
                    incoming=deque([int(past[-1]["allocation"]) if past else 0]),
                    demand_history=deque((int(r["demand"]) for r in past), maxlen=7),
                    fulfillment_history=deque(
                        ((int(r["request"]), int(r["allocation"])) for r in past), maxlen=7
                    ),
                )
                scenarios = json.loads(row["scenarios"])
                label = f"{policy}, seed {seed}, day {day}, seller {seller+1}"
                if policy == "statistical":
                    expected = market.statistical_scenarios(state, min(61-day, 15))
                    require([list(s) for s in expected] == scenarios, label)
                random_seed = (seed * 100_003 + 3 * day + seller) % (2**31)
                inputs = (state, scenarios, 12, random_seed, 0, day >= 46)
                result = score_orders(*inputs)
                if seller == 0 and day in (1, 21, 46, 60):
                    require(market.evaluate_orders(*inputs) == result, f"Scalar check at {label}")
                    comparisons += 1
                require(result.order == int(row["request"]), f"Order mismatch at {label}")
                require(math.isclose(result.sampled_profit, float(row["sampled_profit"]), abs_tol=1e-6),
                        f"Profit estimate at {label}")
                decisions += 1
            print(f"Checked {policy} orders for seed {seed}", flush=True)
    return decisions, comparisons
