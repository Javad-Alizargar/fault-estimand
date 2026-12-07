"""Data-derived six-panel feasibility overview; save publication artwork privately."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import beta


def main(summary,receipt,destination):
    with summary.open(encoding='utf-8',newline='') as handle: rows=list(csv.DictReader(handle))
    metadata=json.loads(receipt.read_text(encoding='utf-8'));inputs=metadata['inputs']
    circuits=['priority8','aes_byte']; masks=['administrative_20pct','failure_enriched','site_block']
    groups=[(c,m) for c in circuits for m in masks]
    labels=['Priority\nAdmin.\n20%','Priority\nFailure-\nenriched','Priority\nSite-ID\nstratum',
            'AES\nAdmin.\n20%','AES\nFailure-\nenriched','AES\nSite-ID\nstratum']
    methods=['planned_completion','randomized_recovery','complete_reference','resolved_only_unsupported','same_labels_completion95']
    names=['Completion envelope (97.5%)','Randomized recovery (95% joint)',
           'Complete-sample reference (97.5%)','Resolved-only (unsupported; nominal 95%)',
           'Same labels; standalone completion (95%)']
    colors=['#31688e','#21918c','#767676','#cf563d','#8b6aa8']
    lookup={(r['circuit'],r['mask'],r['method']):r for r in rows}
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                         'pdf.fonttype':42,'ps.fonttype':42})
    fig,axes=plt.subplots(2,3,figsize=(17,10),constrained_layout=True)
    a,b,c,d,e,f=axes.flat
    for ax,title in zip(axes.flat,['A  Executed logical-fault populations','B  Deliberately unresolved outcomes',
                'C  Empirical interval coverage','D  Precision recovered from missing results',
                'E  Bias of the completed-results mean','F  Recovery work selected']):
        ax.set_title(title,loc='left',fontweight='bold',pad=12)
        ax.grid(axis='y',alpha=.18); ax.set_axisbelow(True)
    vals=[x['K']/x['N'] for x in inputs]
    a.bar(['Priority encoder','AES S-box'],vals,color=['#31688e','#21918c'],width=.6)
    for i,x in enumerate(inputs): a.text(i,vals[i]+.025,f"{x['K']:,}/{x['N']:,}\n{vals[i]:.1%}",ha='center')
    a.set_ylim(0,.8);a.set_ylabel('Output-difference fraction in full census')
    x=np.arange(6)
    base=[lookup[(cc,mm,'planned_completion')] for cc,mm in groups]
    b.bar(x,[float(r['mean_unknown'])/128 for r in base],color=['#31688e']*3+['#21918c']*3)
    b.set_ylabel('Mean unresolved fraction of 128 planned events');b.set_ylim(0,.65)
    for index,(method,name,color) in enumerate(zip(methods,names,colors)):
        vals=[lookup[(cc,mm,method)] for cc,mm in groups]
        coverage=np.array([float(r['coverage']) for r in vals]);n=np.array([int(r['repetitions']) for r in vals])
        k=np.rint(coverage*n).astype(int)
        lo=np.array([0 if kk==0 else beta.ppf(.025,kk,nn-kk+1) for kk,nn in zip(k,n)])
        hi=np.array([1 if kk==nn else beta.ppf(.975,kk+1,nn-kk) for kk,nn in zip(k,n)])
        c.errorbar(x+(index-2)*.13,coverage,yerr=[coverage-lo,hi-coverage],fmt='o',ms=4,
                   capsize=2,color=color,label=name)
        d.plot(x,[float(r['mean_width']) for r in vals],marker='o',ms=4,color=color,label=name)
    c.axhline(.95,color='black',ls='--',lw=.8);c.set_ylim(-.025,1.06);c.set_ylabel('Fraction covering the known census truth')
    c.axhline(.975,color='#777777',ls=':',lw=.8)
    c.text(.02,.42,f"{metadata['repetitions']} repetitions per scenario\n95% binomial error bars\nDashed: 0.95 recovery/control\nDotted: 0.975 base reference",transform=c.transAxes,fontsize=9)
    d.set_ylabel('Mean interval width (fraction units)');d.set_ylim(0,.95)
    d.legend(loc='upper right',fontsize=8,frameon=False)
    bias=[float(r['mean_resolved_fraction'])-float(r['census_fraction']) for r in base]
    e.bar(x,bias,color='#cf563d');e.axhline(0,color='black',lw=.8)
    e.set_ylabel('Mean completed-results fraction minus truth');e.set_ylim(-.5,.1)
    f.bar(x-.18,[float(r['mean_unknown']) for r in base],width=.36,label='Initially unresolved',color='#b5c4d0')
    f.bar(x+.18,[float(r['mean_recovery_n']) for r in base],width=.36,label='Randomized recovery',color='#21918c')
    f.set_ylabel('Mean event count (recovery cap: 32)');f.set_ylim(0,80);f.legend(frameon=False,fontsize=9)
    for ax in [b,c,d,e,f]: ax.set_xticks(x,labels,fontsize=8)
    fig.suptitle('Exploratory calibration from two executed RTL censuses',fontsize=17,fontweight='bold')
    destination.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(destination.with_suffix('.pdf'),bbox_inches='tight')
    fig.savefig(destination.with_suffix('.png'),dpi=160,bbox_inches='tight')
    plt.close(fig)
    print(str(destination.with_suffix('.pdf')))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--summary',type=Path,required=True);parser.add_argument('--receipt',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();main(args.summary,args.receipt,args.output)
