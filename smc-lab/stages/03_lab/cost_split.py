"""usage: cost_split.py      Round 1 cells with 200 trades: mean R as tested, without assumed slippage, and without any cost."""
import numpy as np, pandas as pd, evaluate as ev
f=ev.read('train'); rows=[]
for c in ev.cells():
    x,s,g=ev.trades_of(f,c)
    if len(x)<200: continue
    r=x[f'R_{s}_{g}'].to_numpy(); q=(x.sp/(x.price-x['stop_'+s]).abs()).to_numpy()
    tick=r+0.5*q*(c[2]=='REJ')+0.5*q*(r<0)          # no assumed slippage, spread still paid
    free=tick+q                                       # approximation: spread given back too
    day=x.t_entry.dt.date
    rows.append(dict(zip(ev.KEY,c),n=len(r),net=r.mean(),noslip=tick.mean(),free=free.mean(),t_free=ev.day_t(free,day),pf_noslip=tick[tick>0].sum()/-tick[tick<0].sum(),cost=q.mean()))
d=pd.DataFrame(rows)
print('cells n>=200:',len(d)); 
for k in ('net','noslip','free'): print(k,'median %.3f'%d[k].median(),'share>0 %.0f%%'%(100*(d[k]>0).mean()),'max %.3f'%d[k].max())
print('no slippage and pf>=1.10:',(d.pf_noslip>=1.10).sum()); print('t_free: max %.2f, share above 2: %.1f%%, below -2: %.1f%%'%(d.t_free.max(),100*(d.t_free>2).mean(),100*(d.t_free<-2).mean()))
print(d.groupby('pattern')[['n','net','noslip','free','cost']].median().round(3).to_string())
print(d.sort_values('t_free',ascending=False).head(6).round(3).to_string())
d.to_csv(ev.OUT / 'cost_split.csv', index=False, float_format='%.4g')
