# cromadb3

스킨매치 RAG용 Chroma 벡터 DB + 읽기 전용 조회/검증 도구.

BGE-M3(1024차원)로 임베딩한 화장품 성분·QA 케이스·참고문헌 데이터가 4개
컬렉션으로 들어 있다. `chroma_index.py` 하나로 조회·검색·무결성 검증을 다 한다.

| 컬렉션 | 건수 | 내용 |
|---|---:|---|
| `02_qa` | 8,927 | 문제성피부 메이크업추천 QA 케이스 |
| `03_qa` | 26,629 | 스킨케어 성분효능추천 케이스 + 단계별 청크 |
| `bibliography` | 3,082 | 참고문헌·지식자료 카탈로그 |
| `ingredients` | 2,465 | 화장품 원료·성분 사전 |

거리 함수는 cosine, 임베딩 모델은 bge-m3 (1024차원, 정규화됨).

## 시작하기

```bash
pip install -r requirements.txt
cp .env.example .env
```

`.env`를 열어 아래 둘 중 하나를 고른다. **어느 쪽을 골라도 `chroma_index.py`
코드는 그대로다** — 접속 방식은 전부 `.env`가 결정한다.

### 방법 A. 팀 서버에 원격 접속 (추천 — 데이터 사본 불필요)

사내망(10.10.10.x)에 연결된 상태에서 `.env`에 다음을 채운다. 실제 IP는
Slack/Notion 등 팀 채널로 별도 공유받는다 (여기 README·git에는 올리지 않음).

```
CHROMA_HOST=<사내망 IP>
CHROMA_PORT=8000
```

```bash
python chroma_index.py --stats
```

### 방법 B. 로컬 사본으로 접속

`CHROMA_HOST`를 비워두면 이 폴더 옆의 `chroma_db/`를 파일로 직접 연다.
`chroma_db/`는 sqlite3 파일 하나가 GitHub 100MB 제한을 넘어서 **git으로는
못 받는다** — 팀 채널(사내 공유폴더, USB 등)로 따로 전달받아 이 리포와 같은
위치에 풀어야 한다.

```bash
python chroma_index.py --stats
```

## 사용법

```bash
# 컬렉션 현황 (건수, 거리함수)
python chroma_index.py --stats

# 무결성 검증 - 구조 검사 + bge-m3로 재임베딩해서 저장된 벡터와 코사인 대조
# (Ollama 가 떠 있고 bge-m3 모델이 설치돼 있어야 함: ollama pull bge-m3)
python chroma_index.py --verify

# 재임베딩 없이 구조만 빠르게 (건수/차원/정규화/자기질의)
python chroma_index.py --verify --structural

# 컬렉션당 검증 샘플 수 조정 (기본 5)
python chroma_index.py --verify --sample 20

# 자연어로 검색
python chroma_index.py --search "모공이 넓고 각질이 잘 일어나요" --only 02_qa -k 3

# id로 한 건 조회 (전체 메타데이터까지 출력)
python chroma_index.py --get "03_ingredient:NIACINAMIDE" --only ingredients

# 컬렉션 앞부분 훑어보기
python chroma_index.py --peek
```

`--host` / `--port` / `--path` 플래그로 `.env` 설정을 그때그때 덮어쓸 수도
있다 (예: `--host <사내망 IP>`).

## 라이브러리로 쓰기

```python
from chroma_index import open_index

idx = open_index()  # .env 설정을 그대로 따른다 (로컬/원격 자동 판단)
for hit in idx.search("02_qa", "30대 복합성 피부 모공", k=5):
    print(hit.score, hit.id, hit.document[:60])
```

`Hit`은 `id`, `document`, `metadata`(리스트/딕트 필드는 JSON에서 복원됨),
`distance`, `score`(=1-distance, 코사인 유사도)를 갖는다.

## 무결성 검증이 확인하는 것

1. **구조** — 건수, 거리함수(cosine), 벡터 차원(1024), 벡터 정규화 여부,
   자기질의(저장된 벡터로 조회하면 자기 자신이 1위로 나오는지)
2. **재임베딩 대조** — 저장된 본문(document)을 지금의 bge-m3로 다시
   임베딩해서 저장된 벡터와 코사인 유사도를 잰다. 색인 당시 모델과 지금
   모델이 실제로 같은 벡터를 내는지 확인하는 단계로, 1.0이 안 나오면
   모델 버전이나 정규화가 어긋난 것이다.

## 보안 참고

- Chroma 서버(방법 A)는 **인증이 없다**. 사내망 안에서 IP만 알면 누구나
  읽고 쓸 수 있으니, IP는 이 리포에 절대 커밋하지 말고 팀 채널로만 공유한다.
- `chroma_db/`, `.env`는 `.gitignore`로 제외돼 있다. `git status`로 실제
  커밋되는 파일에 IP·경로가 안 섞였는지 항상 확인한다.
- 이 리포는 읽기 전용 도구만 담는다 — 인덱스를 새로 만들거나 갱신하는
  코드(`build_chroma_index.py`)는 별도 관리한다.
