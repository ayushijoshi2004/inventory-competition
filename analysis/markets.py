"""Tables 1 and 2, paired intervals, and the assumptions tested in section 7."""

from itertools import product
from math import comb, isclose
from statistics import mean, variance

import numpy as np

from .records import LABELS, POLICIES, SEEDS, require, save


def total(rows, key):
    return round(sum(float(row[key]) for row in rows), 6)


def metrics(rows):
    spike = [r for r in rows if r["spike"] == "True"]
    end = int(spike[-1]["day"])
    after = rows[3*end:]
    errors = [abs(float(r["forecast"]) - int(r["demand"])) for r in rows if r["forecast"]]
    return dict(
        surge_days=end - 20,
        market_profit=total(rows, "profit"),
        spike_fill_pct=100 * total(spike, "sales") / total(spike, "demand"),
        mae=mean(errors) if errors else None,
        forecasts=len(errors),
        units_sold=total(rows, "sales"),
        lost_units=total(rows, "lost_sales"),
        spike_lost_units=total(spike, "lost_sales"),
        holding_cost=total(rows, "ending_stock") * 0.1,
        post_surge_holding_cost=total(after, "ending_stock") * 0.1,
        terminal_units=total(rows[-3:], "ending_stock") + total(rows[-3:], "incoming_stock"),
        day_21_stock=total(rows[60:63], "stock_before_sales"),
        mean_closing_stock_per_seller=total(rows, "ending_stock") / len(rows),
        first_20_allocations=total(rows[:60], "allocation"),
        first_20_sales=total(rows[:60], "sales"),
        units_requested=total(rows, "request"),
        units_allocated=total(rows, "allocation"),
    )


def paired(name, metric, differences):
    values = np.array(differences, dtype=float)
    n = len(values)
    if n == 10:
        sample = np.random.default_rng(598).integers(0, n, (100_000, n))
        means = values[sample].mean(axis=1)
    elif n == 3:
        means = np.array([mean(draw) for draw in product(differences, repeat=n)])
    else:
        raise ValueError("Paired analysis expects three or ten seed averages")
    low, high = np.quantile(means, [0.025, 0.975], method="inverted_cdf")
    return dict(comparison=name, measure=metric, seeds=n, mean_change=round(mean(differences), 6),
                lower_95=round(float(low), 6), upper_95=round(float(high), 6),
                positive_seeds=sum(x > 1e-6 for x in differences))


def sign_test(values):
    # Exclude ties before counting the smaller tail.
    wins = sum(x > 1e-6 for x in values)
    losses = sum(x < -1e-6 for x in values)
    n = wins + losses
    tail = sum(comb(n, k) for k in range(min(wins, losses) + 1))
    return wins, losses, min(1.0, 2 * tail / 2**n)


def demand_check(cases, out):
    rows = [row for s in SEEDS for row in cases[f"main_direct_{s}"]]
    stats = []
    for phase, spike in [("Ordinary", "False"), ("Surge", "True")]:
        demand = [int(r["demand"]) for r in rows if r["spike"] == spike]
        stats.append(dict(period=phase, seller_days=len(demand), mean_demand=round(mean(demand), 4),
                          sample_variance=round(variance(demand), 4)))
    save(out / "details/demand_check.csv", stats)


def main_markets(cases, out):
    demand_check(cases, out)
    policies = (*POLICIES, "full_supply")
    names = dict(LABELS, full_supply="Statistical, full supply assumed")
    by_seed = {}
    for name in policies:
        key = "full_supply" if name == "full_supply" else "main_" + name
        for s in SEEDS:
            by_seed[name, s] = metrics(cases[f"{key}_{s}"])

    def avg(name, field):
        return mean(by_seed[name, s][field] for s in SEEDS)

    def changes(a, b, field):
        return [by_seed[a, s][field] - by_seed[b, s][field] for s in SEEDS]

    save(out / "details/market_by_seed.csv", [
        dict(policy=names[name], seed=s, **measurements)
        for (name, s), measurements in by_seed.items()
    ])

    summary = []
    for name in POLICIES:
        profit = avg(name, "market_profit")
        summary.append(dict(
            policy=names[name], seeds=len(SEEDS), mean_market_profit=f"{profit:.2f}",
            mean_profit_per_seller=f"{profit/3:.2f}", spike_fill_pct=f"{avg(name, 'spike_fill_pct'):.2f}",
            mae_units=f"{avg(name, 'mae'):.2f}" if avg(name, "forecasts") else "",
            mean_terminal_units=f"{avg(name, 'terminal_units'):.1f}",
        ))
    save(out / "table_1_market_outcomes.csv", summary)

    # With demand fixed, a sale adds 10 in revenue, avoids a 2 penalty and uses 4 of stock.
    # An unsold unit costs 4 at purchase and earns 2 at the end.
    accounting = []
    for s in SEEDS:
        hybrid, direct = by_seed["hybrid", s], by_seed["direct", s]
        sales = hybrid["units_sold"] - direct["units_sold"]
        stock = hybrid["terminal_units"] - direct["terminal_units"]
        saving = direct["holding_cost"] - hybrid["holding_cost"]
        gain = hybrid["market_profit"] - direct["market_profit"]
        require(isclose(8 * sales - 2 * stock + saving, gain, abs_tol=1e-6), f"Profit gap, seed {s}")
        accounting.append(dict(seed=s, surge_days=hybrid["surge_days"], sales_change=sales,
                               terminal_units_change=stock, sales_effect=8*sales, stock_effect=-2*stock,
                               holding_saving=round(saving, 2), profit_gain=round(gain, 2),
                               gain_full_salvage_fixed_orders=round(gain + 2*stock, 2)))
    save(out / "details/profit_by_seed.csv", accounting)
    components = [
        ("Sales", "sales_effect", "sales_change", "units sold", 8),
        ("Unsold units", "stock_effect", "terminal_units_change", "terminal units", -2),
        ("Holding costs", "holding_saving", "holding_saving", "dollars saved", 1),
        ("Net change", "profit_gain", None, "", ""),
    ]
    save(out / "table_2_profit_breakdown.csv", [
        dict(component=title,
             mean_change=f"{mean(r[key] for r in accounting):.2f}" if key else "",
             units=units, dollars_per_unit=price,
             mean_profit_effect=f"{mean(r[field] for r in accounting):.2f}")
        for title, field, key, units, price in components
    ])
    save(out / "details/duration.csv", [
        dict(surge_days=label, seeds=len(group),
             mean_profit_gain=round(mean(row["profit_gain"] for row in group), 2))
        for label, group in [("Up to 7", [r for r in accounting if r["surge_days"] <= 7]),
                             ("Above 7", [r for r in accounting if r["surge_days"] > 7])]
    ])
    save(out / "details/supply_assumptions.csv", [
        dict(policy=names[name], **{field: round(avg(name, field), 4) for field in
             ("day_21_stock", "spike_lost_units", "spike_fill_pct", "market_profit")})
        for name in ("full_supply", "statistical")
    ])
    intervals = []
    contrasts = [
        ("hybrid", "direct", ["market_profit", "spike_fill_pct", "post_surge_holding_cost",
                              "holding_cost", "terminal_units", "units_sold"]),
        ("hybrid", "target", ["market_profit", "spike_fill_pct"]),
        ("statistical", "hybrid", ["market_profit", "spike_fill_pct", "mae"]),
        ("statistical", "full_supply", ["market_profit", "spike_fill_pct", "spike_lost_units"]),
    ]
    for a, b, fields in contrasts:
        for field in fields:
            intervals.append(paired(f"{names[a]} minus {names[b]}", field, changes(a, b, field)))
    tests = []
    for a, b in [("hybrid", "direct"), ("statistical", "hybrid")]:
        wins, losses, p = sign_test(changes(a, b, "market_profit"))
        tests.append(dict(comparison=f"{names[a]} minus {names[b]}", wins=wins, losses=losses,
                          ties=len(SEEDS)-wins-losses, two_sided_p=p))
    save(out / "details/sign_tests.csv", tests)
    return intervals
