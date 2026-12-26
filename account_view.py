"""Valuation and decision support using entered executions only."""
import math
from datetime import date
import numpy as np
import pandas as pd
from portfolio import replay


def holding_table(info,px,positions):
    days=info['m'].index
    rows=[]
    for t,p in positions.items():
        start=date.fromisoformat(p['day'])
        qty,entry,fee=float(p['qty']),float(p['price']),float(p['fee'])
        dates=days[days>=start]
        s=px.get(t,pd.Series(dtype=float)).reindex(dates)
        last=s.iloc[-1] if len(s) else np.nan
        complete=len(s)>0 and start in dates and s.notna().all()
        stop=entry*.85
        high=max(entry,s.max()) if complete else np.nan
        trail=high*.80
        ma=px.get(t,pd.Series(dtype=float)).reindex(days[-50:]).mean(skipna=False)
        signal='보유'
        if not np.isfinite(last):
            signal='가격 미확인'
        elif last<=stop:
            signal='손절'
        elif complete and last<=trail:
            signal='추적 매도'
        elif len(s)>=120:
            signal='기간 만료'
        elif not complete:
            signal='이력 확인'
        elif len(s)>=20 and last<ma:
            signal='교체 검토'
        rows.append({'종목':t,'판단':signal,'수량':qty,'매수가':entry,'종가':last,'평가액':qty*last,
            '손익':qty*(last-entry)-fee,'수익률':100*(qty*last/(qty*entry+fee)-1),
            '손절가':stop,'추적 매도가':trail,'최고 종가':high,'보유일':len(s),
            '매수일':p['day'],'가격 이력':'정상' if complete else '일부 누락'})
    return pd.DataFrame(rows)


def reentries(info,px,watch):
    rows=[]
    days=info['m'].index
    for t,record in watch.items():
        start=date.fromisoformat(record['day'])
        age=(days>start).sum()
        if age>=60 or start>info['d']:
            continue
        s=px.get(t,pd.Series(dtype=float)).reindex(days[-20:])
        price=s.iloc[-1]
        threshold=max(record['entry'],record['sale'])
        eligible=price>=threshold and price>s.mean(skipna=False)
        rows.append({'종목':t,'매도일':record['day'],'매도 사유':record['reason'],
            '종가':price,'회복 기준':threshold,'20일선':s.mean(skipna=False),
            '남은 거래일':int(60-age),'가격 회복':bool(eligible)})
    return pd.DataFrame(rows)


def orders(info,slots,holdings,watch,ranked,cash,nav,liquid):
    limit=math.floor(slots*info['ratio'])
    held=set(holdings['종목']) if len(holdings) else set()
    free=max(0,limit-len(held))
    ready=nav is not None and info['wait']==0 and info['d']==info['latest']
    target=nav/slots if nav is not None else 0
    choices=[]
    if len(watch):
        for row in watch.sort_values('종목').to_dict("records"):
            if row['가격 회복'] and row['종목'] in liquid:
                choices.append(dict(종목=row['종목'],종가=row['종가'],점수=np.nan,
                                    근거='재진입 · 매수·매도가 회복 및 20일선 상회',우선순위=row['종가']/row['회복 기준']))
    choices.sort(key=lambda x:-x['우선순위'])
    choices.extend(ranked.to_dict('records'))
    output=[]
    seen=set(held)
    for row in choices:
        t=row['종목']
        if t in seen:
            continue
        seen.add(t)
        amount=min(cash,target) if ready and free>0 else 0
        shares=math.floor(amount/(row['종가']*1.001))
        if shares:
            free-=1
            cash-=shares*row['종가']*1.001
        output.append({'종목':t,'구분':'재진입' if '우선순위' in row else '신규',
                       '예상 수량':shares,'예상 매수액':shares*row['종가'],
                       '종가':row['종가'],'점수':row['점수'],'근거':row['근거']})
    return pd.DataFrame(output)


def performance(base,entries,px,m):
    if not entries:
        return pd.DataFrame()
    first=date.fromisoformat(entries[0]['day'])
    if first not in m.index:
        return pd.DataFrame()
    start=m.index.get_loc(first)
    if start<1:
        return pd.DataFrame()
    last_value=float(base)
    ref=m.sp.iloc[start-1]
    rows=[]
    for y in range(first.year,m.index[-1].year+1):
        d=max(day for day in m.index if day.year==y)
        cash,pos,_,_=replay(base,[r for r in entries if r['day']<=d.isoformat()])
        value=cash+sum(float(p['qty'])*(px.at[d,t] if t in px and d in px.index else np.nan)
                       for t,p in pos.items())
        bench=m.sp.at[d]/ref-1
        ret=value/last_value-1 if last_value>0 else np.nan
        goal=max(0.,2*bench)
        ok=ret>=goal if bench>0 else ret>0
        rows.append({'기준일':d,'평가액':value,'계좌 수익률':100*ret,'S&P 500':100*bench,
                     '목표 수익률':100*goal,'목표 판정':('달성' if ok else '미달') if np.isfinite(ret) else '평가 불가'})
        last_value,ref=value,m.sp.at[d]
    return pd.DataFrame(rows)

