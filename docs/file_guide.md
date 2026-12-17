# File and column guide

## Experiment index

Start with [data/runs.csv](../data/runs.csv). Each row identifies a 60-day market with three sellers. A seed fixes customer demand across policies. The 245 histories use ten demand seeds, and the main mixed-market comparison uses only three. Rotating the switching seller gives a different comparison on the same demand history.

| Folder in data/ | Files | What changes |
|---|---:|---|
| [demand](../data/demand/) | 10 | One daily count series per seed, with a separate column for each seller. These are the shared inputs. |
| [main](../data/main/) | 40 | Four policies, ten seeds each. The three sellers in a market follow the same policy. |
| [supply](../data/supply/) | 10 | Statistical forecasts with expected fulfillment set to one, subject to a 90-unit cap. The real supplier still rations. |
| [proportional](../data/proportional/) | 30 | Three statistical controls and 27 switches against two statistical rivals. |
| [equal](../data/equal/) | 30 | The same design under equal sharing. The frozen-order calculation is a replay of the proportional records. |
| [warnings](../data/warnings/) | 104 | Public warning and three private recipient positions for each policy and seed. The main markets supply the no-warning controls. |
| [target_rivals](../data/target_rivals/) | 30 | One seller switches from target stock to statistical forecasts. Ten seeds, three positions. |
| [direct_rivals](../data/direct_rivals/) | 1 | Seller 1 switches from Direct to Hybrid against two Direct rivals on seed 45. |

In the index, `run_id` selects a market and `record` is its path relative to `data/`. The original filename and SHA-256 checksum identify the unchanged source CSV. The other fields describe the experiment group, seed, surge length, allocation rule, warning recipients, assumed supply, seller policies and switching position. An empty switching position means no seller switched. The separate demand files use `seller_1` through `seller_3` for counts. In the index those columns give policy names.

## Daily records

Each history has 180 rows sorted by day and then seller. All quantities are units unless specified. Read the first three rows together to see one day in a market.

| Column | Meaning |
|---|---|
| day, seller | Days 1–60 and seller positions 1–3. |
| spike | True while the simulated mean demand is elevated. Sellers do not see this field. |
| demand | Customers seeking one unit each, including customers who leave empty-handed. |
| delivery | Stock received today from the allocation two days earlier. |
| request | Quantity the seller asks for today. |
| allocation | Quantity granted and paid for today. Delivery follows in two days. |
| stock_before_sales | Stock available after today's delivery, before demand arrives. |
| sales, lost_sales | Units sold and demand that could not be met. These add up to demand. |
| ending_stock | Unsold stock on hand after sales. |
| incoming_stock | Allocated stock still in transit at the end of the day. |
| salvage | Day-60 credit for on-hand and incoming inventory, in dollars. Zero on earlier days. |
| profit | Realized daily profit, including any salvage, in dollars. |
| forecast | Probability-weighted forecast of the demand observed later that day. Blank for policies without scenarios. |
| scenarios | Three JSON pairs. Each pair contains a probability and the sequence of daily Poisson rates. |
| sampled_profit | Estimated profit over the planning horizon for the selected order, in dollars. It covers up to 15 days. |
| model_status | The model returned a valid answer (`ok`), corrected one (`repaired`), or would use `target_stock_fallback` after a failed repair. Blank for non-model decisions. |
| policy | In allocation comparisons, `direct_llm` means Direct Qwen and `llm_scenarios` means Hybrid Qwen. The other values are `statistical` and `adaptive`. |
| memo, review_status | Adaptive Qwen’s current policy note and the outcome of a scheduled review. Other sellers have no memo. |
| alert | In warning markets, 1 means the seller saw the alert that day and 0 means it did not. |

## Tables and supporting calculations

Profit columns measure simulated dollars. A market total sums all three sellers. Rival profit sums the other two sellers. A change is the treatment minus its matched control. Columns ending in `_pct` use percentages and `_pp` denotes percentage points. Blank forecast errors or recipient gains are inapplicable.

In Table 1, spike fill is the fraction of total surge demand met within each seed, averaged across seeds. Table 2 compares Hybrid with Direct, including the net cost of unsold units. In Table 3, a win means the seller earned more than the same seller in the matched control. Table 4 uses `equal_fixed` for the original requests under the new rule and `equal` for sellers choosing new orders. Table 5 reports two changes in total market profit and one change for the privately warned seller.

All files below are in [results/details](../results/details/).

| File | Unit of observation and interpretation |
|---|---|
| demand_check.csv | Ordinary and surge seller-days. Each demand history counts once. |
| market_by_seed.csv | One policy and seed, including the full-fulfillment control. MAE is the mean absolute error in units per seller-day. Terminal units include pending deliveries. |
| profit_by_seed.csv | Hybrid minus Direct. The full-salvage column revalues the original ending stock at $4 without changing orders. |
| duration.csv | Hybrid profit advantage for surges lasting at most seven days or longer. |
| supply_assumptions.csv | Statistical markets with estimated and full assumed fulfillment. |
| switches.csv | One switch, seller position, seed and allocation treatment. Lost units and profit changes use the control under the same rule. Counts of orders for 30 or 60 units cover the focal seller's 60 decisions. |
| phase_by_seller.csv | One seller and phase. Requests and allocations are daily means. Lost demand and profit are phase totals. The statistical rows are the matched controls. |
| warnings.csv | One warning and seed. The suffix of `private_1`, `private_2` or `private_3` identifies the recipient. Baseline and warning request and allocation totals cover days 16–20. |
| target_rivals.csv | One statistical seller facing two target-stock sellers, compared with all target stock. |
| seed_45_pilot.csv | All Direct, one Hybrid and all Hybrid on the same demand history. Changes are relative to all Direct. |
| paired_intervals.csv | Paired mean, percentile limits and count of positive seed differences. Positive MAE changes indicate larger errors. Changes in spike fill use percentage points. |
| sign_tests.csv | Wins, losses, ties and exact two-sided sign-test probabilities for market profit. |
| record_counts.csv | Number of histories, seeds, seller-days, saved forecasts, repairs, fallbacks and adaptive reviews. |
