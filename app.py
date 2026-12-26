"""SurgeLab | 클라우드 투자 기록 및 전략 C 관찰 화면."""
from datetime import date, timedelta
from pathlib import Path
import math
import sys
import sqlite3
import pandas as pd
import streamlit as st

sys.path.insert(0,str(Path(__file__).resolve().parent))
import portfolio as pf
from trade_report import report, schedule, dated_holdings
from account_store import Store
from turso_account import Turso
import market_data as surge
from account_view import holding_table, orders, performance, reentries

st.set_page_config(page_title="SurgeLab · 전략 C",page_icon="📈",layout="wide",initial_sidebar_state="collapsed")
st.markdown("""<style>
.stMain .block-container{box-sizing:border-box;width:100%;max-width:none;padding:2.2rem clamp(0.5rem,1.2vw,1.5rem) 3rem}
.hero{background:linear-gradient(105deg,#0c263c,#104857);color:#fff;border-radius:18px;padding:22px 28px;margin-bottom:16px}
.hero b{color:#6fedd0;font-size:12px;letter-spacing:2px}.hero h1{color:white;font-size:29px;letter-spacing:-1px;padding:4px 0}
.hero div{color:#d1e6eb;font-size:14px}div[data-testid=stMetric]{border:1px solid #91aaa83d;border-radius:13px;padding:13px 16px}
div[data-testid=stMetricValue]{font-size:1.65rem}
div[data-testid=stForm]{border-radius:14px}h3{letter-spacing:-.6px}
</style>""",unsafe_allow_html=True)


@st.cache_data(ttl=900,show_spinner=False)
def get_market():
    return surge.market()


@st.cache_data(ttl=900,show_spinner=False)
def prices(tickers,start,end):
    return surge.quotes(tickers,start,end)


@st.cache_data(ttl=900,show_spinner=False)
def ranking(_market,asof):
    return surge.screen(_market)


def money(x):
    return "—" if x is None or pd.isna(x) else f"${x:,.2f}"


def ticker_label(t):
    return f"{t} · {names.get(t, '종목명 미확인')}"


def named(data):
    if '종목' not in data.columns:
        return data
    result=data.rename(columns={'종목':'티커'})
    result.insert(result.columns.get_loc('티커')+1,'종목명',result['티커'].map(names).fillna('종목명 미확인'))
    return result


def grid(data):
    data=named(data)
    if data.empty:
        return
    fmt={}
    for col in data.columns:
        if col in ('판정 기준','제안 대응'):
            fmt[col]=st.column_config.TextColumn(width='large' if col=='판정 기준' else 'medium')
        elif col in ('당시 시가 대비','수익률','계좌 수익률','S&P 500','목표 수익률','60일 수익률','120일 수익률','매출 성장률','EPS 성장률','일 변동성'):
            fmt[col]=st.column_config.NumberColumn(format="%.2f%%")
        elif col in ('매수 기준가','초기 손절가','당시 시가','가정 매도가','가정 순손익','종가','매수가','거래가','수수료','평가액','예상 매수액','20일선','회복 기준','손익','최고 종가','손절가','추적 매도가','실현 손익','현금'):
            fmt[col]=st.column_config.NumberColumn(format="dollar")
        elif col=='점수':
            fmt[col]=st.column_config.NumberColumn(format="%.2f")
        elif col=='마진 개선폭':
            fmt[col]=st.column_config.NumberColumn(format="%.2f%%p")
    st.dataframe(data,hide_index=True,width="stretch",column_config=fmt,
                 height=min(510,38+len(data)*35))


def commit(note,**kw):
    try:
        if prior != identity:
            raise ValueError("계좌 또는 거래 내역이 변경되었습니다. 내용을 확인 후 다시 저장하세요.")
        store.save(**kw)
    except (ValueError,sqlite3.Error) as exc:
        st.error(str(exc))
        return
    st.session_state['notice']=note
    st.rerun()


def trade_form(key,side,old=None):
    previous=old or {}
    with st.form(key,clear_on_submit=False):
        a,b,c=st.columns(3)
        with a:
            if side=='매도' and not old:
                symbol=st.selectbox('매도 종목',sorted(pos),format_func=ticker_label,key=key+'s')
            else:
                current=previous.get('ticker')
                options=list(names)
                if current and current not in names:
                    options.insert(0,current)
                symbol=st.selectbox('티커 · 종목명',options,format_func=ticker_label,
                    index=options.index(current) if current else None,accept_new_options=True,
                    placeholder='티커 또는 종목명 검색',key=key+'s') or ''
        with b:
            when=st.date_input('거래일 (미국 기준)',value=date.fromisoformat(old['day']) if old else asof,
                               min_value=date(1900,1,1),max_value=date.today(),key=key+'d')
        with c:
            qty=st.number_input('수량 (주)',min_value=0.,value=float(previous.get('qty',0)),step=1.,format='%.6f',key=key+'q')
        a,b,c=st.columns(3)
        price=a.number_input('주당 거래가 ($)',min_value=0.,value=float(previous.get('price',0)),step=.01,format='%.4f',key=key+'p')
        fee=b.number_input('거래 수수료 합계 ($)',min_value=0.,value=float(previous.get('fee',0)),step=.01,key=key+'f')
        reason=""
        if side=='매도':
            reason=c.selectbox('매도 사유',pf.REASONS,index=pf.REASONS.index(previous.get('reason','일반 매도')),key=key+'r')
        else:
            c.caption("기존 보유분은 최초 매수일·평균 매수가·현재 수량으로 등록하세요. 현금에서 매수 대금과 수수료를 차감합니다.")
        if st.form_submit_button('정정 저장' if old else ('보유 종목 저장' if side=='매수' else '매도 기록 저장'),type="primary"):
            if info and info['m'].index[0]<=when<=asof and when not in info['m'].index:
                st.error('해당 날짜는 미국 거래일이 아닙니다.')
            else:
                commit(f"{ticker_label(symbol.strip().upper())} {side} 내역을 저장했습니다.",edit=previous.get('trade_id'),
                       trade=dict(day=when,action=side,ticker=symbol,qty=qty,price=price,fee=fee,reason=reason))


try:
    cloud=Turso(st.secrets["TURSO_DATABASE_URL"],st.secrets["TURSO_AUTH_TOKEN"])
except (FileNotFoundError,KeyError):
    st.error("Streamlit Secrets에 TURSO_DATABASE_URL과 TURSO_AUTH_TOKEN을 설정하세요.")
    st.stop()
except ValueError as exc:
    st.error(str(exc))
    st.stop()

try:
    store=Store(cloud)
except (ValueError,sqlite3.Error) as exc:
    st.error(f"계좌 연결 중단 · {exc}")
    st.stop()
config,entries=store.config,store.entries
identity=(cloud.url if cloud else "local",config["version"])
prior=st.session_state.get("ledger_version",identity)
st.session_state["ledger_version"]=identity
st.caption("PC에서 내보낸 종가 기준 · 최근 252거래일 및 과거 연말 종가만 포함 · 실시간 시세 아님")
st.caption(f"계좌 저장소 · {store.name}　|　저장 버전 {config['version']}")
base,slots=float(config['base']),config['slots']
cash,pos,watch,history=pf.replay(base,entries)
info=None
px=pd.DataFrame()
hold=pd.DataFrame()
info_error=None
asof=date.today()
try:
    info=get_market()
    asof=info['d']
    days=info['m'].index
    symbols=tuple(sorted(set(pos)|set(watch)))
    if symbols:
        start=min([days[-126]]+[date.fromisoformat(p['day']) for p in pos.values()])
        px=prices(symbols,start,asof)
    hold=holding_table(info,px,pos)
except Exception as e:
    info_error=type(e).__name__

names=(info or {}).get('names',{})
future=bool(entries and info and entries[-1]['day']>asof.isoformat())
valued=not future and (not pos or (not hold.empty and hold['평가액'].notna().all()))
nav=(cash+(hold['평가액'].sum() if pos else 0)) if valued else None
limit=math.floor(info['ratio']*slots) if info else 0
status=(f"미국 시장 {asof} 종가　 ·　 S&P 500 {info['sp']:,.2f}　 ·　 {info['label']}　 ·　 주가 {info['covered']:,}/{info['population']:,}개"
        if info else '시장 자료 오프라인 · 계좌 기록 사용 가능')
st.markdown(f'<div class="hero"><b>SURGELAB　 /　 STRATEGY C</b><h1>미국 주식 포트폴리오</h1><div>{status}</div></div>',unsafe_allow_html=True)
if 'notice' in st.session_state:
    st.success(st.session_state.pop('notice'))
if info_error:
    st.warning(f"시장 자료를 확인하지 못했습니다 ({info_error}). 배포된 market.sqlite3 파일을 확인하세요. 수동 거래 입력은 가능합니다.")
if info and (asof!=info['latest'] or (date.today()-asof).days>5):
    st.warning('주가와 지수의 기준일이 다르거나 자료가 오래됐습니다. 최신 일봉 갱신 전 매수 수량을 제공하지 않습니다.')
if not valued:
    st.warning("미확인 종가 또는 시세 기준일 이후 거래가 있어 자산 평가와 매수 수량 계산을 보류합니다.")
a,b,c,d=st.columns(4)
a.metric('총 평가자산',money(nav),f"{(nav/base-1)*100:+.2f}% · 초기 대비" if nav else None)
b.metric("보유 현금",money(cash),f"{cash/nav:.1%} 현금" if nav else None,delta_color="off")
c.metric("보유 종목",f"{len(pos)} / {slots}",f"시장 기준 한도 {limit}개" if info else None,delta_color="off")
d.metric("신규 1종목 목표액",money(nav/slots if nav else None),f"자산의 {1/slots:.1%}",delta_color="off")
page,refresh=st.columns([5,1])
view=page.radio("화면",["보유·거래","매수 후보","재진입","성과·내역","설정"],horizontal=True,label_visibility="collapsed")
if refresh.button("다시 읽기",width="stretch"):
    get_market.clear()
    prices.clear()
    ranking.clear()
    st.rerun()
if info:
    _,msg=schedule(info)
    st.caption(f"{msg}　·　신규 여유 {max(0,limit-len(pos))}자리　·　매도 조건은 매일 점검　·　주문은 자동 전송하지 않습니다.")
if view in (None,"보유·거래"):
    st.subheader("C　보유 종목")
    if not pos:
        st.info("아래에서 첫 보유 종목을 등록하세요. 거래 내역은 위에 표시된 계좌 저장소에 기록됩니다.")
    elif hold.empty:
        grid(pd.DataFrame([{'종목':t,'매수일':p['day'],'수량':float(p['qty']),'매수가':float(p['price'])} for t,p in pos.items()]))
    else:
        flags=hold[hold.판단.isin(['손절','추적 매도','기간 만료'])]
        if len(flags):
            st.warning('최근 종가 기준 매도 신호　'+' / '.join(flags.종목.map(ticker_label)+' · '+flags.판단)+'　다음 거래일 시가 기준으로 검토하세요.')
        grid(dated_holdings(hold))
        st.caption("손절가는 매수가의 85%, 추적 매도가는 매수가와 보유 중 최고 종가 중 큰 값의 80%입니다. 교체 검토는 20일 이상 보유 후 50일선 하회 표시입니다. 자리와 대체 후보를 함께 확인하세요.")
        if (hold['가격 이력']!='정상').any():
            st.warning("가격 이력이 비어 있는 종목은 최고 종가와 추적 매도가를 표시하지 않습니다.")
        with st.expander("종목별 보유 기간 차트"):
            t=st.selectbox("종목",sorted(pos),format_func=ticker_label)
            line=px.get(t,pd.Series(dtype=float)).loc[lambda x:x.index>=date.fromisoformat(pos[t]['day'])]
            if not line.empty:
                chart=pd.DataFrame({"종가":line,"손절가":float(pos[t]["price"])*.85})
                if hold.loc[hold.종목==t,'가격 이력'].iat[0]=='정상':
                    chart['추적 매도가']=line.cummax().clip(lower=float(pos[t]['price']))*.8
                st.line_chart(chart,color=['#107865','#de7358','#447cca'][:len(chart.columns)])
    side=st.radio("거래 입력",["보유 등록 · 매수","매도 기록","정정 · 취소"],horizontal=True)
    if side.startswith('보유'):
        trade_form("buy","매수")
    elif side.startswith('매도'):
        if not pos:
            st.info('보유 종목이 없습니다.')
        else:
            st.caption("실제 매도 수량과 체결가를 입력하세요. 전량 손절·추적 매도 기록은 재진입 목록에 반영됩니다.")
            trade_form("sell","매도")
    elif entries:
        by_id={r['trade_id']:r for r in entries[::-1]}
        tid=st.selectbox("정정할 거래",list(by_id),format_func=lambda k:f"#{k}　{by_id[k]['day']}　{ticker_label(by_id[k]['ticker'])}　{by_id[k]['action']}　{by_id[k]['qty']}주")
        row=by_id[tid]
        trade_form("edit"+str(tid),row["action"],row)
        if st.checkbox("이 거래를 취소하고 이후 잔액을 다시 계산합니다.",key=f"check{tid}"):
            if st.button("선택 거래 취소"):
                commit("거래를 취소했습니다.",trade=row,edit=tid,void=True)
    else:
        st.caption("정정할 거래가 없습니다.")
elif view in ("매수 후보","재진입"):
    if not info or info_error:
        st.info("시세 파일을 확인하세요.")
        st.stop()
    with st.spinner("가격·거래량·분기 실적·기관 공시를 확인하고 있습니다."):
        try:
            ranked,period,core_count,liquid=ranking(info,asof)
        except Exception as exc:
            st.error(f"후보 계산을 완료하지 못했습니다. 시세 파일을 확인하세요 ({type(exc).__name__}).")
            st.stop()
    watchlist=reentries(info,px,watch)
    if view=='재진입':
        st.subheader("매도 후 60거래일 관찰")
        if watchlist.empty:
            st.info("전량 손절 또는 추적 매도 후 관찰 중인 종목이 없습니다.")
        else:
            watchlist['기본 조건']=watchlist['종목'].isin(liquid)
            grid(watchlist)
        st.caption("기존 매수가와 매도가를 모두 회복하고 20일선 위에 있는 종목 중 기본 유동성 조건을 충족하면 매수 후보에서 우선 검토합니다.")
    else:
        st.subheader("매수 검토 순서")
        plan=orders(info,slots,hold,watchlist,ranked,cash,nav,liquid)
        prior=info.get('recent_signals',[])
        # Keep the seven-argument interface during rolling cloud deployments.
        ranked=report(info,plan,ranked,prior,nav,grid,named)
        if '추천 강도' not in ranked and not ranked.empty:
            st.warning("별점 기능을 사용하려면 trade_report.py도 최신 버전으로 교체한 뒤 앱을 재시작하세요.")
        st.subheader("상위 20개 후보 · 추천 강도와 매수 판정")
        st.caption(f"기본 추세 통과 {core_count:,}개　·　기관 보고 분기 {period}　·　점수는 순위 비교용이며 확률이 아닙니다.")
        grid(ranked)
        st.caption("수익률·성장률·변동성은 %, 마진 개선폭은 %p입니다. 보유 중인 종목은 매수 검토 순서에서 제외합니다.")
elif view=='성과·내역':
    st.subheader("실제 입력 거래 기준 성과")
    if entries:
        realized=sum(h['realized'] or 0 for h in history)
        st.metric("누적 실현 손익",money(realized))
        if info and not future:
            try:
                allpx=prices(tuple(sorted({r['ticker'] for r in entries})),date.fromisoformat(entries[0]['day']),asof)
                table=performance(base,entries,allpx,info['m'])
                if table.empty:
                    st.info("첫 거래일의 시장 자료가 없어 연간 성과를 계산할 수 없습니다.")
                else:
                    grid(table)
                    st.caption("첫해는 최초 입력 거래일 직전 지수 종가부터, 마지막 해는 표시된 기준일까지입니다. 연말 보유분의 평가손익을 포함합니다. 하락·보합장 목표는 0% 초과입니다.")
            except Exception as exc:
                st.warning(f"연도별 자료 조회 실패 ({type(exc).__name__})")
        records=pd.DataFrame(history)[['trade_id','day','action','ticker','qty','price','fee','reason','realized','cash']]
        records.columns=['번호','일자','거래','종목','수량','거래가','수수료','매도 사유','실현 손익','현금']
        for col in ['수량','거래가','수수료']:
            records[col]=records[col].astype(float)
        grid(records.iloc[::-1])
        st.download_button("거래 내역 CSV",named(records).to_csv(index=False).encode("utf-8-sig"),"surge_trades.csv","text/csv")
    else:
        st.info("보유·거래 화면에 매수 내역을 등록하면 계좌 성과를 계산합니다.")
else:
    st.subheader("계좌 설정")
    with st.form('settings'):
        base_input=st.number_input("초기 자산 ($)",min_value=1.,value=base,step=1000.)
        slots_input=st.slider("최대 보유 종목 수",5,10,slots)
        st.caption("초기 자산을 변경하면 최초 잔액부터 다시 계산합니다. 보유 한도를 줄여도 기존 종목은 매도하지 않습니다.")
        if st.form_submit_button("설정 저장",type="primary"):
            commit("계좌 설정을 저장했습니다.",settings=(base_input,slots_input))
    st.write("계좌 데이터 위치")
    st.code("Turso / surgelab_account_v1" if cloud else str(pf.DB))
    st.download_button("계좌 전체 백업",store.backup(),"account.sqlite3","application/octet-stream")
    st.caption("정정 전과 취소된 거래까지 포함된 개인 파일입니다. 공유하지 마세요.")
    st.subheader("전략 C · 클라우드 운용 규칙")
    st.markdown("""
- **선정**　현재 적용한 2026년 복합 성장형 규칙입니다. 126거래일 연속 가격, 5달러 이상, 20일 평균 거래대금 500만 달러 이상, 50일선 위, 60일 시장 초과, 120일 상승, 60일 고점 10% 이내, 일 변동성 5.5% 이하입니다.
- **실적**　매출 20%, 희석 EPS 25%, 영업이익률 2%p 이상 전년 대비 개선 중 하나와 성장 가속·기관 신규 또는 연속 매집·변동성 수축 중 하나를 요구합니다. 분기말 60일, 13F는 45일과 실제 공시일 중 늦은 날부터 반영합니다.
- **순위**　60일과 120일 수익률 합계를 60일 일 변동성으로 나눕니다. 추가 신호당 기본 점수의 25%를 가산합니다.
- **시장**　지수 > 50일선 > 200일선은 100%, 그 외 200일선 위 70%, 200일선 아래에서 50일선 위 30%, 나머지 0%로 신규 매수 가능 종목 수를 제한합니다. 기존 보유량은 그대로 둡니다.
- **매도**　매수가 대비 −15%, 최고 종가 대비 −20%, 120거래일 만료를 매일 확인합니다. 자동 익절은 없습니다. 거래 등록은 실제 체결 후 직접 합니다.
- **범위**　기존 검증은 해마다 조건이 달랐습니다. 이 앱은 현재 규칙을 고정하며 연간 시장 2배를 보장하지 않습니다. 내부자 정보는 미반영입니다. 배당·입출금·분할은 자동 처리하지 않습니다.
""")
    if info:
        st.caption(f"50일선 {info['ma50']:,.2f}　·　200일선 {info['ma200']:,.2f}　·　조회 캐시 15분")






