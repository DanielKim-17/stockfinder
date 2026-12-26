"""Single-account Turso event log. Every mutation is one conditional SQL statement."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import tomllib
import requests

SECRET = Path(__file__).resolve().parent / ".streamlit" / "secrets.toml"
URL, TOKEN = "TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN"
CREATE = """CREATE TABLE IF NOT EXISTS surgelab_account_v1 (
    version INTEGER PRIMARY KEY, payload TEXT NOT NULL)"""
READ = "SELECT version,payload FROM surgelab_account_v1 ORDER BY version"
APPEND = """INSERT INTO surgelab_account_v1(version,payload)
    SELECT ?,? WHERE (SELECT MAX(version) FROM surgelab_account_v1)=?"""


class CloudError(ValueError):
    pass


def configured():
    values = os.environ
    if URL not in values and TOKEN not in values and SECRET.exists():
        try:
            values = tomllib.loads(SECRET.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raise CloudError("secrets.toml 설정을 읽지 못했습니다.") from None
    if URL not in values and TOKEN not in values:
        return None
    return Turso(values.get(URL), values.get(TOKEN))


@dataclass(frozen=True)
class Turso:
    url: str
    token: str = field(repr=False)

    def __post_init__(self):
        if not (isinstance(self.url,str) and re.fullmatch(
                r"(?:libsql|https|turso)://[a-zA-Z0-9.-]+\.turso\.io/?",self.url)
                and isinstance(self.token,str) and self.token.isascii()
                and self.token.isprintable() and self.token.strip()):
            raise CloudError("Turso DB URL과 데이터베이스용 토큰을 확인하세요.")

    def execute(self, sql, *args):
        endpoint = "https://" + self.url.split("://")[1].rstrip("/") + "/v2/pipeline"
        params = [dict(type="integer" if isinstance(a,int) else "text",value=str(a)) for a in args]
        body = {"requests":[{"type":"execute","stmt":{"sql":sql,"args":params}},{"type":"close"}]}
        try:
            res = requests.post(endpoint,json=body,headers={"Authorization":"Bearer "+self.token},
                                timeout=(5,20),allow_redirects=False)
            if res.status_code!=200:
                raise CloudError(f"Turso HTTP {res.status_code} 오류입니다. URL과 DB 권한을 확인하세요.")
            item = res.json()["results"][0]
            if item["type"]!="ok":
                raise CloudError("Turso SQL 실행 실패. 전용 테이블과 쓰기 권한을 확인하세요.")
            return item["response"]["result"]
        except (requests.RequestException,KeyError,IndexError,TypeError):
            raise CloudError("Turso 응답을 확인할 수 없습니다. 저장을 재시도하기 전에 새로고침해 내역을 확인하세요.") from None

    def initialize(self, snapshot):
        self.execute(CREATE)
        payload = json.dumps(snapshot,ensure_ascii=False)
        self.execute("INSERT OR IGNORE INTO surgelab_account_v1(version,payload) VALUES (?,?)",
                     0,payload)
        return self.events()

    def events(self):
        try:
            rows = self.execute(READ)["rows"]
            if not rows or any(int(row[0]["value"])!=i for i,row in enumerate(rows)):
                raise ValueError
            return [json.loads(row[1]["value"]) for row in rows]
        except CloudError:
            raise
        except (ValueError,KeyError,IndexError,TypeError):
            raise CloudError("Turso 계좌 이력이 비어 있거나 손상되었습니다. 설정 및 백업을 확인하세요.") from None

    def append(self, version, event):
        result = self.execute(APPEND,version+1,json.dumps(event,ensure_ascii=False),version)
        if result.get("affected_row_count")!=1:
            raise CloudError("다른 화면에서 변경됐거나 저장을 확인하지 못했습니다. 새로고침 후 내역을 확인하세요.")

