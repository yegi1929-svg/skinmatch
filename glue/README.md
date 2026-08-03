# glue/ — UI × 실 DB × RAG 접착층

`core/`, `screens/`, `main.py`(원본 UI)와 `rag/retriever.py`(점수·문구 생성),
실 DB(`skinmatch_db`)를 **원본 파일을 하나도 건드리지 않고** 런타임에
이어붙인다. 김예지님이 계속 `screens/`를 push 중이라, 직접 고치면 다음 pull 때
충돌이 나기 때문에 이 방식을 택했다.

```bash
cd "testproject0"
.venv/bin/python -m glue.run          # 앱 실행 (실 DB 연동)
.venv/bin/python -m glue.smoke_test   # GUI 없이 통합 경로 검증
```

## 구조

| 파일 | 역할 |
|---|---|
| `paths.py` | `sys.path`에 프로젝트 루트를 얹고, `rag/.env`를 명시적 경로로 먼저 로드한다(CWD가 달라도 DB 접속정보를 찾도록). 다른 glue 모듈은 전부 이 모듈을 가장 먼저 import 한다. |
| `catalog.py` | `categories`/`products`/`product_ingredients`/`ingredients`를 실 DB에서 직접 SQL로 읽어 UI 스키마로 조립. DB 카테고리명(`"스킨(토너)"`)의 괄호 설명을 떼어 `screens/home_screen.py`가 하드코딩한 4종(`스킨/로션/선크림/폼클렌징`)과 맞춘다. |
| `auth.py` | `users`/`skin_profiles` **읽기 전용** 조회 + bcrypt 비밀번호 검증. 회원가입/쓰기 함수 없음(공유 DB에 안 쓰기로 함). |
| `backend.py` | `core.api_client`의 대체 구현. 로그인은 실 DB 검증, 회원가입·프로필수정은 로컬 세션에만 반영(DB에 안 씀), 점수·근거 성분은 `rag.retriever.compute_score()`를 즉시 호출(빠름, LLM 미사용). |
| `bootstrap.py` | 런타임 조작 3종: ①`sys.modules['core.api_client']`를 `backend`로 치환 ②`LoginDialog._do_login`을 실패 경로가 있는 버전으로 교체 ③상세 화면에 '추천 이유' 라벨을 인스턴스 단위로 끼워 넣고, `generate_reason_text`/`generate_caution_text`(Ollama, 몇 초 걸림)를 백그라운드 스레드로 돌려 Qt 시그널로 안전하게 갱신. |
| `run.py` | 진입점. `install_backend()` → `screens` import → `patch_login()` → `QApplication` → `attach_async_reason()` 순서를 지킨다(순서가 어긋나면 조용히 원본이 뜬다). |
| `smoke_test.py` | Qt 없이 카탈로그 조인·로그인 실패 경로·채점 결과 키를 검증. 디스플레이 없는 환경에서도 실행 가능. |
| `requirements.txt` | 이 폴더 전용 추가 의존성(`bcrypt`) - `core`/`rag`가 요구하는 건 각자 `requirements.txt`에 있다. |

## 필요한 것

- `../requirements.txt` (PySide6, requests) + `../rag/requirements.txt`
  (pymysql, python-dotenv, chromadb) + `glue/requirements.txt` (bcrypt)
- `../rag/.env` - DB 접속정보 (`../rag/README.md` 참고)
- Ollama (선택) - 없어도 앱은 안 죽고, 추천 이유·주의 문구가 DB 원문 그대로만
  보인다(`rag/retriever.py`의 폴백).

## 설치

```bash
cd testproject0
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r rag/requirements.txt -r glue/requirements.txt
```

## 왜 이렇게 만들었나

1. **모듈 치환** - `screens/*.py`의 `from core import api_client`가 그대로
   `backend.py`로 온다. `install_backend()`는 `screens`가 import 되기 전에
   불러야 한다(안 그러면 원본이 이미 import 캐시에 남아 있어 `RuntimeError`).
2. **메서드 교체** - 원본 `LoginDialog._do_login()`은 서버 응답이 무엇이든
   로그인시킨다(실패 경로 없음). 실 DB 비밀번호 검증이 의미가 있으려면 이
   메서드를 통째로 갈아끼워야 한다.
3. **인스턴스 확장** - EXAONE 문장 생성은 몇 초 걸린다. 상세 화면을 열자마자
   DB 원문(즉시) → EXAONE 문장(백그라운드 완료 시 교체) 순서로 보여주려면
   위젯 인스턴스에 라벨을 하나 더 끼우고 `set_product`를 감싸야 한다. 워커
   스레드는 위젯을 직접 만지지 않고 Qt 시그널로만 결과를 넘긴다(Qt 위젯은
   메인 스레드에서만 안전하게 조작 가능).
