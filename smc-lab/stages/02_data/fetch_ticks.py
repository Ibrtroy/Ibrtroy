# Exness monthly tick zip -> 1-minute bid/ask bars. One month at a time, zip deleted after.
import os, subprocess, sys, zipfile
import pandas as pd
sym, start, end = sys.argv[1:4]; out=os.environ['SMC_DATA']
for p in pd.period_range(start, end, freq='M'):
    dst=f'{out}/{sym}_{p.year}_{p.month:02d}.pkl'
    if os.path.exists(dst): continue
    url=f'https://ticks.ex2archive.com/ticks/{sym}/{p.year}/{p.month:02d}/Exness_{sym}_{p.year}_{p.month:02d}.zip'
    z=f'{out}/{sym}_{p}.zip'
    r=subprocess.run(['curl','-sf','--retry','4','-m','600','-o',z,url])
    if r.returncode: print('MISS',sym,p,r.returncode,flush=True); continue
    with zipfile.ZipFile(z) as f:
        d=pd.read_csv(f.open(f.namelist()[0]),usecols=['Timestamp','Bid','Ask'])
    os.remove(z)
    d['t']=pd.to_datetime(d.Timestamp.str.slice(0,19),format='%Y-%m-%d %H:%M:%S').dt.floor('min')
    d['sp']=d.Ask-d.Bid
    g=d.groupby('t')
    b=g.agg(o=('Bid','first'),h=('Bid','max'),l=('Bid','min'),c=('Bid','last'),ao=('Ask','first'),ah=('Ask','max'),al=('Ask','min'),ac=('Ask','last'),sp=('sp','mean'),n=('Bid','size'))
    b.to_pickle(dst); print('OK',sym,p,len(d),len(b),flush=True)
