"""usage: news.py FOLDER      Release times of the big US news, New York time, into output/news.csv.
FOLDER holds the saved official pages: `rid=50.txt` and `rid=10.txt` (alfred.stlouisfed.org/release/downloaddates?rid=50&ff=txt, NFP and CPI),
`pfei2027.txt` (`pdftotext -layout` of the White House schedule FY2027-PFEI.pdf, for the 2027 dates of both reports),
`fomc.htm` (federalreserve.gov/monetarypolicy/fomccalendars.htm) and `fomc2017.htm` to `fomc2020.htm` (fomchistorical2017.htm and so on)."""
import re
import sys
from pathlib import Path

import pandas as pd

MONTH = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def releases(text, keep):
    """One date per month. ALFRED also lists revision days: after the jobs report (keep the first date), before the February CPI (keep the last)."""
    d = pd.Series(pd.to_datetime([x for x in re.findall(r"^\s*(\d{4}-\d\d-\d\d)\s*$", text, re.M) if x >= "2017"]))
    return d.groupby(d.dt.to_period("M")).agg(keep)


def decisions(year, text):
    """Last day of every scheduled two-day meeting, such as `March 14-15` or `Jan/Feb 31-1`."""
    found = re.findall(r"([A-Z][a-z]+)(?:/([A-Z][a-z]+))? (\d+)-(\d+)\b\*?(?! \(cancelled)", text)
    return [pd.Timestamp(year, MONTH[(b or a)[:3]], int(day)) for a, b, _, day in found if a[:3] in MONTH]


def main(folder):
    read = lambda name: (folder / name).read_text(encoding="utf-8-sig")
    rows = [(d, "08:30", kind) for kind, name, keep in (("NFP", "rid=50.txt", "first"), ("CPI", "rid=10.txt", "last")) for d in releases(read(name), keep)]
    for kind, title in (("NFP", "The Employment Situation"), ("CPI", "Consumer Price Index")):
        days = re.search(title + r"((?:\s+\d+){12})\s*\n", read("pfei2027.txt")).group(1).split()  # one day for each month
        rows += [(pd.Timestamp(2027, m, int(day)), "08:30", kind) for m, day in enumerate(days, 1)]
    for year in range(2017, 2021):
        heads = " | ".join(h for h in re.findall(r"<h5[^>]*>(.*?)</h5>", read(f"fomc{year}.htm")) if "Meeting" in h)
        rows += [(d, "14:00", "FOMC") for d in decisions(year, heads)]
    page = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", read("fomc.htm")))
    page = re.sub(r"\(Released [^)]*\)|Note:.*?Back to Top", " ", page)
    for part in re.split(r"(?=20\d\d FOMC Meetings)", page)[1:]:
        rows += [(d, "14:00", "FOMC") for d in decisions(int(part[:4]), part)]
    out = pd.DataFrame(rows, columns=["date", "time", "kind"]).sort_values(["date", "time"])
    count = out.groupby([out.date.dt.year, "kind"]).size().unstack(fill_value=0)
    print(count)
    assert (count.FOMC.loc[[y for y in count.index if y != 2020]] == 8).all() and count.FOMC[2020] == 7, "8 meetings a year, March 2020 was cancelled"
    assert (count.loc[[*range(2017, 2025), 2026, 2027], ["NFP", "CPI"]] == 12).all().all()
    out.to_csv(Path(__file__).parent / "output/news.csv", index=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
