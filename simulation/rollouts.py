"""Score the same paths as inventory_simulator.evaluate_orders, in batches."""

from math import ceil
from statistics import mean

import numpy as np

from . import inventory_simulator as market


def weighted_sum(values):
    # Keep the summation order used by the scalar implementation when orders tie.
    result = 0.0
    for value in values:
        result += value
    return result


def score_orders(seller, scenarios, samples, seed, buffer, terminal,
                 risk_weight=0, assume_full_fulfillment=False):
    if buffer or risk_weight or assume_full_fulfillment or market.LEAD_TIME != 2:
        return market.evaluate_orders(
            seller, scenarios, samples, seed, buffer, terminal,
            risk_weight, assume_full_fulfillment,
        )

    paths = market.shared_poisson_paths(scenarios, samples, seed)
    requests = sum(q for q, _ in seller.fulfillment_history)
    supplied = sum(a for _, a in seller.fulfillment_history)
    rate = supplied / requests if requests else 1.0
    fractions = np.clip([rate - 0.15, rate, rate + 0.15], 0, 1)[None, None, :, None]

    # Array axes are candidate order, demand scenario, fulfillment case and sample.
    grid = np.arange(0, market.MAX_ORDER + 1, 10)
    orders = grid[:, None, None, None]
    history = list(seller.demand_history)
    stock = seller.stock
    pending = seller.incoming[0]
    profit = 0.0

    for day, counts in enumerate(np.asarray(paths).transpose(2, 0, 1)):
        if day:
            stock = stock + arrival
            targets = [
                [ceil(3 * mean((history + path[:day])[-7:])) for path in group]
                for group in paths
            ]
            target = np.array(targets)[None, :, None, :]
            orders = np.clip(target - stock - pending, 0, market.MAX_ORDER)
        arrival = pending
        pending = np.minimum(market.CAPACITY, np.floor(orders * fractions)).astype(int)
        demand = counts[None, :, None, :]
        sales = np.minimum(stock, demand)
        stock = stock - sales
        profit = profit + (market.PRICE * sales - market.UNIT_COST * pending)
        profit = profit - (market.HOLDING_COST * stock + market.SHORTAGE_COST * (demand - sales))

    if terminal:
        profit += market.SALVAGE_VALUE * (stock + arrival + pending)

    estimates = []
    for candidate in profit.tolist():
        estimate = 0.0
        for (probability, _), outcomes in zip(scenarios, candidate):
            by_case = zip((0.25, 0.50, 0.25), outcomes)
            estimate += probability * weighted_sum(w * mean(values) for w, values in by_case)
        estimates.append(estimate)
    best = max(range(len(grid)), key=estimates.__getitem__)
    forecast = sum(weight * rates[0] for weight, rates in scenarios)
    return market.Decision(int(grid[best]), forecast, scenarios, estimates[best])
