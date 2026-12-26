# SurgeLab · 전략 C
개인용 Streamlit 앱입니다. PC에서 분석한 종가와 후보를 읽고 매수·매도 및 설정을 기존 Turso 계좌에 기록합니다. 한 계좌를 공유하므로 저장소와 앱을 모두 비공개로 제한하세요. 접근 권한이 있는 사용자는 거래를 수정하고 계좌 백업도 받을 수 있습니다.

## 배포
1. 이 폴더의 내용만 비공개 GitHub 저장소 루트에 올립니다. market.sqlite3를 포함하고 PC의 .streamlit, data, MySQL 설정 파일은 제외합니다.
2. Streamlit Community Cloud에서 저장소와 브랜치를 지정합니다. 메인 파일은 app.py, Python은 3.12를 선택합니다.
3. 앱의 Secrets에 PC에서 사용하는 Turso 연결 정보 두 개를 TOML로 등록합니다. 실제 값은 GitHub에 커밋하지 마세요.

```toml
TURSO_DATABASE_URL = ""
TURSO_AUTH_TOKEN = ""
```

4. 앱 열람 권한을 본인으로 제한합니다. 앱을 열어 계좌 저장소가 Turso인지, 시세 기준일과 보유 내역이 맞는지 확인합니다. Turso 연결이 실패하면 계좌 동작을 중단합니다. PC 설정 도구로 초기화한 surgelab_account_v1 테이블이 필요합니다.

## 시세 갱신
PC에서 MySQL 수집을 마친 뒤 SurgeLab 폴더의 Update_Cloud.bat를 실행합니다. 새로 만들어진 GitHub/market.sqlite3만 저장소에 교체해 커밋합니다. GitHub에 자동 전송되지 않습니다. 앱의 다시 읽기 버튼은 배포된 파일만 읽습니다.

최근 252거래일 종가와 과거 연말 종가, 지수 이력, 거래 가능 티커, 후보 최대 20개를 포함합니다. 이전 기간의 일별 고점 추적과 대상 목록 밖 종목의 평가는 제한됩니다. 원본 재무제표, 기관 원장, 실제 보유 및 거래 이력은 포함하지 않습니다. 종가 데이터 공유가 허용되는 범위에서만 배포하세요. 매일 바이너리를 커밋하면 Git 이력이 커질 수 있습니다.

## 테스트
Python 3.11 이상에서 pip install -r requirements.txt 후 python -m unittest test_turso를 실행합니다. 모의 저장소를 사용합니다.
