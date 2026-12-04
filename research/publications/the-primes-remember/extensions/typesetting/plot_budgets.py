"""Draw the certified envelope of the two-endpoint method from the portable record."""
import json,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator,FormatStrFormatter
curve=json.loads(Path(sys.argv[1]).read_text())['curves']
x=[p['k'] for p in curve];y=[float(p['global_best_two_endpoint'][0]) for p in curve]
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False,'savefig.facecolor':'white','pdf.fonttype':42})
fig,ax=plt.subplots(figsize=(6.75,2.13),layout='constrained')
ax.set_axisbelow(True);ax.grid(axis='y',color='#dadfdd',linewidth=.65)
ax.plot(x,y,color='#175e55',linewidth=1.4,marker='o',markersize=3.6)
for k,t in [(1,9.12),(2,9.1202),(5,9.1204),(10,9.1206)]:
    ax.plot([-.3,k],[t,t],color='#a86a2f',linewidth=.85,linestyle=':')
    ax.scatter(k,y[k],s=27,zorder=4,facecolor='#175e55',edgecolor='white',linewidth=.5)
ax.set_xlim(-.35,16.35);ax.set_ylim(9.11991,9.12084)
ax.set_xlabel('Maximum number of retained prime-power entries');ax.set_ylabel('Best lower bound')
ax.yaxis.set_major_locator(FixedLocator([9.12,9.1202,9.1204,9.1206,9.1208]));ax.yaxis.set_major_formatter(FormatStrFormatter('%.4f'))
ax.set_xticks([0,1,2,4,6,8,10,12,14,16]);ax.tick_params(length=3,color='#586666')
fig.savefig(sys.argv[2]);plt.close(fig)
