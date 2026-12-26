"""Shared PC and cloud execution dates. Only a positive allocation is a buy signal."""
from functools import lru_cache
from datetime import date
import pandas as pd
import exchange_calendars as xc
import streamlit as st


@lru_cache(maxsize=1)
def calendar():
    return xc.get_calendar("XNYS",start="1995-01-01",end=f"{date.today().year+3}-12-31")


def session(day,offset):
    cal=calendar()
    if day<cal.first_session.date() or day>cal.last_session.date() or not cal.is_session(day):
        return None
    return cal.session_offset(day,offset).date()


def schedule(info,now=None):
    day=info['d']
    review=session(day,info['wait'])
    if day!=info['latest'] or review is None:
        return None,'시세 기준일 확인'
    now=pd.Timestamp.now(tz='UTC') if now is None else now
    cal=calendar()
    if now<cal.session_close(day):
        return None,'종가 확정 전'
    next_day=session(day,1)
    if now>=cal.session_open(next_day):
        return None,'다음 시가 경과 · 새 시세 필요'
    if info['wait']:
        return None,f'{review} 종가에 재선정 예정'
    return next_day,f'{next_day} 미국 개장 시 매수 검토'


def dated_holdings(hold):
    table=hold.copy()
    table.insert(2,'120일 만료일',table['매수일'].map(lambda d:session(date.fromisoformat(d),119)))
    return table


def signals(info,plan,prior,nav,now=None):
    entry,message=schedule(info,now)
    rows=[]
    for r in plan.to_dict('records'):
        t=r['종목']
        price=r['종가']
        buy=bool(entry and r['예상 수량']>0)
        if not buy:
            r['예상 수량']=0
            r['예상 매수액']=0.
        reason='매수 검토' if buy else (
            message if not entry else '평가 보류' if nav is None else '한도·현금 대기')
        first=next((s for s in prior if t in s['tickers']),None)
        opening=first['tickers'][t][1] if first else None
        rows.append({'종목':t,'판정':reason,'매수 예정일':entry if buy else None,
            '매수 기준가':price if buy else None,'예상 수량':r['예상 수량'],
            '신호일':info['d'] if buy else None,'120일 만료일':session(entry,119) if buy else None,
            '초기 손절가':price*.85 if buy else None,
            '과거 첫 후보일':first['day'] if first else None,
            '당시 다음 거래일':first['entry'] if first else None,
            '당시 시가':opening,
            '당시 시가 대비':(price/opening-1)*100 if opening else None,
            '직전 선정 횟수':sum(t in s['tickers'] for s in prior),**r})
    return pd.DataFrame(rows)


def report(info,plan,ranked,prior,nav,grid,named):
    table=signals(info,plan,prior,nav)
    entry,message=schedule(info)
    active=table[table['예상 수량']>0] if len(table) else table
    if len(active):
        st.success(f"{info['d']} 종가 신호 · {message} · {len(active)}개 종목")
        grid(active)
    else:
        st.info('현재 매수 신호 없음 · '+(message if not entry else '보유 한도·가용 현금·평가 상태 또는 후보 조건을 확인하세요.'))
    st.caption("미국 거래일 기준입니다. 매수 기준가는 신호일 종가로 수량을 계산한 참고값입니다. 다음 시가에 체결을 가정하며 지정가 상한은 없습니다. 시가가 달라지면 수량을 다시 계산하세요.")
    if not table.empty:
        st.download_button("매수 검토표 CSV",named(table).to_csv(index=False).encode('utf-8-sig'),
                           f"orders_{info['d']}.csv","text/csv")
    if len(active):
        st.subheader("매도 기준과 가정별 손익")
        st.caption("예상 수익률을 예측하는 모델은 없습니다. 아래 값은 매수 기준가에 매수하고 입력한 만큼 주가가 변해 매도할 경우의 계산입니다.")
        move=st.number_input("가정한 주가 변동률 (%)",min_value=-100.,max_value=1000.,value=10.,step=5.)
        scenario=active[['종목','매수 기준가','예상 수량','초기 손절가','120일 만료일']].copy()
        scenario['가정 매도가']=scenario['매수 기준가']*(1+move/100)
        scenario['가정 순손익']=scenario['예상 수량']*(scenario['가정 매도가']*.999-scenario['매수 기준가']*1.001)
        grid(scenario)
        st.caption("편도 비용 0.1%씩 반영 · 세금 제외. 종가가 실제 매수가의 85% 이하 또는 매수 후 최고 종가의 80% 이하이면 매도 신호입니다. 그 전에 신호가 없으면 매수일 포함 120번째 거래일에 만료를 판정합니다. 고정 익절가와 확정 매도일은 없습니다.")
    if prior and not table.empty:
        st.subheader("이미 얼마나 올랐나")
        grid(table[['종목','과거 첫 후보일','당시 다음 거래일','당시 시가','종가','당시 시가 대비','직전 선정 횟수']])
        st.caption(f"직전 {len(prior)}회 검토일({prior[0]['day']} ~ {prior[-1]['day']}) 중 상위 20개에 처음 등장한 날과 다음 시가를 표시합니다. 현재 종목 목록과 현재 규칙으로 다시 계산한 후보 이력입니다. 과거 계좌 매수 신호나 실제 체결 기록은 아닙니다. 이 기간에 등장하지 않은 경우 날짜가 비어 있습니다.")
    columns=['판정','매수 예정일','매수 기준가','120일 만료일']
    marked=ranked.copy()
    for col in reversed(columns):
        mapping=dict(zip(table['종목'],table[col])) if len(table) else {}
        values=marked['종목'].map(mapping)
        marked.insert(1,col,values.fillna('보유 중') if col=='판정' else values)
    return marked
