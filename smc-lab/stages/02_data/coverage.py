import glob, os, re
import pandas as pd
rows = []
for f in sorted(glob.glob(os.environ['SMC_DATA'] + '/*_*_*.pkl')):
    sym, y, m = re.match(r'(\w+)_(\d{4})_(\d{2})\.pkl', os.path.basename(f)).groups()
    b = pd.read_pickle(f)
    rows.append((sym, f'{y}-{m}', len(b), int(b.n.sum()), (b.ac < b.c).sum(), b.sp.mean(), b.index[0], b.index[-1]))
d = pd.DataFrame(rows, columns='symbol month minutes ticks ask_below_bid mean_spread first last'.split())
d.to_csv(os.path.join(os.path.dirname(__file__), 'output/coverage.csv'), index=False, float_format='%.6g')
print(d.groupby('symbol').agg(months=('month', 'size'), start=('month', 'min'), end=('month', 'max'), min_minutes=('minutes', 'min'),
                              bad=('ask_below_bid', 'sum'), spread=('mean_spread', 'mean'), ticks=('ticks', 'sum')).to_string())
