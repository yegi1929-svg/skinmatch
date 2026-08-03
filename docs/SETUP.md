# SETUP.md — DB·서버 접속 설정

앱은 접속 정보를 코드에 두지 않는다. 전부 **환경변수**로 읽고, 그 값은
`rag/.env` 파일에서 온다. IP·계정·비밀번호는 저장소에 커밋하지 않는다.

## 1. 처음 clone 했다면

```bash
cp rag/.env.example rag/.env
```

그리고 `rag/.env` 를 열어 값을 채운다. **실제 값은 팀 채널(Slack/Notion)에서
받는다** — `rag/.env` 는 `.gitignore` 로 제외돼 있어 `git pull` 로는 오지 않는다.

값을 안 채우고 앱을 켜면 시작 시점에 이렇게 막힌다.

```
RuntimeError: DB 접속 정보가 없습니다. .../rag/.env 를 만들어야 합니다.
```

이 메시지가 나오면 DB 권한 문제가 아니라 **`.env` 가 없는 것**이다.

## 2. 설정 항목

### MySQL — 필수

| 변수 | 기본값 | 설명 |
|---|---|---|
| `DB_HOST` | (없음) | DB 서버 IP 또는 호스트명. 사내망 주소가 들어간다. **비우면 앱이 안 뜬다.** |
| `DB_PORT` | `3306` | MySQL 포트. 기본 포트면 그대로 둔다. |
| `DB_USER` | (없음) | DB 계정명. **비우면 앱이 안 뜬다.** |
| `DB_PASSWORD` | (없음) | DB 비밀번호. |
| `DB_NAME` | `skinmatch_db` | 스키마명. 바꿀 일 없다. |

```ini
DB_HOST=<팀채널에서받은IP>       # 예: 사내망 사설 IP. 따옴표 없이 값만.
DB_PORT=3306
DB_USER=<팀채널에서받은계정>
DB_PASSWORD=<팀채널에서받은비밀번호>
DB_NAME=skinmatch_db
```

`DB_HOST` / `DB_USER` 두 개만 앱 시작 시점에 검사한다([../glue/paths.py](../glue/paths.py)).
나머지는 실제 접속을 시도할 때 MySQL 쪽 오류로 드러난다.

### Chroma 벡터 DB — 선택

유사 상담 사례 추천에만 쓴다. 설정이 틀려도 앱은 죽지 않고 해당 항목만 비어서
나온다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `CHROMA_HOST` | (빈 값) | **비워두면 로컬 파일 모드**, 채우면 팀 서버 접속 모드. |
| `CHROMA_PORT` | `8000` | 서버 모드일 때만 쓴다. |
| `CHROMA_DB_PATH` | 저장소 루트의 `chroma_db/` | 로컬 파일 모드에서 폴더를 다른 곳에 뒀을 때만 채운다. |

**모드 두 가지 — `CHROMA_HOST` 하나로 갈린다:**

```ini
# (A) 로컬 파일 모드 — 저장소 루트의 chroma_db/ 폴더를 직접 연다
CHROMA_HOST=

# (B) 팀 서버 모드 — Chroma 서버에 HTTP로 붙는다
CHROMA_HOST=<Chroma서버IP>      # 스킴(http://) 없이 호스트만
CHROMA_PORT=8000
```

`chroma_db/` 폴더(약 489MB)는 GitHub 100MB 제한을 넘어서 커밋하지 않는다.
로컬 파일 모드로 쓰려면 폴더를 따로 받아 저장소 루트에 두어야 한다.

> **주의 — 두 파일의 기본값이 다르다.**
> [../rag/retriever.py](../rag/retriever.py) 는 `CHROMA_HOST` 기본값이 빈 문자열(로컬 파일 모드)이고,
> [../rag/chroma_client.py](../rag/chroma_client.py) 는 `"localhost"`(서버 모드)다. `.env` 에
> `CHROMA_HOST` 를 명시해 두면 둘 다 같은 곳을 보게 되므로, 비워둘 생각이더라도
> 줄 자체는 남겨두는 편이 낫다.

### Ollama — 선택

자연어 추천 문구 생성용. 꺼져 있어도 앱은 죽지 않고 DB 원문 나열로 대체된다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `OLLAMA_HOST` | `http://localhost:11434` | **스킴(`http://`)까지 포함한 URL**이다. IP만 쓰면 안 된다. |
| `EMBED_MODEL` | `bge-m3` | 임베딩 모델(1024차원). |
| `CHAT_MODEL` | `exaone3.5:7.8b` | 문장 생성 모델. |

```bash
ollama serve
ollama pull bge-m3
ollama pull exaone3.5:7.8b
```

## 3. 설정이 맞는지 확인

```bash
# DB 연결만 확인
.venv/bin/python -c "
import sys; sys.path.insert(0,'.')
from glue import paths
from rag import retriever
c = retriever.get_db_connection(); c.close()
print('DB 연결 OK')
"

# 전체 확인 (DB + 점수 계산 + 화면 조립)
.venv/bin/python -m glue.smoke_test     # '모두 통과' 가 나와야 한다

# 앱 실행
.venv/bin/python -m glue.run
```

## 4. 증상별 원인

| 증상 | 원인 | 조치 |
|---|---|---|
| `RuntimeError: DB 접속 정보가 없습니다` | `rag/.env` 가 없거나 `DB_HOST`/`DB_USER` 가 빈 값 | 1번 항목대로 `.env` 생성 |
| `Access denied for user 'x'@'y' (1045)` | 계정·비밀번호가 틀림 | `DB_USER`/`DB_PASSWORD` 확인 |
| `Can't connect to MySQL server` / `timed out` | 사내망 밖이거나 IP·포트가 틀림 | VPN·사내망 연결, `DB_HOST`/`DB_PORT` 확인 |
| 추천 문구가 `... DB에 기록되어 있습니다` 같은 나열 | Ollama 가 꺼져 있음 | `ollama serve` |
| 유사 사례가 항상 비어 있음 | Chroma 폴더 없음 또는 서버 다운 | `CHROMA_HOST` 확인 / `chroma_db/` 폴더 배치 |

## 5. 하지 말 것

- `rag/.env` 를 커밋하지 마라. 사내망 IP·비밀번호가 들어 있다.
- IP·계정을 코드나 README 에 직접 적지 마라. `.env` 로만 관리한다.
- `chroma_db/`, `*.sql`, `db_dump/*` 를 커밋하지 마라 (`.gitignore` 로 막혀 있다).
- 접속 정보는 git 이 아니라 팀 채널로 공유한다.
