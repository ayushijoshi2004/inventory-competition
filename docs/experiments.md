# Experiment settings

## What the sellers know

The market starts with 60 units per seller, zero pending deliveries and a supplier able to allocate 90 units a day. Each seller receives its own stock, pending deliveries and up to seven days of demand and request–allocation pairs. Decisions are simultaneous. A seller never sees the other two sellers’ current orders.

For each seed from 42 through 51 the simulator draws a surge length uniformly from 5 to 15 days. The Poisson rate per seller rises from 20 to 60 on day 21, then returns to 20. Seeds 42, 43 and 44 are the three histories in the expanded mixed markets and the Qwen warning tests.

## Policy labels

| Run label | Decision rule |
|---|---|
| target | Order up to three days of trailing average demand, less current and incoming stock. |
| direct | Qwen2.5:3B chooses an integer request between 0 and 180. |
| hybrid | Qwen2.5:3B supplies three weighted rate paths. The numerical evaluator chooses the request. |
| statistical | The evaluator uses three paths based on the last three demand observations, weighted 0.25, 0.50 and 0.25. |
| adaptive | Direct Qwen also sees recent performance and writes a short policy after each five-day block. Memory resets each episode. |

The two forecasting policies share 19 orders from 0 to 180, a planning horizon of up to 15 days and 12 Poisson paths per scenario. Common draws depend on seed, day and seller. The fulfillment cases use the recent allocation-to-request ratio and values 0.15 above and below it, bounded between zero and one. The safety buffer and downside penalty are both zero.

The seller earns $10 per sale, pays $4 per allocated unit, incurs $0.10 per unit held overnight and loses $2 per unfilled unit. The last day credits $2 per unit left on hand or in transit. The report gives the equations on pages 2 and 3.

## Reading the code

| File | Main functions |
|---|---|
| [inventory_simulator.py](../simulation/inventory_simulator.py) | Demand generation, allocation, order policies, Qwen prompts, JSON validation, scalar rollouts and daily accounting. |
| [rollouts.py](../simulation/rollouts.py) | NumPy implementation of the order calculation. The full check compares it with the scalar version for seller 1 on days 1, 21, 46 and 60 of every main forecasting run. |
| [treatments.py](../simulation/treatments.py) | Equal-share instructions, warning text, non-LLM response to warnings and the five-day feedback prompt. |
| [records.py](../analysis/records.py) | Input checksums, matched demand, capacity, delivery, sales, daily profit and scenario validation. |
| [markets.py](../analysis/markets.py) | Market means, profit decomposition, paired intervals and sign tests. |
| [competition.py](../analysis/competition.py) | Switching comparisons, fixed-order replays, phase summaries and warning effects. |
| [figure.py](../analysis/figure.py) | Requests and allocations for Figure 1. Fonts may vary across computers. |
| [replay.py](../analysis/replay.py) | Reconstructs private seller states and scores the saved forecasts without calling a model. |

The analysis averages rotations within seed before comparing seeds. For ten seeds, the paired bootstrap draws 100,000 resamples using NumPy seed 598. For three seeds it enumerates all 27 ordered resamples. Both use inverse empirical percentiles. The sign tests omit ties.

## Fresh simulations

Run these examples from the project folder. The first two use only the numerical policies.

```sh
python3 run_experiment.py main_statistical_42
python3 run_experiment.py warning_target_48_private_3
```

For a fresh Qwen run, start a local Ollama server with the model tag `qwen2.5:3b` available. The default address is `http://127.0.0.1:11434`. Pass `--ollama-url` to change it. The model runs at temperature zero with the seed specified in the simulator.

```sh
python3 run_experiment.py main_hybrid_42
python3 run_experiment.py equal_42_adaptive_seller_1
```

A new run writes `new_runs/<run_id>.csv`. Repeating the same command replaces that new run only. The script reads the design from the index and generates decisions afresh. The recorded study sometimes reused responses for matching observations. Model builds and inference runtimes may also affect fresh responses. Use the saved decisions to reproduce the published numbers.

The analysis was checked with Python 3.13, NumPy 2.2.6 and Matplotlib 3.10.7. The model weights, Ollama server logs and local response caches are external to the package. The model-generated forecasts and adaptive notes used in the analysis are in the daily CSVs.
