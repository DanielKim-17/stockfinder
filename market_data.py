"""Read-only PC export for Streamlit Cloud."""
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
import pandas as pd

URI = Path(__file__).with_name("market.sqlite3").resolve().as_uri()+"?mode=ro"


def market():
    with closing(sqlite3.connect(URI,uri=True)) as db:
        meta, ranked = db.execute("SELECT meta,ranked FROM market").fetchone()
        info = json.loads(meta)
        info["m"]=pd.DataFrame([(date.fromisoformat(d),p) for d,p in
            db.execute("SELECT day,sp FROM benchmark ORDER BY day")],columns=["d","sp"]).set_index("d")
    for key in ("d","latest"):
        info[key]=date.fromisoformat(info[key])
    info["ranked"]=json.loads(ranked)
    return info


def quotes(tickers,start,end):
    prices={}
    with closing(sqlite3.connect(URI,uri=True)) as db:
        for t in tickers:
            row=db.execute("SELECT series FROM prices WHERE ticker=?",(t,)).fetchone()
            if row:
                prices[t]={date.fromisoformat(d):p for d,p in json.loads(row[0]).items()
                           if str(start)<=d<=str(end)}
    return pd.DataFrame(prices,dtype=float).sort_index()


def screen(info):
    frame=pd.DataFrame(**info["ranked"])
    frame["분기말"]=pd.to_datetime(frame["분기말"]).dt.date
    return frame,info["period"],info["count"],set(info["liquid"])

