"""usage: indicator_table.py      The six patterns the indicator offers, 2022 to 2025, after costs. Writes output/indicator_patterns.csv."""
import pandas as pd, evaluate as ev
a,b=ev.read('train',(5,15)),ev.read('valid',(5,15)); f={}
for tf in a:
    f[tf]=pd.concat([a[tf],b[tf]],ignore_index=True); f[tf]['row']=f[tf].t_entry.rank(method='dense').astype(int)
rows=[]
for p,name in (('P02','Sweep+Shift+OB'),('P05','Sweep+Shift+FVG'),('P01','Shift+OB'),('P09','Continuation OB'),('P10','Breaker'),('P11','Inverted FVG')):
    for tf in (5,15):
        for s in ('ZONE','SWEEP'):
            for g in ('1R','2R','3R','LIQ'):
                x,_,_=ev.trades_of(f,(p,tf,'REJ',s,g)); rows.append(dict(name=name,tf=tf,stop=s,target=g,**ev.summary(x,s,g)))
d=pd.DataFrame(rows); q=d.win/((1-d.win)*d.pf); d['breakeven']=q/(1+q)  # win rate at which these wins and losses add up to zero
d.to_csv(ev.OUT / 'indicator_patterns.csv',index=False,float_format='%.4g')
c=['name','tf','stop','target','n','win','breakeven','mean_R','pf','t','risk','usd','years_pos','per_week']
print(d.sort_values('mean_R',ascending=False)[c].head(14).round(3).to_string(index=False)); print(d[(d.target=='2R')][c].round(3).to_string(index=False)); print('positive',(d.mean_R>0).sum(),'of',len(d))
