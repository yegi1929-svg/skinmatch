# rag/ — 매칭 점수 계산 + 추천/주의 문구 생성

DB(`skinmatch_db`)를 직접 SQL로 조회해 제품×사용자 매칭 점수를 내고, 근거
문서(`rag_documents.description`)만 바탕으로 자연어 추천 이유·주의 문구를
생성한다.

## 구조

`retriever.py` 하나뿐.

| 함수 | 역할 |
|---|---|
| `get_db_connection()` | `.env`의 DB 접속정보로 pymysql 커넥션 생성 |
| `get_product_name(product_id)` | 제품명 조회 |
| `compute_score(product_id, user_concerns)` | **핵심 점수 로직.** `product_ingredients` × `ingredients` × `rag_documents`를 조인해 `concern_type`이 일치하는 성분을 positive/caution으로 나누고, `50 + (긍정비율)*40 - (주의비율)*30`으로 점수를 낸다. DB 조회만 하므로 즉시 응답(빠름). 성분 하나가 여러 `concern_type` 문서를 갖기 때문에 `(성분, polarity)` 단위로 `GROUP BY` 해서 중복 행을 없애고, 비율은 `1.0`으로 clamp 한다(아래 "점수 공식 주의" 참고). 각 성분에 `rag_documents.source_title`을 `evidence` 로 함께 담아 돌려준다. |
| `get_context_explanation(user_profile)` | (보너스) Ollama `bge-m3`로 프로필 문장을 임베딩해 Chroma `03_qa` 컬렉션에서 유사 사례 3건을 덧붙인다. 실패해도 예외 없이 빈 리스트. |
| `_chroma_client()` | `CHROMA_HOST`가 채워져 있으면 팀 서버로 `HttpClient` 접속, 비어 있으면 `../chroma_db/`를 `PersistentClient`로 직접 연다. `get_context_explanation()`이 이 함수만 갈아끼우면 되므로 나머지 코드는 접속 방식과 무관하다. |
| `generate_reason_text` / `generate_caution_text` | Ollama `exaone3.5:7.8b`로 `compute_score`가 찾은 근거 문서**만** 컨텍스트로 넘겨 1~2문장 자연어를 생성한다. 근거 밖 내용을 지어내지 않도록 시스템 프롬프트로 제한. Ollama 호출 실패 시 성분명 나열 폴백으로 대체(절대 예외를 던지지 않음). **3번째 인자 `user_profile`을 반드시 넘겨야 한다** - 안 넘기면 프롬프트에 "정보 없음"이 들어가서 모델이 "사용자 프로필 정보가 없으므로…"라는 변명을 사용자 화면에 출력한다. |
| `analyze(product_id, user_profile)` | 위 전부를 묶어 `{score, positive_ingredients, caution_ingredients, reason_text, caution_text, extra_context, disclaimer}` 반환. |

## 필요한 것

- `requirements.txt`: `pymysql`, `python-dotenv`, `chromadb`, `numpy`
  (`numpy`는 같은 폴더의 `chroma_client.py`가 쓴다)
- `.env` (커밋 안 됨): `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`.
  `cp .env.example .env` 후 값을 채운다 — 항목별 설명은 `.env.example` 주석에
  있고, 실제 값(사내망 IP·계정·비밀번호)은 팀 채널에서 받는다.
- **Ollama가 떠 있어야 함** (없어도 앱은 안 죽고 폴백 문구로 대체됨).
  접속 대상·모델은 `.env` 의 `OLLAMA_HOST`/`EMBED_MODEL`/`CHAT_MODEL` 로만
  바꾼다(코드 수정 불필요). 자세한 내용은 아래 "Ollama 설정" 참고.
- Chroma 벡터 DB (보너스 기능, 둘 중 하나) - `.env`의 `CHROMA_HOST`로 결정:
  - `CHROMA_HOST`를 채우면 `CHROMA_PORT`(기본 8000)로 팀 서버에 접속
  - 비워두면 `../chroma_db/`를 파일로 직접 연다
  - 둘 다 실패해도(서버 다운, 폴더 없음) 예외 없이 빈 리스트를 반환하고 넘어간다

## Ollama 설정

```ini
OLLAMA_HOST=http://localhost:11434
EMBED_MODEL=bge-m3
CHAT_MODEL=exaone3.5:7.8b
```

### 내 컴퓨터의 Ollama 쓰기 (기본)

같은 컴퓨터에 설치했으면 위 값 그대로 두고 모델만 받으면 된다.

```bash
ollama pull bge-m3            # 임베딩 (1.2GB)
ollama pull exaone3.5:7.8b    # 문장 생성 (4.8GB)
ollama serve                  # 서비스로 이미 떠 있으면 생략
ollama list                   # 두 모델이 보이면 준비 완료
```

`bge-m3` 는 태그를 생략해도 Ollama 가 `bge-m3:latest` 로 붙인다.

### 팀 Ollama 서버에 붙기 (클라이언트 쪽)

모델을 내 컴퓨터에 받지 않고, 팀원이 띄워둔 Ollama 를 그대로 쓸 수 있다.
`.env` 한 줄만 바꾸면 되고 코드는 손댈 필요 없다.

```ini
OLLAMA_HOST=http://<서버IP>:11434
EMBED_MODEL=bge-m3
CHAT_MODEL=exaone3.5:7.8b
```

`<서버IP>` 와 실제 접속 여부는 팀 채널에서 확인한다. 붙는지 먼저 확인:

```bash
curl http://<서버IP>:11434/api/tags     # 모델 목록이 JSON 으로 오면 성공
```

`Connection refused` 가 나오면 서버 쪽이 `127.0.0.1` 에만 바인딩된 상태다 —
아래 "서버로 띄우기" 를 서버 관리자에게 전달한다.

`EMBED_MODEL`/`CHAT_MODEL` 은 서버에 그 모델이 있어야 하므로 위 값을 그대로 쓴다.

---

## 내 컴퓨터를 팀 Ollama 서버로 띄우기 (호스팅)

GPU 있는 컴퓨터 한 대에만 모델을 두고 팀 전체가 쓰는 구성. 모델 파일이
4.8GB + 1.2GB 라 각자 받는 것보다 이게 낫다.

### 1. 모델 준비

```bash
ollama pull bge-m3
ollama pull exaone3.5:7.8b
ollama list
```

### 2. 바인딩 주소 변경 — 이게 핵심

Ollama 는 기본적으로 `127.0.0.1:11434` 에만 바인딩되어 **외부에서 절대 접속되지
않는다.** 현재 상태 확인:

```bash
ss -tlnp | grep 11434
# 127.0.0.1:11434  → 외부 접속 불가 (변경 필요)
# 0.0.0.0:11434    → 외부 접속 가능
```

`ollama serve` 를 손으로 띄운 경우라면 환경변수만 주면 된다.

```bash
OLLAMA_HOST=0.0.0.0:11434 ollama serve
```

**systemd 서비스로 도는 경우**(Linux 기본 설치는 이쪽이다. `systemctl is-active
ollama` 가 `active` 면 해당) 위 방법은 안 먹는다. drop-in override 를 만든다.
패키지가 설치한 `ollama.service` 를 직접 고치지 않는 게 중요하다 — 직접 고치면
ollama 를 업그레이드할 때 덮여서 원인 모를 접속 실패로 돌아온다.

```bash
sudo mkdir -p /etc/systemd/system/ollama.service.d
sudo tee /etc/systemd/system/ollama.service.d/override.conf >/dev/null <<'CONF'
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
CONF
sudo systemctl daemon-reload
sudo systemctl restart ollama
```

적용 확인:

```bash
ss -tlnp | grep 11434          # 0.0.0.0:11434 로 바뀌어야 한다
systemctl show ollama -p Environment | tr ' ' '\n' | grep OLLAMA_HOST
```

### 3. 서버 IP 확인 — 팀원에게 알려줄 값

```bash
ip -4 -o addr show scope global | awk '{print $2": "$4}'
ip route get 1.1.1.1 | head -1          # 실제 통신에 쓰이는 IP (src 뒤)
```

`virbr0`(libvirt), `lxdbr0`(LXD), `docker0` 는 가상 브리지라 팀원이 붙을 수 없다.
**물리 인터페이스(`eno1`, `enp*`, `wlan0` 등)의 IP** 를 알려줘야 한다.

### 4. 방화벽 열기

```bash
sudo ufw status                                   # inactive 면 이 단계 생략
sudo ufw allow from <사내망대역> to any port 11434 proto tcp
```

`sudo ufw allow 11434` 로 전체 공개하지 말고 **사내망 대역으로 좁힌다**(아래 주의).

### 5. 팀원 쪽에서 확인

```bash
curl http://<서버IP>:11434/api/tags
```

### 주의 — Ollama 에는 인증이 없다

`0.0.0.0` 으로 열면 그 네트워크에서 **누구나 인증 없이** 이 컴퓨터의 모델과
GPU 를 쓸 수 있고, 모델 삭제(`DELETE /api/delete`)까지 가능하다. 그래서

- 사내망/VPN 안에서만 열고, 공인 IP 에 그대로 노출하지 않는다.
- 방화벽은 포트 전체 개방이 아니라 사내망 대역으로 좁힌다.
- 공개망에 내보내야 하면 Ollama 를 직접 노출하지 말고 인증 붙은 리버스 프록시
  (nginx basic auth 등) 뒤에 둔다.

### 서버가 죽어도 앱은 안 죽는다

`OLLAMA_HOST` 가 응답하지 않으면 `retriever.py` 가 폴백 문구로 대체하고 넘어간다.
점수·성분·근거는 DB 에서 오므로 그대로 나온다. 즉 Ollama 서버는 **문장 품질만**
담당한다.

### 모델을 바꾸지 말아야 하는 이유

**`EMBED_MODEL` — 차원이 맞아야 한다.** `../chroma_db/` 에 저장된 벡터가
1024차원 BGE-M3 다. 다른 임베딩 모델은 차원이 달라서(예: `nomic-embed-text` 768)
유사 사례 검색이 **예외 없이 조용히** 빈 결과를 낸다.

**`CHAT_MODEL` — exaone 만 쓴다.** thinking 모델은 이 코드에서 동작하지 않는다.
응답이 `message.content` 가 아니라 `message.thinking` 으로 오는데
`retriever.py` 는 `content` 만 읽으므로 빈 문자열을 받고 폴백으로 떨어진다.

| 모델 | 실측 결과 |
|---|---|
| `exaone3.5:7.8b` | 약 30초, 프로필·성분을 반영한 정상 문장 |
| `qwen3.5:4b` | 37초 후 폴백 문구. 재시도 시 300초 타임아웃 |

파라미터가 작으면 빠를 것 같지만 실제로는 더 느리고 결과도 안 나온다.

### 확인 명령

```bash
curl -s http://localhost:11434/api/tags | grep -o '"name":"[^"]*"'   # 설치된 모델
cd .. && .venv/bin/python -c "
import sys, json, urllib.request; sys.path.insert(0,'.')
from glue import paths
from rag import retriever
req = urllib.request.Request(f'{retriever.OLLAMA_HOST}/api/embed',
    data=json.dumps({'model': retriever.EMBED_MODEL, 'input': ['테스트']}).encode(),
    headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(req, timeout=60) as r:
    print(retriever.EMBED_MODEL, len(json.load(r)['embeddings'][0]), '차원 (1024 여야 함)')
"
```
## 점수 공식 주의

분자(매칭된 문서 수)와 분모(제품의 전체 성분 수)의 단위가 원래 어긋나 있었다.
성분 1개가 고민별로 여러 `rag_documents` 행을 갖기 때문에, `GROUP BY` 없이 세면
고민을 여러 개 고른 사용자에게 비율이 1을 넘어 **대부분 제품이 100점으로 포화**
된다(고민 5개 선택 시 25개 중 22개가 100점이었다). 그래서

1. `(성분, polarity)` 단위 `GROUP BY` 로 성분당 1행만 남기고,
2. 그래도 남는 초과를 막기 위해 비율을 `min(비율, 1.0)` 으로 clamp 한다.

clamp 를 빼면 긍정 기여가 상한을 넘겨서 **주의 성분 감점이 아예 반영되지 않는다.**
공식을 수정할 때 이 두 가지를 같이 유지해야 한다.

## 단독 실행

```bash
cd rag
python retriever.py          # __main__ 샘플 - p_001 제품, 모공 고민으로 analyze() 호출 후 JSON 출력
```

## 사용하는 곳

[../glue/backend.py](../glue/backend.py)가 `compute_score()`를 즉시 호출해
화면에 보여주고, [../glue/bootstrap.py](../glue/bootstrap.py)가
`generate_reason_text`/`generate_caution_text`(Ollama, 몇 초 걸림)를 백그라운드
스레드로 돌려 자연어 문구로 교체한다.
