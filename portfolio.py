"""Local, append-only transaction revisions. No credentials or quotes in the account file."""
from contextlib import closing
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import re
import sqlite3

DB = Path(__file__).resolve().parent / "data" / "account.sqlite3"
REASONS = ["일반 매도", "손절", "추적 매도", "기간 만료", "종목 교체"]
CENT = Decimal("0.01")


def money(x):
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def open_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path,timeout=10)
    conn.row_factory = sqlite3.Row
    schema(conn)
    return conn


def schema(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS settings (
      id INTEGER PRIMARY KEY CHECK(id=1), base TEXT NOT NULL, slots INTEGER NOT NULL,
      version INTEGER NOT NULL);
    INSERT OR IGNORE INTO settings VALUES (1,'100000.00',9,0);
    CREATE TABLE IF NOT EXISTS journal (
      revision INTEGER PRIMARY KEY AUTOINCREMENT, trade_id INTEGER NOT NULL,
      day TEXT NOT NULL, action TEXT NOT NULL, ticker TEXT NOT NULL, qty TEXT NOT NULL,
      price TEXT NOT NULL, fee TEXT NOT NULL, reason TEXT, void INTEGER DEFAULT 0,
      recorded TEXT DEFAULT (datetime('now','localtime')));
    """)
    return conn


def read(conn):
    settings = dict(conn.execute("SELECT * FROM settings").fetchone())
    entries = [dict(r) for r in conn.execute("""
       SELECT * FROM journal WHERE revision IN
       (SELECT MAX(revision) FROM journal GROUP BY trade_id)
       AND void=0 ORDER BY day,trade_id""")]
    return settings, entries


def account(path=DB):
    with closing(open_db(path)) as con:
        con.execute("BEGIN")
        return read(con)


def replay(base, entries):
    cash, positions, watch, history = money(base), {}, {}, []
    if cash <= 0:
        raise ValueError("초기 자산은 0보다 커야 합니다.")
    for row in entries:
        t, act = row['ticker'],row['action']
        q,p,fee = (Decimal(str(row[k])) for k in ("qty","price","fee"))
        if not all(x.is_finite() for x in (q,p,fee)) or q<=0 or p<=0 or fee<0:
            raise ValueError("수량과 가격은 양수, 수수료는 0 이상으로 입력하세요.")
        if date.fromisoformat(row["day"])>date.today():
            raise ValueError("미래 거래는 등록할 수 없습니다.")
        if act not in ("매수","매도") or not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}",t):
            raise ValueError("티커를 확인하세요. 예: AAPL, BRK.B")
        gain=None
        if act=="매수":
            if t in positions:
                raise ValueError(f"{t} 종목은 이미 보유 중입니다. 수량과 평균 매수가는 기존 매수 기록에서 정정하세요.")
            cash-=money(q*p+fee)
            positions[t]=dict(day=row['day'],qty=q,price=p,fee=fee)
            watch.pop(t,None)
        else:
            if row["reason"] not in REASONS:
                raise ValueError("매도 사유를 선택하세요.")
            if t not in positions or q>positions[t]['qty']:
                raise ValueError(f"{row['day']} {t} 매도 수량이 보유량을 초과합니다. 매수일과 수량을 확인하세요.")
            lot=positions[t]
            allocated=lot["fee"]*q/lot["qty"]
            gain=money((p-lot["price"])*q-allocated-fee)
            cash+=money(q*p-fee)
            lot["qty"]-=q
            lot["fee"]-=allocated
            if not lot["qty"]:
                if row["reason"] in REASONS[1:3]:
                    watch[t]=dict(day=row["day"],entry=float(lot["price"]),sale=float(p),reason=row["reason"])
                del positions[t]
        if cash<0:
            raise ValueError(f"{row['day']} {t} 거래 후 현금이 부족합니다. 초기 자산, 수수료와 거래 순서를 확인하세요.")
        history.append({**row,"realized":float(gain) if gain is not None else None,"cash":float(cash)})
    return float(cash),positions,watch,history


def save(version, *, trade=None, edit=None, void=False, settings=None, path=DB):
    with closing(open_db(path)) as conn, conn:
        apply_change(conn,version,trade=trade,edit=edit,void=void,settings=settings)


def apply_change(conn, version, *, trade=None, edit=None, void=False, settings=None):
        conn.execute("BEGIN IMMEDIATE")
        config,rows=read(conn)
        if version!=config['version']:
            raise ValueError("다른 화면에서 내역이 변경됐습니다. 새로고침 후 다시 시도하세요.")
        if settings is not None:
            base,slots=settings
            if not 5<=slots<=10:
                raise ValueError("보유 한도는 5~10개입니다.")
            conn.execute("UPDATE settings SET base=?,slots=? WHERE id=1",(str(money(base)),slots))
        else:
            if edit is not None and edit not in [r["trade_id"] for r in rows]:
                raise ValueError("정정 대상 거래가 없습니다.")
            tid=edit or conn.execute("SELECT COALESCE(MAX(trade_id),0)+1 FROM journal").fetchone()[0]
            conn.execute("""INSERT INTO journal(trade_id,day,action,ticker,qty,price,fee,reason,void)
                VALUES(?,?,?,?,?,?,?,?,?)""",(tid,str(trade['day']),trade['action'],trade['ticker'].strip().upper(),
                str(trade['qty']),str(trade['price']),str(trade['fee']),trade.get('reason',''),int(void)))
        new,rows=read(conn)
        replay(new['base'],rows)
        conn.execute("UPDATE settings SET version=version+1 WHERE id=1")


def backup(path=DB):
    with closing(open_db(path)) as conn:
        return conn.serialize()


