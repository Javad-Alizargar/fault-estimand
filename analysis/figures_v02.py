"""Reproduce six scientific multipanel figures from frozen numeric artifacts.

Export artwork to a private manuscript destination. Public repository holds
this generator and permitted inputs; no manuscript artwork is bundled.
"""
import argparse,hashlib,json,textwrap
from pathlib import Path
from fractions import Fraction
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator,ScalarFormatter,NullLocator

COL={'priority8':'#0072B2','aes_byte':'#D55E00'}
NAME={'priority8':'Priority encoder','aes_byte':'AES byte'}
METHOD={'same_labels95':'Same labels, 95% completion','randomized_recovery95':'Randomized recovery, joint 95%'}
MASKS=['random10','random30','random50','failure_enriched','pass_enriched','site_stratum']
SHORT=['R10','R30','R50','F+','P+','ID']
ROOT=Path(__file__).resolve().parents[1]
USED={}
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'axes.titlesize':9,'axes.labelsize':8,
 'xtick.labelsize':7,'ytick.labelsize':7,'legend.fontsize':6.8,'axes.spines.top':False,'axes.spines.right':False,
 'pdf.fonttype':42,'ps.fonttype':42,'lines.linewidth':1.2,'lines.markersize':3.5})

def canvas(titles):
 fig,axs=plt.subplots(3,2,figsize=(7.15,8.2),layout='constrained')
 for i,(ax,title) in enumerate(zip(axs.flat,titles)):
  ax.set_title(chr(65+i)+'  '+textwrap.fill(title,width=32),loc='left',fontweight='bold',pad=6)
  ax.grid(axis='y',alpha=.18);ax.set_axisbelow(True)
 return fig,list(axs.flat)
def finish(fig,out,number):
 fig.savefig(out/f'figure{number}.pdf');fig.savefig(out/f'figure{number}.png',dpi=240);plt.close(fig)
 receipt=dict(figure=number,panels=6,generator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),inputs=dict(USED),artifacts={})
 for ext in ['pdf','png']:
  path=out/f'figure{number}.{ext}';receipt['artifacts'][path.name]=dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size)
 (out/f'figure{number}_receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8');USED.clear()
def track(path):
 try:name=path.resolve().relative_to(ROOT).as_posix()
 except ValueError:name=path.name
 USED[name]=hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):
 track(path)
 return pd.read_csv(path)
def both(ax,label=True):
 if label:ax.legend(frameon=False)
def fraction(value):return float(Fraction(str(value)))
def selected(df,**kwargs):
 mask=np.ones(len(df),dtype=bool)
 for k,v in kwargs.items():mask &= df[k].astype(str).eq(str(v)).to_numpy()
 return df.loc[mask]

def figure1(base,out):
 sites=read(base/'census_v02/site_metrics.csv');stim=read(base/'census_v02/stimulus_metrics.csv')
 types=read(base/'census_v02/primitive_metrics.csv');ham=read(base/'census_v02/hamming_distribution.csv')
 fig,ax=canvas(['Synthesized fault-site composition','Heterogeneity across fault sites','Response across input values',
  'Extent of output corruption','Response by primitive type','Logical depth and propagation'])
 order=['NOT','AND','OR','XOR','MUX'];x=np.arange(len(order))
 for j,c in enumerate(COL):
  t=types[types.circuit==c].set_index('primitive').reindex(order).fillna(0)
  bars=ax[0].bar(x+(j-.5)*.35,t.sites,width=.35,label=NAME[c],color=COL[c]);ax[0].set_yscale('symlog',linthresh=1)
  ax[0].bar_label(bars,labels=[str(int(v)) for v in t.sites],padding=2,fontsize=6)
  vals=np.sort(sites.loc[sites.circuit==c,'fraction']);ax[1].step(np.r_[0,vals,1.02],np.r_[0,np.arange(1,len(vals)+1)/len(vals),1],where='post',color=COL[c],label=f'{NAME[c]} (n={len(vals)})')
  s=stim[stim.circuit==c];ax[2].plot(s.stimulus,s.fraction,color=COL[c],label=NAME[c],alpha=.9,lw=.85)
  h=ham[ham.circuit==c];ax[3].vlines(h.distance+(j-.5)*.13,0,h.fraction,color=COL[c],lw=1);ax[3].plot(h.distance+(j-.5)*.13,h.fraction,'o',color=COL[c],label=f'{NAME[c]} ({int(h.output_bits.iloc[0])} bits)')
  present=t[t.sites>0];loc=[order.index(k) for k in present.index]
  ax[4].plot(np.array(loc)+(j-.5)*.13,present.fraction,'o',color=COL[c],label=NAME[c])
  s=sites[sites.circuit==c];g=s.groupby('logic_depth').agg(mean=('fraction','mean'),low=('fraction','min'),high=('fraction','max'),n=('fraction','size'))
  ax[5].errorbar(g.index+(j-.5)*.13,g['mean'],yerr=[g['mean']-g.low,g.high-g['mean']],fmt='o',color=COL[c],capsize=2,label=NAME[c])
 ax[0].set_xticks(x,order);ax[0].set_ylabel('Retained sites (symmetric-log scale)');ax[0].set_ylim(top=1500);ax[0].legend(frameon=False,loc='upper left')
 ax[1].set(xlabel='Per-site output-difference fraction',ylabel='Cumulative fraction of sites',xlim=(-.02,1.02),ylim=(0,1.03));ax[1].legend(frameon=False,loc='lower right')
 ax[2].set(xlabel='Integer eight-bit input code',ylabel='Fraction of fault sites changing output',xlim=(0,255),ylim=(0,1.02));ax[2].set_xticks([0,64,128,192,255]);ax[2].legend(frameon=False)
 ax[3].set(xlabel='Changed output bits',ylabel='Fraction of all fault events',ylim=(0,1));ax[3].xaxis.set_major_locator(MaxNLocator(integer=True));ax[3].legend(frameon=False)
 ax[4].set_xticks(x,order);ax[4].set(ylabel='Output-difference fraction',ylim=(0,1.12));ax[4].legend(frameon=False);ax[4].text(3,.05,'No priority sites',fontsize=6,color=COL['priority8'],ha='center')
 ax[5].set(xlabel='Structural depth from inputs (first = 1)',ylabel='Per-site response: mean and range',ylim=(0,1.02));ax[5].xaxis.set_major_locator(MaxNLocator(integer=True))
 finish(fig,out,1)

def figure2(base,out):
 s=read(base/'expanded_v02/main_summary.csv');f=read(base/'expanded_v02/finite_population_exact.csv');rep=read(base/'runtime_v02/representation.csv')
 fig,ax=canvas(['Complete-sample calibration','Coverage on the same labels','Bias from selective completion',
 'Which interval endpoint misses?','Finite-population discreteness','Zero failures still leaves uncertainty'])
 for ci,c in enumerate(COL):
  d=selected(s,circuit=c,mask='complete_control',method='complete_sample95_reference').sort_values('n')
  ax[0].errorbar(d.n,d.coverage,yerr=[d.coverage-d.coverage_mc_low,d.coverage_mc_high-d.coverage],fmt='o-',color=COL[c],capsize=2,label=NAME[c])
  d=selected(s,circuit=c,n=128,recovery_fraction='0',method='same_labels95').set_index('mask').reindex(MASKS)
  ax[2].errorbar(np.arange(6)+(ci-.5)*.13,d.resolved_only_bias,yerr=1.96*d.resolved_only_bias_mc_se,fmt='o',capsize=2,color=COL[c],label=NAME[c])
  r=rep[(rep.N==(9216 if c=='priority8' else 178432))&(rep.x==0)].sort_values('n')
  ax[5].plot(r.n,r.high/r.N,'o-',color=COL[c],label=NAME[c])
 for ci,c in enumerate(COL):
  for mi,m in enumerate(METHOD):
   d=selected(s,circuit=c,n=128,recovery_fraction='1/2',recovery_visibility='complete',method=m).set_index('mask').reindex(MASKS)
   offset=(ci*2+mi-1.5)*.15
   ax[1].errorbar(np.arange(6)+offset,d.coverage,yerr=[d.coverage-d.coverage_mc_low,d.coverage_mc_high-d.coverage],fmt='o' if mi else 's',color=COL[c],capsize=1,ms=3,label=f'{NAME[c]}: '+('recovery' if mi else 'completion'))
   d=d.loc['failure_enriched'];x=ci*2+mi
   ax[3].bar(x,d.truth_below_lower_count,color='#9467bd',label='Truth below lower limit' if x==0 else None)
   ax[3].bar(x,d.truth_above_upper_count,bottom=d.truth_below_lower_count,color='#56B4E9',label='Truth above upper limit' if x==0 else None)
   ax[3].text(x,d.truth_below_lower_count+d.truth_above_upper_count+.08,f'({int(d.truth_below_lower_count)}, {int(d.truth_above_upper_count)})',ha='center',fontsize=6)
 for mask,marker in [('complete','o'),('hide_failures','s'),('hide_passes','^')]:
  d=f[f['mask']==mask];g=d.groupby('N').coverage.agg(['min','mean','max'])
  offset={'complete':-3,'hide_failures':0,'hide_passes':3}[mask]
  ax[4].errorbar(g.index+offset,g['min'],yerr=[np.zeros(len(g)),g['max']-g['min']],fmt=marker,fillstyle='none',capsize=2,label=mask.replace('_',' '))
 ax[0].axhline(.95,color='black',ls='--',lw=.8);ax[0].set(xlabel='Planned number of events',ylabel='Empirical coverage (95% MC intervals)',ylim=(.90,1.005));ax[0].set_xticks([32,64,128,256]);ax[0].legend(frameon=False)
 ax[1].axhline(.95,color='black',ls='--',lw=.8);ax[1].set_xticks(range(6),SHORT);ax[1].set(ylabel='Empirical coverage',ylim=(.90,1.005));ax[1].legend(frameon=False,loc='lower left',fontsize=6)
 ax[2].axhline(0,color='black',lw=.8);ax[2].set_xticks(range(6),SHORT);ax[2].set_ylabel('Mean completed-only fraction − truth');ax[2].legend(frameon=False)
 ax[3].set_xticks(range(4),['Priority\ncompletion','Priority\nrecovery','AES\ncompletion','AES\nrecovery']);ax[3].set_ylabel('Misses among 500 campaigns');ax[3].legend(frameon=False);ax[3].yaxis.set_major_locator(MaxNLocator(integer=True))
 ax[4].axhline(.95,color='black',ls='--',lw=.8);ax[4].set(xlabel='Synthetic finite population N',ylabel='Exact coverage: minimum and range',ylim=(.94,1.005));ax[4].set_xticks([10,40,80,160]);ax[4].legend(frameon=True,facecolor='white',framealpha=1,loc='lower right',fontsize=6)
 ax[5].set(xlabel='Planned number of events',ylabel='Upper end of two-sided 97.5% interval',ylim=(0,.27));ax[5].set_xticks([16,32,64,128,256]);ax[5].legend(frameon=False);ax[5].text(.97,.80,'Tail allowance = 0.0125\nCurves nearly coincide',transform=ax[5].transAxes,ha='right',fontsize=6)
 finish(fig,out,2)

def figure3(base,out):
 details=read(base/'expanded_v02/reveal_path_details.csv.gz');summary=read(base/'expanded_v02/reveal_path_summary.csv')
 fig,ax=canvas(['Original-sample revelation: priority','Original-sample revelation: AES',
  'Priority bounds retain the full plan','AES bounds retain the full plan','Coverage across every reveal time','When a precision target is reached'])
 colors={'selection_order':'#0072B2','failures_first':'#D55E00','passes_first':'#009E73','site_order':'#CC79A7'}
 for ci,c in enumerate(COL):
  d=selected(details,circuit=c,n=128,replicate=0)
  for order,color in colors.items():
   q=d[d.order==order].sort_values('revealed');ax[ci].plot(q.revealed/128,q.width,color=color,label=order.replace('_',' '))
   if order in ['selection_order','failures_first']:
    N=9216 if c=='priority8' else 178432
    ax[2+ci].plot(q.revealed/128,q.low/N,color=color,ls='-');ax[2+ci].plot(q.revealed/128,q.high/N,color=color,ls='--',label=order.replace('_',' '))
  truth=5536/9216 if c=='priority8' else 25940/178432
  ax[2+ci].axhline(truth,color='black',ls=':',label='Census truth')
  ax[ci].set(xlabel='Fraction of fixed sample revealed',ylabel='97.5% completion width',ylim=(0,1.02));ax[ci].legend(frameon=False,fontsize=6.5)
  ax[2+ci].set(xlabel='Fraction of fixed sample revealed',ylabel='Population fraction limits',ylim=(0,1.02));ax[2+ci].legend(frameon=False,fontsize=6.5)
  d=selected(summary,circuit=c,n=128).set_index('order').reindex(list(colors))
  q=d.iloc[0];ax[4].errorbar([ci],[q.simultaneous_coverage],yerr=[[q.simultaneous_coverage-q.coverage_mc_low],[q.coverage_mc_high-q.simultaneous_coverage]],fmt='o',color=COL[c],capsize=3)
  ax[4].text(ci,q.coverage_mc_high+.003,f'{round(q.simultaneous_coverage*500)}/500',ha='center',fontsize=7)
  field=next(k for k in d.columns if k.startswith('first_width_') and k.endswith('_mean_among_attainers') and fraction(k.split('_')[2])==.2)
  attainment=field.replace('_mean_among_attainers','_attainment')
  vals=pd.to_numeric(d[field],errors='coerce')/128
  ax[5].bar(np.arange(4)+(ci-.5)*.35,vals,width=.35,color=COL[c],label=NAME[c])
  ax[5].text(.02,.97-ci*.07,f'{NAME[c]}: {round(d[attainment].iloc[0]*500)}/500 attain',color=COL[c],transform=ax[5].transAxes,va='top',fontsize=6.7)
 ax[4].set_xticks(range(2),['Priority encoder','AES byte']);ax[4].axhline(.975,color='black',ls='--',lw=.8);ax[4].set(ylabel='Any-look coverage, fixed sample',ylim=(.93,1.005),xlim=(-.5,1.5));ax[4].text(.02,.05,'Same coverage event in all four orders\nDashed: nominal 0.975',transform=ax[4].transAxes,fontsize=6.5)
 ax[5].set_xticks(range(4),['Selection\norder','Failures\nfirst','Passes\nfirst','Site-ID\norder']);ax[5].set(ylabel='Mean first-hit reveal fraction | attained',ylim=(0,1.2));ax[5].set_yticks(np.arange(0,1.01,.2));ax[5].text(.02,.06,'Width target = 0.20',transform=ax[5].transAxes,fontsize=6.7)
 finish(fig,out,3)

def figure4(base,out):
 s=read(base/'expanded_v02/main_summary.csv');a=read(base/'expanded_v02/alpha_split_summary.csv')
 fig,ax=canvas(['Recovery precision: priority','Recovery precision: AES','Paired gain: priority',
  'Paired gain: AES','When recovery also loses outcomes','Precommitted error-split sensitivity'])
 fs=['0','1/4','1/2','1'];labels=['0','25%','50%','100%']
 matrices=[]
 for ci,c in enumerate(COL):
  for method,style in [('same_labels95','s--'),('randomized_recovery95','o-')]:
   d=selected(s,circuit=c,n=128,mask='failure_enriched',recovery_visibility='complete',method=method).set_index('recovery_fraction').reindex(fs)
   ax[ci].errorbar([0,.25,.5,1],d.mean_width,yerr=1.96*d.width_mc_se,fmt=style,color=COL[c],capsize=2,label=METHOD[method])
  ax[ci].set_xticks([0,.25,.5,1],labels);ax[ci].set(xlabel='Fraction of initial unknowns selected',ylabel='Mean population-fraction interval width',ylim=(0,.8));ax[ci].legend(frameon=False,fontsize=6.2)
  d=selected(s,circuit=c,n=128,recovery_visibility='complete',method='randomized_recovery95')
  mat=d.pivot(index='mask',columns='recovery_fraction',values='mean_gain').reindex(index=MASKS,columns=fs)
  matrices.append(mat)
 bound=max(abs(m.to_numpy()).max() for m in matrices);bound=max(.01,bound)
 for i,m in enumerate(matrices):
  im=ax[2+i].imshow(m,aspect='auto',cmap='RdBu',vmin=-bound,vmax=bound)
  ax[2+i].grid(False);ax[2+i].set_xticks(range(4),labels);ax[2+i].set_yticks(range(6),SHORT);ax[2+i].set_xlabel('Fraction of unknowns selected')
  for y in range(6):
   for x in range(4):ax[2+i].text(x,y,f'{m.iloc[y,x]:+.3f}',ha='center',va='center',fontsize=6.5,color='white' if abs(m.iloc[y,x])>.65*bound else 'black')
  fig.colorbar(im,ax=ax[2+i],fraction=.04,pad=.02,label='Width gain: completion minus recovery')
 vis=['complete','random25','random50','failure_enriched']
 for ci,c in enumerate(COL):
  d=selected(s,circuit=c,n=128,mask='failure_enriched',recovery_fraction='1/2',method='randomized_recovery95').set_index('recovery_visibility').reindex(vis)
  ax[4].errorbar(np.arange(4)+(ci-.5)*.12,d.mean_gain,yerr=1.96*d.gain_mc_se,fmt='o',color=COL[c],capsize=2,label=NAME[c])
  d=selected(a,circuit=c,mask='failure_enriched',recovery_visibility='complete').copy();d['alpha']=d.initial_error.map(fraction);d=d.sort_values('alpha')
  ax[5].errorbar(d.alpha,d.mean_width,yerr=1.96*d.width_mc_se,fmt='o',color=COL[c],capsize=2,label=NAME[c])
 ax[4].axhline(0,color='black',ls='--',lw=.8);ax[4].set_xticks(range(4),['Complete','25%\nlost','50%\nlost','Failure-\nenriched']);ax[4].set_ylabel('Paired width gain (same 95% level)');ax[4].legend(frameon=False)
 ax[5].set(xlabel='Initial error allowance (total = 0.05)',ylabel='Mean joint-95% interval width');ax[5].set_xticks([.005,.01,.025,.04,.045],['.005','.010','.025','.040','.045']);ax[5].tick_params(axis='x',labelsize=6);ax[5].axvline(.025,color='gray',ls=':',lw=.7);ax[5].legend(frameon=False)
 finish(fig,out,4)

def figure6(base,out):
 t=read(base/'runtime_v02/timings.csv');tails=read(base/'runtime_v02/tails.csv');bits=read(base/'runtime_v02/representation.csv')
 fig,ax=canvas(['Integer-exact calculation cost','Configured SciPy calculation cost','Production memoization effect',
  'Python-traced memory allocation','Floating-point tail differences','Size of exact probability denominator'])
 for ci,(N,c) in enumerate([(9216,'priority8'),(178432,'aes_byte')]):
  for mi,method in enumerate(['integer_exact','configured_scipy']):
   d=t[(t.N==N)&(t.method==method)];g=d.groupby('n').cold_wall_ms.agg(['median','min','max'])
   ax[mi].plot(g.index,g['median'],'o-',color=COL[c],label=f'N = {N:,}');ax[mi].fill_between(g.index,g['min'],g['max'],alpha=.12,color=COL[c])
   mem=d.groupby('n').python_peak_bytes.median()/1024
   ax[3].plot(mem.index,mem.values,'o-' if mi==0 else 's--',color=COL[c],label=f'{NAME[c]}: '+('exact' if mi==0 else 'SciPy'))
  d=t[(t.N==N)&(t.method=='integer_exact')].copy();d['speedup']=d.cold_wall_ms/d.warm_wall_ms;g=d.groupby('n').speedup.median()
  ax[2].plot(g.index,g.values,'o-',color=COL[c],label=NAME[c])
  d=tails[tails.N==N];positive=np.sort(d.absolute_error[d.absolute_error>0]);ax[4].step(positive,np.arange(1,len(positive)+1)/len(positive),where='post',color=COL[c],label=f'{NAME[c]}: {(d.absolute_error==0).sum()}/{len(d)} binary64 matches')
  d=bits[bits.N==N].groupby('n').denominator_bits.first();ax[5].plot(d.index,d.values,'o-',color=COL[c],label=NAME[c])
 for i in [0,1]:ax[i].set(xlabel='Planned sample size',ylabel='Wall time per inversion (ms)',xscale='log',yscale='log');ax[i].legend(frameon=False)
 ax[1].text(.02,.94,'Different vertical scale from A',transform=ax[1].transAxes,fontsize=6,va='top')
 ax[2].set(xlabel='Planned sample size',ylabel='Cold / memoized wall-time ratio',xscale='log',yscale='log');ax[2].legend(frameon=False)
 ax[3].set(xlabel='Planned sample size',ylabel='Median traced peak (KiB; excludes native)',xscale='log',yscale='log');ax[3].legend(frameon=False,fontsize=6)
 ax[4].set(xlabel='Absolute tail-probability difference',ylabel='ECDF among positive differences',xscale='log',ylim=(0,1.18));ax[4].set_yticks(np.arange(0,1.01,.2));ax[4].legend(frameon=False,fontsize=5.8,loc='upper left')
 ax[5].set(xlabel='Planned sample size',ylabel='Integer bit length of C(N,n)',xscale='log');ax[5].legend(frameon=False)
 for i in [0,1,2,3,5]:ax[i].set_xticks([16,32,64,128,256]);ax[i].xaxis.set_major_formatter(ScalarFormatter());ax[i].xaxis.set_minor_locator(NullLocator())
 finish(fig,out,6)

def figure5(base,out):
 run=base/EXECUTION_SUBDIR
 cases=read(run/'execution_cases.csv');snap=read(run/'inference_snapshots.csv')
 track(run/'worker_runs.jsonl');workers=pd.read_json(run/'worker_runs.jsonl',lines=True)
 fig,ax=canvas(['What survives each interruption','Lost work versus extra attempts',
  'Actual-label inference: priority','Actual-label inference: AES',
  'Same-label precision after recovery','Observed worker cost per event'])
 stages=['before_begin','after_begin','before_commit','after_commit']
 labels=['Before\nattempt','Attempt\ncommitted','Before verdict\nCOMMIT','After verdict\nCOMMIT']
 ax[0].set_axis_off()
 for i,stage in enumerate(stages):
  q=cases[cases.stage==stage]
  extra=(q.durable_at_kill-q.target_index).unique();orphan=q.orphan_attempts.unique()
  if len(extra)!=1 or len(orphan)!=1:raise ValueError('Unexpected stage state')
  y=.89-i*.24
  text=f'{labels[i].replace(chr(10)," ")}: resolved k+{int(extra[0])}\n{int(orphan[0])} orphan attempt; {len(q)} verified kills'
  ax[0].text(.05,y,text,transform=ax[0].transAxes,va='center',fontsize=7,
    bbox=dict(boxstyle='round,pad=.35',facecolor='#eaf3f8' if i!=2 else '#fff0d9',edgecolor='#777777'))
  if i<3:ax[0].annotate('',xy=(.15,y-.17),xytext=(.15,y-.09),xycoords='axes fraction',arrowprops=dict(arrowstyle='->',color='#555555'))
 g=cases.groupby('stage').agg(lost=('lost_evaluated_jobs','sum'),extra=('infra_unknown_attempts','sum')).reindex(stages)
 x=np.arange(4)
 for j,(field,color,label) in enumerate([('extra','#0072B2','Orphan attempts'),('lost','#D55E00','Lost evaluated jobs')]):
  bars=ax[1].bar(x+(j-.5)*.35,g[field],width=.35,color=color,label=label)
  ax[1].bar_label(bars,padding=2,fontsize=7)
 ax[1].set_xticks(x,labels);ax[1].set_ylabel('Counts across both circuits and all seeds');ax[1].yaxis.set_major_locator(MaxNLocator(integer=True));ax[1].set_ylim(0,max(1,g.to_numpy().max())*1.4);ax[1].legend(frameon=False,fontsize=6.5)
 phase_order=['initial','after_recovery','final'];phase_labels=['After kill','After recovery','Fully resolved']
 methods=[('standalone_completion95','#009E73','Standalone 95%'),('planned_completion975','#0072B2','Base completion 97.5%'),('precommitted_joint_recovery95','#D55E00','Joint recovery 95%')]
 for ci,c in enumerate(COL):
  d=selected(snap,circuit=c,replicate=0,stage='before_commit')
  for mi,(method,color,label) in enumerate(methods):
   q=d[d.method==method].copy();pos=q.phase.map({p:i for i,p in enumerate(phase_order)}).to_numpy()+(mi-1)*.14
   low=q.low/q.N;high=q.high/q.N;mid=(low+high)/2
   ax[2+ci].errorbar(pos,mid,yerr=[mid-low,high-mid],fmt='none',color=color,capsize=3,label=label)
  truth=5536/9216 if c=='priority8' else 25940/178432
  ax[2+ci].axhline(truth,color='black',ls=':',lw=.9,label='Census truth')
  ax[2+ci].set_xticks(range(3),phase_labels);ax[2+ci].set(ylabel='Population-fraction interval',ylim=(0,1.24));ax[2+ci].set_yticks(np.arange(0,1.01,.2));ax[2+ci].legend(loc='upper right',frameon=False,ncol=2,fontsize=5.5)
 for ci,c in enumerate(COL):
  q=cases[cases.circuit==c].sort_values(['replicate','stage']);gain=q.after_recovery_standalone95_width-q.after_recovery_joint95_width
  jitter=np.linspace(-.17,.17,len(q));ax[4].scatter(ci+jitter,gain,s=10,color=COL[c],alpha=.75)
  ax[4].plot([ci-.2,ci+.2],[gain.mean()]*2,color='black',lw=2)
  for pi,phase in enumerate(['uninterrupted','recovery','resume']):
   q=workers[(workers.circuit==c)&(workers.phase==phase)&(workers.executed_jobs>0)].copy()
   per=q.parent_wall_seconds/q.executed_jobs
   ax[5].errorbar([pi+(ci-.5)*.16],[per.median()],yerr=[[per.median()-per.min()],[per.max()-per.median()]],fmt='o',color=COL[c],capsize=3,label=NAME[c] if pi==0 else None)
 ax[4].axhline(0,color='gray',ls='--',lw=.8);ax[4].set_xticks([0,1],['Priority encoder','AES byte']);ax[4].set_ylabel('Standalone 95% − recovery 95%\ninterval width (fraction units)');ax[4].text(.02,.10,'Points: execution cases; black line: mean',transform=ax[4].transAxes,fontsize=6)
 ax[5].set_xticks(range(3),['Uninterrupted','Recovery','Resume']);ax[5].set_ylabel('Parent wall seconds / executed event');ax[5].legend(frameon=False);ax[5].set_ylim(bottom=0)
 finish(fig,out,5)

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data',type=Path,default=ROOT/'benchmarks');p.add_argument('--output',type=Path,required=True);p.add_argument('--only',type=int,nargs='+',default=[1,2,3,4,5,6]);p.add_argument('--execution-subdir',default='execution_v02b');a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True);EXECUTION_SUBDIR=a.execution_subdir
 for n in a.only:globals()[f'figure{n}'](a.data,a.output)
 print(json.dumps(dict(figures=a.only,output=str(a.output),generator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())))
