"""Figure 1. Each seed and seller position has equal weight within a phase."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def plot(rows, path):
    by_phase = {(r["policy"], r["phase"]): r for r in rows}
    phases = ["Before", "During", "After"]
    series = [("Statistical", "white"), ("Hybrid Qwen", "0.78"),
              ("Direct Qwen", "0.42"), ("Adaptive Qwen", "black")]
    panels = [
        ("daily_requests", "Units requested per day", 196, [0, 60, 120, 180]),
        ("daily_allocations", "Units allocated per day", 47, [0, 15, 30, 45]),
    ]
    plt.rcParams.update({
        "font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"],
        "font.size": 10.5, "axes.linewidth": 0.65, "xtick.major.size": 0,
        "ytick.major.size": 0, "axes.spines.top": False, "axes.spines.right": False,
        "axes.spines.left": False, "axes.axisbelow": True,
    })
    fig, axes = plt.subplots(1, 2, figsize=(6.75, 2.12))
    for ax, (key, title, limit, ticks) in zip(axes, panels):
        for i, (policy, shade) in enumerate(series):
            values = [by_phase[policy, phase][key] for phase in phases]
            ax.bar(np.arange(3) + (i-1.5)*0.184, values, 0.17, label=policy.split()[0],
                   color=shade, edgecolor="black", linewidth=0.65)
        ax.set_xticks([0, 1, 2], phases)
        ax.tick_params(pad=3)
        ax.set_yticks(ticks)
        ax.set_ylim(0, limit)
        ax.grid(axis="y", linewidth=0.45, color="#BBBBBB")
        ax.set_title(title, fontsize=11.5, pad=4)

    fig.legend(*axes[0].get_legend_handles_labels(), ncol=4, loc="lower center",
               handlelength=1.2, frameon=False, columnspacing=1.7, handletextpad=0.4, borderaxespad=0)
    fig.subplots_adjust(left=0.052, right=0.995, top=0.865, bottom=0.303, wspace=0.17)
    fig.savefig(path, dpi=360)
    plt.close(fig)
