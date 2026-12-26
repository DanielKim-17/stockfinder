"""No network, tokens or production account needed."""
from unittest import TestCase, main
from unittest.mock import patch, Mock
import sqlite3
from datetime import date
from account_store import Store
from turso_account import Turso,CloudError


class TestTurso(TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.cloud=Turso("libsql://test.turso.io","test")
        self.enterContext(patch("turso_account.requests.post",self.post))
        self.initial=dict(base="100000.00",slots=9,journal=[])
        self.cloud.initialize(self.initial)

    def post(self,url,json,**kwargs):
        self.assertEqual(url,"https://test.turso.io/v2/pipeline")
        stmt=json["requests"][0]["stmt"]
        cur=self.db.execute(stmt["sql"],[int(a["value"]) if a["type"]=="integer" else a["value"] for a in stmt["args"]])
        rows=[[{"value":str(v)} for v in row] for row in cur.fetchall()]
        result={"rows":rows,"affected_row_count":max(0,cur.rowcount)}
        r=Mock(status_code=200)
        r.json.return_value={"results":[{"type":"ok","response":{"result":result}}]}
        return r

    def test_lifecycle(self):
        one,two=Store(self.cloud),Store(self.cloud)
        trade=dict(action="매수",ticker="AAPL",qty=10,price=100,fee=0,day=date.today())
        one.save(trade=trade)
        with self.assertRaises(CloudError):
            two.save(settings=(50000,5))
        Store(self.cloud).save(trade=dict(trade,qty=12),edit=1)
        sale=dict(trade,action="매도",qty=5,reason="일반 매도")
        Store(self.cloud).save(trade=sale)
        Store(self.cloud).save(trade=sale,edit=2,void=True)
        Store(self.cloud).save(settings=(90000,7))
        self.cloud.initialize(self.initial)
        store=Store(self.cloud)
        self.assertEqual(store.config["slots"],7)
        self.assertEqual([r["qty"] for r in store.entries],["12"])
        with self.assertRaises(ValueError):
            store.save(trade=dict(sale,qty=13))
        self.assertEqual(len(self.cloud.events()),6)
        self.db.deserialize(store.backup())
        self.assertEqual(self.db.execute("SELECT count(*) FROM journal").fetchone()[0],4)

    def test_no_fallback(self):
        with patch("turso_account.requests.post",return_value=Mock(status_code=401)):
            with self.assertRaises(CloudError):
                Store(self.cloud)


if __name__=="__main__":
    main()

