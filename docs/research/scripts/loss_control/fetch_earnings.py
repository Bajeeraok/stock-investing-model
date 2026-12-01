"""Earnings dates for every point-in-time S&P 500 member from FMP /stable/earnings (research only)."""
import json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pandas as pd

OUT = os.path.expanduser(os.environ.get("ER_OUT", "~/alpha_data/earnings_dates.json"))
KEY = os.environ["FMP_API_KEY"]
here = os.path.dirname(os.path.abspath(__file__))
m = pd.read_csv(os.path.join(here, "../../../../backend/data/universe/sp500_membership.csv"))
tickers = sorted(set(m["ticker"]))
done = json.load(open(OUT)) if os.path.exists(OUT) else {}


def get(t):
    url = f"https://financialmodelingprep.com/stable/earnings?symbol={t.replace('.', '-')}&limit=1000&apikey={KEY}"
    for a in range(3):
        try:
            d = json.loads(urllib.request.urlopen(url, timeout=30).read())
            return t, sorted({r["date"] for r in d if r.get("date")}) if isinstance(d, list) else []
        except Exception:
            time.sleep(3 * (a + 1))
    return t, None


todo = [t for t in tickers if t not in done]
with ThreadPoolExecutor(4) as ex:
    for i, (t, dates) in enumerate(ex.map(get, todo)):
        if dates is not None:
            done[t] = dates
        if i % 50 == 0:
            json.dump(done, open(OUT, "w"))
json.dump(done, open(OUT, "w"))
print(len(done), "tickers;", sum(1 for v in done.values() if v), "with dates")
