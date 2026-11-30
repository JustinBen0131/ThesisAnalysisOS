"""Publication figure for the calibration intervention, from the saved experimental record."""

import json
import sys
from fractions import Fraction
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def draw(record, base):
    data=record["calibration"]
    stages=[("Both channels read 1","before","model_before"),
            ("Offset reference reads 0","resolved","model_before"),
            ("Reference response changes","after_remeasure","model_revised")]
    plt.rcParams.update({"pdf.fonttype":42,"font.family":"DejaVu Sans","font.size":10})
    fig,axes=plt.subplots(1,3,figsize=(9.2,3.92),sharex=True,sharey=True)
    fig.subplots_adjust(left=.087,right=.985,bottom=.25,top=.78,wspace=.29)
    xs=np.linspace(-.28,1.28,200)
    for idx,(ax,(title,key,model)) in enumerate(zip(axes,stages)):
        result=data[key]
        readings={r["check"]:float(Fraction(r["value"])) for r in result["active"]}
        channel=np.array([float(Fraction(k)) for k in data[model]["channel_A"]])
        ax.plot(xs,(readings["channel_A"]-channel[0]*xs)/channel[1],color="#365a7a",lw=2.5,zorder=2)
        if "offset_reference" in readings:
            a,b=map(Fraction,data[model]["offset_reference"])
            curve=(readings["offset_reference"]-float(a)*xs)/float(b)
            ax.plot(xs,curve,color="#ac4d25" if idx==1 else "#be6a42",lw=2.2,
                    ls="-" if idx==1 else (0,(3,3)),zorder=3)
        for w in data["worlds"]:
            x,y=w["signal"],w["offset"]
            admissible=all(float(Fraction(data[model][k][0]))*x+float(Fraction(data[model][k][1]))*y==z
                           for k,z in readings.items())
            if admissible:
                ax.plot(x,y,"o",markersize=6.5,mec="white",mew=1,mfc="#153d4c",zorder=5)
                ax.annotate("A" if x==1 else "B",(x,y),xytext=(6,6),textcoords="offset points",
                            fontsize=11,weight="bold",color="#173948")
        ax.set_xlim(-.22,1.23);ax.set_ylim(-.22,1.23);ax.set_aspect("equal")
        ax.set_xticks([0,.5,1],["0","0.5","1"]);ax.set_yticks([0,.5,1],["0","0.5","1"])
        ax.spines[["top","right"]].set_visible(False)
        ax.spines[["left","bottom"]].set_color("#65717a");ax.tick_params(color="#65717a")
        ax.set_title(title,fontsize=10.5,weight="bold",loc="left",pad=13)
        ax.text(.0,1.23,("a","b","c")[idx],transform=ax.transAxes,weight="bold",fontsize=12)
        ax.set_xlabel("Signal  θ  [instrument units]",fontsize=9.3)
        decision=("Signal unresolved" if result["status"]=="underdetermined"
                  else "Signal determined: θ = "+result["value"])
        ax.text(.5,-.42,decision,transform=ax.transAxes,ha="center",weight="bold",fontsize=10,
                color="#173948")
    axes[0].set_ylabel("Shared offset  b  [instrument units]",fontsize=9.3)
    axes[0].text(.66,.79,"θ + b = 1",color="#365a7a",fontsize=10)
    axes[1].text(.12,-.14,"b = 0",color="#943f1c",fontsize=9)
    axes[2].text(.39,.92,"All three read θ + b",color="#713d26",fontsize=9)
    fig.savefig(base.with_suffix(".pdf"),bbox_inches="tight",pad_inches=.12)
    fig.savefig(base.with_suffix(".png"),bbox_inches="tight",pad_inches=.12,dpi=200)
    plt.close(fig)


if __name__=="__main__":
    draw(json.loads(Path(sys.argv[1]).read_text()),Path(sys.argv[2]))
