"""Use the same SQLite validation and backup format with either storage backend."""
from contextlib import closing
import sqlite3
import portfolio as pf
from turso_account import CloudError


def snapshot(path=pf.DB):
    with closing(pf.open_db(path)) as db:
        db.execute("BEGIN")
        cfg, rows = pf.read(db)
        pf.replay(cfg["base"], rows)
        return dict(base=cfg["base"],slots=cfg["slots"],
                    journal=[list(r) for r in db.execute("SELECT * FROM journal ORDER BY revision")])


class Store:
    def __init__(self, cloud=None):
        self.cloud = cloud
        self.name = "Turso" if cloud else "PC SQLite"
        if not cloud:
            self.config, self.entries = pf.account()
            return
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        pf.schema(self.db)
        try:
            events = cloud.events()
            first = events[0]
            journal = first["journal"] + [e["row"] for e in events[1:] if "row" in e]
            with self.db:
                self.db.executemany("INSERT INTO journal VALUES (?,?,?,?,?,?,?,?,?,?,?)",journal)
                self.db.execute("UPDATE settings SET base=?,slots=?,version=? WHERE id=1",
                    (events[-1]["base"],events[-1]["slots"],len(events)-1))
            self.config,self.entries = pf.read(self.db)
            pf.replay(self.config["base"], self.entries)
        except CloudError:
            raise
        except (KeyError,TypeError,ValueError,sqlite3.Error,ArithmeticError):
            raise CloudError("Turso 계좌 재구성 실패. 원격 이력과 백업을 확인하세요.") from None

    def save(self, **kwargs):
        version = self.config["version"]
        if not self.cloud:
            return pf.save(version, **kwargs)
        with self.db:
            pf.apply_change(self.db, version, **kwargs)
            new,_ = pf.read(self.db)
            event = dict(base=new["base"], slots=new["slots"])
            if kwargs.get("settings") is None:
                event["row"] = list(self.db.execute("SELECT * FROM journal ORDER BY revision DESC LIMIT 1").fetchone())
            self.cloud.append(version,event)

    def backup(self):
        return self.db.serialize() if self.cloud else pf.backup()

