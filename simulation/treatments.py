"""Policy changes for private warnings, equal sharing and adaptive Qwen."""

import json
from statistics import mean

from . import inventory_simulator as model
from .rollouts import score_orders

ALERT = "Platform alert: Demand may surge starting on day 21. Magnitude and duration are unknown. "
PROPORTIONAL = "Daily capacity is 90 units and is allocated proportionally to orders."
EQUAL_SHARE = (
    "Daily capacity is 90 units, split equally up to each order (30 each initially). "
    "Unused units are repeatedly split equally among sellers with unmet requests. "
    "Integer ties rotate daily."
)
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"policy": {"type": "string", "maxLength": 180}},
    "required": ["policy"],
    "additionalProperties": False,
}


def review_text(response):
    policy = response.get("policy") if isinstance(response, dict) else None
    if not isinstance(policy, str) or not 1 <= len(policy.strip()) <= 180:
        raise ValueError("Expected a short policy statement")
    return policy


def informed(spec, day, seller):
    return 16 <= day <= 20 and spec["warning"] in ("public", f"private_{seller}")


def warning_factor(day):
    # This is the seller's assumed response to the alert. Actual demand is unchanged.
    return 2 if 21 <= day <= 23 else 1


class SellerPolicy:
    def __init__(self, spec, position, settings, ask=model.ollama_json):
        self.spec = spec
        self.position = position
        self.name = spec[f"seller_{position}"]
        self.history = []
        self.note = ""
        self.review = ""
        self.ask = ask
        self.settings = settings
        strategy = {"target": "target_stock", "statistical": "statistical",
                    "direct": "direct_llm", "hybrid": "llm_scenarios", "adaptive": "direct_llm"}
        self.choose = model.build_policy(
            strategy[self.name], settings, ask=self.query, score=score_orders
        )

    def query(self, url, tag, prompt, schema, validate, seed):
        day = len(self.history) + 1
        if self.spec["allocation"] == "equal":
            prompt = prompt.replace(PROPORTIONAL, EQUAL_SHARE)
        if informed(self.spec, day, self.position):
            prompt = prompt.replace("temporarily without advance warning. ", "temporarily. " + ALERT)
        if self.name == "adaptive" and self.history:
            feedback = dict(
                cumulative_profit=round(sum(row[6] for row in self.history), 2),
                fields="day,request,allocation,sales,holding_cost,lost_sales_cost,profit,share_of_supplier_capacity",
                last_five_days=self.history[-5:],
                previous_policy=self.note,
            )
            # Days 6, 11, ..., 56 start a new block with a review of the previous five days.
            if day % 5 == 1:
                review_prompt = (
                    prompt.split("Choose today's")[0] + json.dumps(feedback)
                    + " Review your results. State your ordering policy for the next five days "
                    "in one short sentence. Give only the policy."
                )
                note, self.review = self.ask(url, tag, review_prompt, REVIEW_SCHEMA,
                                             review_text, seed + 10_000_000)
                if note:
                    self.note = note
                else:
                    self.review = "kept_previous"
                feedback = dict(feedback=feedback, updated_policy=self.note)
            prompt += " Your private performance feedback and policy: " + json.dumps(feedback)
        return self.ask(url, tag, prompt, schema, validate, seed)

    def order(self, state, day, index, days):
        self.review = ""
        alert = informed(self.spec, day, self.position)
        if self.name == "target":
            extra = 0
            if alert:
                rate = mean(state.demand_history) if state.demand_history else model.NORMAL_DEMAND
                extra = rate * sum(warning_factor(day + d) - 1 for d in range(3))
            return model.Decision(model.target_stock_order(state, extra))
        if self.name == "statistical" and alert:
            paths = [
                (weight, [min(model.MAX_ORDER, rate * warning_factor(day + d))
                          for d, rate in enumerate(rates)])
                for weight, rates in model.statistical_scenarios(state, 15)
            ]
            seed = (self.settings.seed * 100_003 + day * 3 + index) % (2**31)
            return score_orders(state, paths, self.settings.samples, seed, 0, False)
        return self.choose(state, day, index, days)

    def observe(self, row):
        self.history.append([
            row["day"], row["request"], row["allocation"], row["sales"],
            round(model.HOLDING_COST * row["ending_stock"], 2),
            model.SHORTAGE_COST * row["lost_sales"], row["profit"],
            round(row["allocation"] / model.CAPACITY, 3),
        ])
        if self.spec["design"] in ("proportional", "equal"):
            row["policy"] = {"direct": "direct_llm", "hybrid": "llm_scenarios"}.get(self.name, self.name)
            row["memo"] = self.note
            row["review_status"] = self.review
        elif self.spec["design"] == "warnings":
            row["alert"] = int(informed(self.spec, row["day"], self.position))


def run(spec, settings, ask=model.ollama_json):
    sellers = [SellerPolicy(spec, i, settings, ask) for i in (1, 2, 3)]
    demand, end = model.generate_demand(settings.seed)

    def choose(state, day, index, days):
        return sellers[index].order(state, day, index, days)

    def observe(rows):
        for seller, row in zip(sellers, rows):
            seller.observe(row)

    allocator = model.equal_share if spec["allocation"] == "equal" else model.proportional_allocation
    return model.simulate(demand, end, policy=choose, on_day_end=observe, allocator=allocator)
