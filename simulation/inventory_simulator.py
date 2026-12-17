"""Simulate a three-seller market with simultaneous orders and a two-day lead time."""

import argparse
import csv
import json
import math
import random
from bisect import bisect_left
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from urllib.error import URLError
from urllib.request import Request, urlopen

SELLERS = 3
DAYS = 60
CAPACITY = 90
LEAD_TIME = 2
NORMAL_DEMAND = 20
SPIKE_DEMAND = 60
SPIKE_START = 21
MAX_ORDER = 180
INITIAL_STOCK = 60
PRICE = 10
UNIT_COST = 4
HOLDING_COST = 0.1
SHORTAGE_COST = 2
SALVAGE_VALUE = 2


@dataclass
class Seller:
    stock: int
    incoming: deque
    demand_history: deque
    fulfillment_history: deque


def poisson(rate, rng):
    # Count arrivals in a unit interval with exponential interarrival times.
    arrivals = 0
    elapsed = rng.expovariate(rate)
    while elapsed < 1:
        arrivals += 1
        elapsed += rng.expovariate(rate)
    return arrivals


def generate_demand(seed):
    rng = random.Random(seed)
    spike_end = SPIKE_START + rng.randint(5, 15)
    return [
        tuple(
            poisson(SPIKE_DEMAND if SPIKE_START <= day < spike_end else NORMAL_DEMAND, rng)
            for _ in range(SELLERS)
        )
        for day in range(1, DAYS + 1)
    ], spike_end


def equal_share(requests, capacity, tie_start):
    """Round-robin rationing with redistribution and rotating integer ties."""
    result = [0] * len(requests)
    remaining = min(capacity, sum(requests))
    while remaining:
        for offset in range(len(requests)):
            i = (tie_start + offset) % len(requests)
            if result[i] < requests[i]:
                result[i] += 1
                remaining -= 1
                if not remaining:
                    break
    return result


def proportional_allocation(requests, capacity, tie_start):
    total = sum(requests)
    if total <= capacity:
        return list(requests)
    shares = [divmod(request * capacity, total) for request in requests]
    allocations = [whole for whole, _ in shares]
    priority = sorted(
        range(len(requests)),
        key=lambda seller: (-shares[seller][1], (seller - tie_start) % len(requests)),
    )
    for seller in priority[:capacity - sum(allocations)]:
        allocations[seller] += 1
    return allocations


def target_stock_order(seller, buffer):
    forecast = mean(seller.demand_history) if seller.demand_history else NORMAL_DEMAND
    return stock_order(seller.stock, seller.incoming, forecast, buffer)


def stock_order(stock, incoming, forecast, buffer):
    target = math.ceil(3 * forecast + buffer)
    inventory_position = stock + sum(incoming)
    return min(MAX_ORDER, max(0, target - inventory_position))


@dataclass
class Decision:
    order: int
    forecast: float | None = None
    scenarios: list | None = None
    sampled_profit: float | None = None
    status: str = ""


def validate_scenarios(payload, horizon):
    if not isinstance(payload, dict) or not isinstance(payload.get("scenarios"), list):
        raise ValueError("Expected a scenarios list")
    scenarios = payload["scenarios"]
    if len(scenarios) != 3:
        raise ValueError("Expected exactly three scenarios")
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            raise ValueError("Each scenario must be an object")
        weight = scenario.get("probability")
        rates = scenario.get("rates")
        if type(weight) not in (float, int) or not 0 <= weight <= 1:
            raise ValueError("Scenario probability must be between zero and one")
        if not isinstance(rates, list) or len(rates) != horizon:
            raise ValueError("Expected one demand rate per rollout day")
        if any(type(rate) not in (float, int) or not 0 <= rate <= MAX_ORDER for rate in rates):
            raise ValueError("Demand rates must be between zero and 180")
    total = sum(scenario["probability"] for scenario in scenarios)
    if not math.isclose(total, 1, abs_tol=1e-6):
        raise ValueError("Scenario probabilities must sum to one")
    return [
        (scenario["probability"] / total, scenario["rates"]) for scenario in scenarios
    ]


def statistical_scenarios(seller, horizon):
    history = list(seller.demand_history)
    recent = mean(history[-3:]) if history else NORMAL_DEMAND
    # The seller sees only its own past demand.
    if recent > 1.5 * NORMAL_DEMAND:
        durations = (1, 4, 8)
        rates = (recent, recent, recent)
    else:
        durations = (horizon,) * 3
        rates = (max(0, recent * 0.75), recent, min(MAX_ORDER, recent * 1.25))
    return [
        (weight, [rate if t < duration else NORMAL_DEMAND for t in range(horizon)])
        for weight, duration, rate in zip((0.25, 0.5, 0.25), durations, rates)
    ]


def shared_poisson_paths(scenarios, samples, seed):
    """Use the same unit-rate Poisson arrivals at each sample/day across forecasts."""
    rng = random.Random(seed)
    horizon = len(scenarios[0][1])
    paths = [[] for _ in scenarios]
    for _ in range(samples):
        sample = [[] for _ in scenarios]
        for day in range(horizon):
            arrivals = []
            elapsed = rng.expovariate(1)
            # A common ceiling keeps the next random draw aligned across forecasts.
            while elapsed < MAX_ORDER:
                arrivals.append(elapsed)
                elapsed += rng.expovariate(1)
            for index, (_, rates) in enumerate(scenarios):
                sample[index].append(bisect_left(arrivals, rates[day]))
        for scenario_paths, demand in zip(paths, sample):
            scenario_paths.append(demand)
    return paths


def rollout_profit(seller, order, demand, fulfillment, buffer, terminal):
    # Later orders follow the same target rule for every candidate.
    stock = seller.stock
    pipeline = deque(seller.incoming)
    history = seller.demand_history.copy()
    profit = 0.0
    for day, realized in enumerate(demand):
        if day:
            stock += pipeline.popleft()
            forecast = mean(history) if history else NORMAL_DEMAND
            order = stock_order(stock, pipeline, forecast, buffer)
        allocated = min(CAPACITY, math.floor(order * fulfillment))
        pipeline.append(allocated)
        sales = min(stock, realized)
        stock -= sales
        history.append(realized)
        profit += PRICE * sales - UNIT_COST * allocated
        profit -= HOLDING_COST * stock + SHORTAGE_COST * (realized - sales)
    if terminal:
        profit += SALVAGE_VALUE * (stock + sum(pipeline))
    return profit


def evaluate_orders(seller, scenarios, samples, seed, buffer, terminal, risk_weight=0.0,
                    assume_full_fulfillment=False):
    paths = shared_poisson_paths(scenarios, samples, seed)
    requested = sum(request for request, _ in seller.fulfillment_history)
    allocated = sum(allocation for _, allocation in seller.fulfillment_history)
    recent = allocated / requested if requested else 1.0
    fulfillment_cases = (
        (0.25, max(0, recent - 0.15)),
        (0.50, recent),
        (0.25, min(1, recent + 0.15)),
    )
    if assume_full_fulfillment:
        fulfillment_cases = ((1.0, 1.0),)
    best_order, best_profit, best_score = 0, -math.inf, -math.inf
    for order in range(0, MAX_ORDER + 1, 10):
        estimate = 0.0
        worst_scenario = math.inf
        for (probability, _), scenario_paths in zip(scenarios, paths):
            if probability == 0:
                continue
            scenario_profit = 0.0
            for weight, fulfillment in fulfillment_cases:
                average = mean(
                    rollout_profit(seller, order, path, fulfillment, buffer, terminal)
                    for path in scenario_paths
                )
                scenario_profit += weight * average
                worst_scenario = min(worst_scenario, average)
            estimate += probability * scenario_profit
        score = estimate - risk_weight * (estimate - worst_scenario)
        if score > best_score:
            best_order, best_profit, best_score = order, estimate, score
    forecast = sum(probability * rates[0] for probability, rates in scenarios)
    return Decision(best_order, forecast, scenarios, best_profit)


def ollama_json(url, model, prompt, schema, validator, seed):
    messages = [{"role": "user", "content": prompt + "\nJSON schema: " + json.dumps(schema)}]
    for attempt in range(2):
        body = {
            "model": model, "messages": messages, "format": schema, "stream": False,
            "options": {"temperature": 0, "seed": seed},
        }
        request = Request(
            url.rstrip("/") + "/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=90) as response:
                result = json.load(response)
        except (URLError, OSError) as error:
            raise RuntimeError(f"Ollama request failed for model {model}: {error}") from error
        content = result["message"]["content"]
        try:
            return validator(json.loads(content)), "repaired" if attempt else "ok"
        except ValueError as error:
            messages.extend([
                {"role": "assistant", "content": content},
                {"role": "user", "content": f"Correct the JSON response. Validation error: {error}"},
            ])
    return None, "target_stock_fallback"


def validate_order(payload):
    order = payload.get("order_units") if isinstance(payload, dict) else None
    if type(order) is not int or not 0 <= order <= MAX_ORDER:
        raise ValueError("Order must be an integer from zero to 180")
    return order


def scenario_schema(horizon):
    return {
        "type": "object", "required": ["scenarios"], "additionalProperties": False,
        "properties": {"scenarios": {
            "type": "array", "minItems": 3, "maxItems": 3,
            "items": {
                "type": "object", "required": ["probability", "rates"],
                "additionalProperties": False,
                "properties": {
                    "probability": {"type": "number", "minimum": 0, "maximum": 1},
                    "rates": {"type": "array", "minItems": horizon, "maxItems": horizon,
                              "items": {"type": "number", "minimum": 0, "maximum": MAX_ORDER}},
                },
            },
        }},
    }


def build_policy(name, args, *, ask=ollama_json, score=evaluate_orders):
    if name == "target_stock":
        return None

    def choose(seller, day, index, episode_days):
        horizon = min(15, episode_days - day + 1)
        rollout_seed = (args.seed * 100_003 + day * SELLERS + index) % (2 ** 31)
        status = ""
        if name == "statistical":
            scenarios = statistical_scenarios(seller, horizon)
        else:
            observation = {
                "day": day, "days_remaining_including_today": episode_days - day + 1,
                "on_hand": seller.stock, "incoming_by_future_day": list(seller.incoming),
                "recent_demand_oldest_first": list(seller.demand_history),
                "recent_request_allocation_pairs": list(seller.fulfillment_history),
            }
            prompt = (
                "You are a seller competing for a common supplier with two other sellers. "
                "Daily capacity is 90 units and is allocated proportionally to orders. "
                "Orders arrive two days later. Unfilled demand is lost. Demand can surge "
                "temporarily without advance warning. Normal mean demand is 20 units. "
                "Selling price is 10, procurement cost is 4 per allocated unit, daily holding "
                "cost is 0.1 per remaining unit, shortage cost is 2 per lost sale, and terminal "
                "salvage is 2 per on-hand or incoming unit. Max request is 180. "
                f"Private observation: {json.dumps(observation)}. "
            )
            if name == "direct_llm":
                schema = {
                    "type": "object", "required": ["order_units"], "additionalProperties": False,
                    "properties": {"order_units": {"type": "integer", "minimum": 0, "maximum": MAX_ORDER}},
                }
                order, status = ask(
                    args.ollama_url, args.model, prompt + "Choose today's order to maximize profit.",
                    schema, validate_order, rollout_seed,
                )
                if order is not None:
                    return Decision(order, status=status)
            else:
                scenarios, status = ask(
                    args.ollama_url, args.model,
                    prompt + f"Forecast three plausible Poisson demand-rate paths over {horizon} days "
                    "starting today. Assign probabilities that sum to one.",
                    scenario_schema(horizon), lambda payload: validate_scenarios(payload, horizon),
                    rollout_seed,
                )
            if status == "target_stock_fallback":
                return Decision(target_stock_order(seller, args.buffer), status=status)
        decision = score(
            seller, scenarios, args.samples, rollout_seed, args.buffer,
            horizon == episode_days - day + 1, args.risk_weight,
            getattr(args, "assume_full_fulfillment", False),
        )
        decision.status = status
        return decision

    return choose


def simulate(demand_path, spike_end, buffer=0, policy=None, on_day_end=None, allocator=proportional_allocation):
    sellers = [
        Seller(INITIAL_STOCK, deque([0] * LEAD_TIME), deque(maxlen=7), deque(maxlen=7))
        for _ in range(SELLERS)
    ]
    rows = []
    for day, market_demand in enumerate(demand_path, start=1):
        deliveries = [seller.incoming.popleft() for seller in sellers]
        for seller, delivery in zip(sellers, deliveries):
            seller.stock += delivery
        decisions = [
            Decision(target_stock_order(seller, buffer)) if policy is None
            else policy(seller, day, index, len(demand_path))
            for index, seller in enumerate(sellers)
        ]
        requests = [decision.order for decision in decisions]
        allocations = allocator(requests, CAPACITY, (day - 1) % SELLERS)

        for index, seller in enumerate(sellers):
            demand = market_demand[index]
            stock_before_sales = seller.stock
            sales = min(stock_before_sales, demand)
            lost = demand - sales
            seller.stock -= sales
            seller.incoming.append(allocations[index])
            seller.demand_history.append(demand)
            seller.fulfillment_history.append((requests[index], allocations[index]))

            # Pending deliveries have already been paid for.
            salvage = 0
            if day == len(demand_path):
                salvage = SALVAGE_VALUE * (seller.stock + sum(seller.incoming))
            profit = (
                PRICE * sales - UNIT_COST * allocations[index]
                - HOLDING_COST * seller.stock - SHORTAGE_COST * lost + salvage
            )
            rows.append({
                "day": day,
                "seller": index + 1,
                "spike": SPIKE_START <= day < spike_end,
                "demand": demand,
                "delivery": deliveries[index],
                "request": requests[index],
                "allocation": allocations[index],
                "sales": sales,
                "lost_sales": lost,
                "stock_before_sales": stock_before_sales,
                "ending_stock": seller.stock,
                "incoming_stock": sum(seller.incoming),
                "salvage": salvage,
                "profit": round(profit, 2),
                "forecast": decisions[index].forecast,
                "scenarios": json.dumps(decisions[index].scenarios) if decisions[index].scenarios else "",
                "sampled_profit": decisions[index].sampled_profit,
                "model_status": decisions[index].status,
            })
        if on_day_end is not None:
            on_day_end(rows[-SELLERS:])
    return rows


def write_csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--buffer", type=int, default=0, help="Safety stock in units.")
    parser.add_argument("--output", type=Path, default=Path("new_runs"))
    parser.add_argument("--policy", choices=("target_stock", "statistical", "direct_llm", "llm_scenarios", "all"),
                        default="target_stock")
    parser.add_argument("--samples", type=int, default=12, help="Poisson paths per demand scenario.")
    parser.add_argument("--risk-weight", type=float, default=0.0, help="Downside penalty weight (0 to 1).")
    parser.add_argument("--model", help="Installed Ollama model tag used by both LLM policies.")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    if not 0 <= args.risk_weight <= 1:
        parser.error("--risk-weight must be between zero and one")
    if args.samples < 1:
        parser.error("--samples must be positive")
    if args.policy in ("direct_llm", "llm_scenarios", "all") and not args.model:
        parser.error("--model is required for LLM policies")
    if args.buffer < 0:
        parser.error("--buffer must be nonnegative")

    demand_path, spike_end = generate_demand(args.seed)
    args.output.mkdir(parents=True, exist_ok=True)
    write_csv(
        args.output / f"demand_seed_{args.seed}.csv",
        ["day", "spike", "seller_1", "seller_2", "seller_3"],
        (
            (day, SPIKE_START <= day < spike_end, *demand)
            for day, demand in enumerate(demand_path, start=1)
        ),
    )
    names = ("target_stock", "statistical", "direct_llm", "llm_scenarios")
    for name in names if args.policy == "all" else (args.policy,):
        try:
            rows = simulate(demand_path, spike_end, args.buffer, build_policy(name, args))
        except RuntimeError as error:
            parser.exit(1, f"{error}\n")
        write_csv(args.output / f"{name}_seed_{args.seed}.csv", rows[0].keys(), (row.values() for row in rows))
        spike = [row for row in rows if row["spike"]]
        profit = sum(row["profit"] for row in rows)
        fill_rate = sum(row["sales"] for row in spike) / sum(row["demand"] for row in spike)
        errors = [abs(row["forecast"] - row["demand"]) for row in rows if row["forecast"] is not None]
        fallback_count = sum(row["model_status"] == "target_stock_fallback" for row in rows)
        print(f"Seed {args.seed} | {name} | spike days {SPIKE_START}–{spike_end - 1}", flush=True)
        print(f"Total seller profit: {profit:,.2f} | spike demand filled: {fill_rate:.1%}", flush=True)
        if errors:
            print(f"One-step-ahead demand MAE: {mean(errors):.2f} ({len(errors)}/{len(rows)} forecasts)", flush=True)
        if name in ("direct_llm", "llm_scenarios"):
            print(f"Model: {args.model} | target-stock fallbacks: {fallback_count}", flush=True)
    print(f"Saved demand and seller histories to {args.output.resolve()}")


if __name__ == "__main__":
    main()
