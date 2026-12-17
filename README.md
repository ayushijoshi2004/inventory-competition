# Inventory Competition Under Demand Shocks

Three sellers share a supplier that can allocate 90 units per day. The experiment asks whether a seller benefits from having Qwen forecast demand while a numerical evaluator chooses the order. Separate experiments change the seller’s rivals, the allocation rule and who receives advance warning.

The [simulator](simulation/inventory_simulator.py) generates demand and tracks inventory. The [analysis script](reproduce.py) rebuilds the tables and chart from the recorded decisions without running a language model.

## Reading the results

The tables summarize 245 simulated markets. Each seed gives the competing policies the same customer demand. Profit is in simulated dollars over 60 days. A positive change means the first policy or treatment earned more than its comparison.

| Report | Question | File |
|---|---|---|
| Page 4, Table 1 | How did the four policies compare? | [Market outcomes](results/table_1_market_outcomes.csv) |
| Page 4, Table 2 | Why did Hybrid earn more than Direct? | [Profit breakdown](results/table_2_profit_breakdown.csv) |
| Page 5, Table 3 | What happened when one statistical seller switched? | [Seller and rival profits](results/table_3_seller_switches.csv) |
| Page 5, Figure 1 | How much did sellers request and receive? | [Chart](results/figure_1_requests_and_allocations.png) and [values](results/figure_1_data.csv) |
| Page 6, Table 4 | How did equal sharing affect the switching seller? | [Allocation rules](results/table_4_allocation_rules.csv) |
| Page 6, Table 5 | Who benefited from a public or private warning? | [Warnings](results/table_5_warnings.csv) |
| Pages 7–8 | How sensitive were the findings? | [Paired intervals](results/details/paired_intervals.csv), [supply assumptions](results/details/supply_assumptions.csv) and [checks](results/details/record_counts.csv) |

The [run index](data/runs.csv) links each market to its daily observations. For example, [main_hybrid_42.csv](data/main/main_hybrid_42.csv) contains the requests, forecasts and outcomes for all three hybrid sellers under seed 42. The same customer demand appears in [main_statistical_42.csv](data/main/main_statistical_42.csv). The [file guide](docs/file_guide.md) explains the columns and comparisons.

## Reproducing the tables and figure

Use Python 3.10 or later. From the repository root, run

```sh
python3 -m pip install -r requirements.txt
python3 reproduce.py
```

The script checks the 245 daily histories, recalculates the results and compares them with the supplied CSVs. It writes to `reproduced/` so the original data and results stay intact. After installation, the analysis runs offline. To skip the chart, use `python3 reproduce.py --no-plot`.

For the order check on page 8, run the following command. It also rebuilds the tables and figure.

```sh
python3 reproduce.py --check-orders
```

This takes longer because it scores 19 candidate orders for each of the 3,600 main forecast decisions. It uses the recorded scenarios, so it does not call Qwen. A successful run reports 3,600 matched orders and estimated profits, including 80 checks against the scalar implementation.

## Running a fresh market

```sh
python3 run_experiment.py main_target_42
```

This writes a new 180-row CSV in `new_runs/`. For a different market, substitute any ID from the first column of the run index. Only experiments that include a Qwen seller need Ollama. See [experiment settings and examples](docs/experiments.md).

## Software

The simulator and analysis use Python, NumPy and Matplotlib. The recorded model decisions used Qwen2.5 3B through Ollama. ChatGPT and Codex assisted with the project. All customer counts are simulated.
