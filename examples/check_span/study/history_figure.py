"""Draw the paired calibration histories from the retained per-history records."""

import argparse
import json
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def draw(source, target):
    cases = json.loads(source.read_text())["cases"]
    counts = Counter()
    for case in cases:
        before, after = case["initial"], case["after"]
        if before["status"] == "underdetermined":
            assert "checks" not in after["follow_up"]
            counts["never"] += 1
        elif after["status"] == "underdetermined":
            assert "checks" in after["follow_up"]
            counts["acquire"] += 1
        elif after["prior_point_witness"] == "applies":
            counts["same"] += 1
        else:
            counts["another"] += 1
    keys = ["same", "another", "acquire", "never"]
    initial = len(cases) - counts["never"]
    labels = ["Original proof still applies", "Other existing readings suffice",
              "Needs fresh measurements", "Beyond the available checks"]
    colors = ["#224c62", "#4e8192", "#a3542e", "#e4e4e2"]
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "font.size": 10})
    fig, ax = plt.subplots(figsize=(7.7, 3.95))
    fig.subplots_adjust(left=.315, right=.94, top=.81, bottom=.21)
    ax.set_axisbelow(True)
    ax.xaxis.grid(True, color="#e0e3e4", linewidth=.6)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#7b8183")
    yy = [3, 2, 1, 0]
    for y, key, color in zip(yy, keys, colors):
        n = counts[key]
        ax.barh(y, n, color=color, height=.49, edgecolor="#475258" if key == "never" else color,
                hatch="///" if key == "never" else None, linewidth=.5, zorder=2)
        ax.text(n+.55,y,str(n),va="center",fontsize=11,weight="bold")
    ax.set_yticks(yy,labels)
    ax.tick_params(axis="y", length=0, pad=8)
    ax.set_xticks(range(0,26,5))
    ax.set_xlim(0,25)
    ax.set_ylim(-.52,3.61)
    ax.set_xlabel(f"Number of workflows  (one outcome per workflow, N = {len(cases)})", labelpad=8)
    fig.text(.047,.95,"What survives a calibration change?",ha="left",fontsize=15,weight="bold")
    fig.text(.047,.883,f"Before the change, all {len(cases)} workflows had current checks. Those checks determined the target in {initial}.",
             ha="left",fontsize=9.8)
    fig.savefig(target.with_suffix(".pdf"),bbox_inches="tight",pad_inches=.13)
    fig.savefig(target.with_suffix(".png"),bbox_inches="tight",pad_inches=.13,dpi=200)
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("histories",type=Path)
    parser.add_argument("target",type=Path)
    args=parser.parse_args()
    draw(args.histories,args.target)
