"""Tables 3–5 and the two switching experiments in section 7."""

from statistics import mean

from simulation import inventory_simulator as market
from .markets import metrics, paired, total
from .records import LABELS, MIXED_SEEDS, SEEDS, SWITCHES, require, save


def profit_change(test, base, seller):
    same_position = slice(seller-1, None, 3)
    own = total(test[same_position], "profit") - total(base[same_position], "profit")
    joint = total(test, "profit") - total(base, "profit")
    return dict(seller_change=round(own, 2), rivals_change=round(joint-own, 2),
                market_change=round(joint, 2))


def fixed_orders(rows, seed):
    demand, end = market.generate_demand(seed)

    def order(state, day, i, days):
        return market.Decision(int(rows[3*(day-1)+i]["request"]))

    return market.simulate(demand, end, policy=order, allocator=market.equal_share)


def phases(rows, policy, seed, seller):
    last = max(int(row["day"]) for row in rows if row["spike"] == "True")
    for phase, start, end in [("Before", 0, 20), ("During", 20, last), ("After", last, 60)]:
        market_rows = rows[3*start:3*end]
        own = market_rows[seller-1::3]
        units = total(own, "allocation")
        yield dict(policy=policy, seed=seed, seller=seller, phase=phase,
                   daily_requests=total(own, "request") / len(own), daily_allocations=units / len(own),
                   allocation_share_pct=100 * units / total(market_rows, "allocation"),
                   lost_units=total(own, "lost_sales"), profit=total(own, "profit"))


def seed_means(rows, field):
    seeds = sorted(set(r["seed"] for r in rows))
    return [mean(row[field] for row in rows if row["seed"] == s) for s in seeds]


def table_value(rows, field):
    return f"{mean(seed_means(rows, field)):.2f}"


def switches(cases, out):
    comparisons, series = [], []
    for s in MIXED_SEEDS:
        base = cases[f"proportional_{s}_control"]
        equal_base = cases[f"equal_{s}_control"]
        frozen_base = fixed_orders(base, s)
        original = cases[f"main_statistical_{s}"]
        for field in ("request", "allocation", "profit", "sales", "ending_stock"):
            require(all(x[field] == y[field] for x, y in zip(base, original)),
                    f"Statistical control {field}, seed {s}")
        for seller in (1, 2, 3):
            series.extend(phases(base, "statistical", s, seller))
            for policy in SWITCHES:
                key = f"{s}_{policy}_seller_{seller}"
                prop = cases["proportional_" + key]
                equal = cases["equal_" + key]
                series.extend(phases(prop, policy, s, seller))
                for rule, test, reference in [
                    ("proportional", prop, base), ("equal_fixed", fixed_orders(prop, s), frozen_base),
                    ("equal", equal, equal_base),
                ]:
                    own = test[seller-1::3]
                    comparisons.append(dict(
                        policy=policy, seed=s, seller=seller, rule=rule,
                        control_profit=total(reference[seller-1::3], "profit"),
                        seller_profit=total(own, "profit"),
                        lost_units_change=total(own, "lost_sales") - total(reference[seller-1::3], "lost_sales"),
                        orders_of_60=sum(int(r["request"]) == 60 for r in own),
                        orders_of_30=sum(int(r["request"]) == 30 for r in own),
                        **profit_change(test, reference, seller),
                    ))
    save(out / "details/switches.csv", comparisons)
    save(out / "details/phase_by_seller.csv", series)
    table3, table4, intervals = [], [], []
    for policy in SWITCHES:
        groups = {rule: [r for r in comparisons if r["policy"] == policy and r["rule"] == rule]
                  for rule in ("proportional", "equal_fixed", "equal")}
        prop = groups["proportional"]
        table3.append(dict(switch_to=LABELS[policy], seller_change=table_value(prop, "seller_change"),
                           rivals_change=table_value(prop, "rivals_change"),
                           market_change=table_value(prop, "market_change"),
                           seller_wins=sum(r["seller_change"] > 0 for r in prop), rotations=len(prop)))
        table4.append(dict(switch_to=LABELS[policy],
                           **{rule: table_value(rows, "seller_change") for rule, rows in groups.items()}))
        for rule in ("proportional", "equal"):
            intervals.append(paired(f"{LABELS[policy]} switch under {rule}", "seller_profit",
                                    seed_means(groups[rule], "seller_change")))
    save(out / "table_3_seller_switches.csv", table3)
    save(out / "table_4_allocation_rules.csv", table4)
    graph = []
    for name in ("statistical", "hybrid", "direct", "adaptive"):
        for phase in ("Before", "During", "After"):
            group = [r for r in series if r["phase"] == phase and r["policy"] == name]
            graph.append(dict(policy=LABELS[name], phase=phase,
                              **{field: mean(seed_means(group, field)) for field in
                                 ("daily_requests", "daily_allocations", "lost_units", "allocation_share_pct")}))
    save(out / "figure_1_data.csv", graph)
    return intervals, graph


def warnings(cases, out):
    changes, summary = [], []
    for name in ("target", "statistical", "direct", "hybrid"):
        seeds = SEEDS if name in ("statistical", "target") else MIXED_SEEDS
        groups = {"public": [], "private": []}
        for seed in seeds:
            base = cases[f"main_{name}_{seed}"]
            for seller in range(4):
                who = f"private_{seller}" if seller else "public"
                test = cases[f"warning_{name}_{seed}_{who}"]
                require(all(r["request"] == b["request"] for r, b in zip(test[:45], base[:45])),
                        f"Orders diverged before the warning for {name}, seed {seed}")
                joint = total(test, "profit") - total(base, "profit")
                gains = profit_change(test, base, seller) if seller else {}
                row = dict(
                    policy=name, seed=seed, warning=who, market_change=round(joint, 2),
                    recipient_change=gains.get("seller_change", ""), rivals_change=gains.get("rivals_change", ""),
                    fill_change_pp=metrics(test)["spike_fill_pct"] - metrics(base)["spike_fill_pct"],
                    baseline_requests=total(base[45:60], "request"), warning_requests=total(test[45:60], "request"),
                    baseline_allocations=total(base[45:60], "allocation"),
                    warning_allocations=total(test[45:60], "allocation"),
                )
                changes.append(row)
                groups["private" if seller else "public"].append(row)
        summary.append(dict(
            policy=LABELS[name], seeds=len(seeds),
            public_market_change=table_value(groups["public"], "market_change"),
            private_market_change=table_value(groups["private"], "market_change"),
            private_recipient_change=table_value(groups["private"], "recipient_change"),
        ))
    save(out / "details/warnings.csv", changes)
    save(out / "table_5_warnings.csv", summary)


def pilot_and_target(cases, out):
    tests = []
    for seed in SEEDS:
        for seller in (1, 2, 3):
            test = cases[f"target_rivals_{seed}_seller_{seller}"]
            tests.append(dict(seed=seed, seller=seller,
                              **profit_change(test, cases[f"main_target_{seed}"], seller)))
    save(out / "details/target_rivals.csv", tests)

    pilot = []
    base = cases["main_direct_45"]
    for run in ("main_direct_45", "direct_rivals_45_seller_1", "main_hybrid_45"):
        rows = cases[run]
        pilot.append(dict(run_id=run, seller_1_profit=total(rows[::3], "profit"),
                          market_profit=total(rows, "profit"), **profit_change(rows, base, 1)))
    save(out / "details/seed_45_pilot.csv", pilot)
