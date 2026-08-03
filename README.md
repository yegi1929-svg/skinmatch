# 스킨매치 (SkinMatch)

RAG 기반 피부 고민 맞춤 화장품 추천 서비스 — 3팀 프로젝트 (2026.07.29 ~ 2026.08.06)

성분 근거(PMID/DOI) 기반으로, 화장품 제품이 내 피부 고민(모공/여드름/미백/주름/붉어짐)에
얼마나 맞는지 매칭 점수로 보여주는 데스크톱 앱입니다.

## 현재 상태

| 구성요소 | 상태 | 담당 |
|---|---|---|
| PySide6 클라이언트 (화면 5개) | ✅ 완료, mock 데이터로 전체 흐름 테스트 가능 | 김예지 |
| MariaDB (회원·상품·즐겨찾기) | ⏳ 미구현 | 원상우 |
| Chroma + RAG 매칭엔진 | ⏳ 미구현 | 고세석 |
| FastAPI 서버 | ⏳ 미구현 | 문정서 |

클라이언트는 서버 없이도 바로 실행되며, API 호출이 실패하면 `core/mock_data.py`로 자동
폴백합니다. 서버가 준비되면 클라이언트 코드 수정 없이 실제 API로 자연스럽게 전환됩니다.

## 실행 방법

```bash
git clone https://github.com/yegi1929-svg/skinmatch.git
cd skinmatch
python3 -m venv venv
source venv/bin/activate   # Windows는 venv\Scripts\activate
pip install -r requirements.txt
python main.py             # mock 데이터로 실행 (DB 없이 화면 흐름만 확인)
```

실 DB·RAG를 붙여서 실행하려면 접속 정보 설정이 먼저 필요하다.

```bash
pip install -r requirements.txt -r rag/requirements.txt -r glue/requirements.txt
cp rag/.env.example rag/.env      # 값은 팀 채널에서 받아 채운다
python -m glue.run
```

**설정할 항목과 의미는 [rag/.env.example](rag/.env.example) 의 주석에 전부 적어 뒀다**
(DB·Chroma·Ollama). 실제 값(사내망 IP·계정·비밀번호)은 저장소에 없으니 팀
채널에서 받는다 — `rag/.env` 는 `.gitignore` 로 제외돼 있어 `git pull` 로는
받아지지 않는다.

## 프로젝트 구조

```
skinmatch/
├── main.py, core/, screens/, resources/, docs/   # 클라이언트 (기존 그대로, 김예지)
│
├── server/                # 신규 — 문정서
│   ├── main.py             FastAPI 앱 + 라우터 뼈대
│   ├── database.py         MariaDB 커넥션
│   ├── models.py           ERD 그대로 SQLAlchemy 모델
│   └── requirements.txt
│
└── rag/                    # 신규 — 고세석(+원상우 데이터)
    ├── build_index.py       성분 지식 → Chroma 인덱싱
    ├── retriever.py         매칭 스코어 계산
    ├── data/                원상우가 만든 성분지식·제품카탈로그 JSON 넣는 곳
    └── requirements.txt
```

## 팀 구성 및 역할

| 역할 | 담당 | 주요 산출물 |
|---|---|---|
| 데이터·큐레이션 + MariaDB 구축 | 원상우 | 성분 지식 데이터, 제품 카탈로그, MariaDB 스키마·데이터 |
| RAG·매칭엔진 | 고세석 | build_index.py, retriever.py, Chroma 인덱스 |
| 백엔드·인증·제품API | 문정서 | FastAPI 서버, API 명세 구현 |
| 프론트엔드·UI | 김예지 | PySide6 화면, 데모 시나리오 |

## 기술 스택

Python 3.12 · PySide6 · FastAPI · MariaDB · Chroma DB · Ollama

## 점수 산정 공식

```
최종 점수 = 기본점수 50 + 긍정 성분 기여도 - 주의 성분 감점  (0~100 범위)
긍정 성분 기여도 = 유사도 × 고민별 가중치 × 성분 중요도
주의 성분 감점   = 주의 문서 유사도 × 민감도 가중치
```

유사도 임계값 0.75 이상만 매칭으로 채택. 가중치 세부 값은 아직 미정 — 팀 실험으로 조정 예정.

### 현재 구현된 공식 (`rag/retriever.py`)

위 설계안은 아직 미적용이다. 지금 동작하는 것은 임베딩 유사도가 아니라 **DB
`rag_documents.concern_type` 완전일치** 기반이다.

```
최종 점수 = 50 + min(긍정성분수 / 전체성분수, 1.0) * 40
              - min(주의성분수 / 전체성분수, 1.0) * 30      (0~100, 반올림)
```

`min(..., 1.0)` clamp 와 `(성분, polarity)` 단위 `GROUP BY` 가 둘 다 있어야
한다 — 빠지면 고민을 여러 개 고른 사용자에게 점수가 100점으로 포화된다.
자세한 이유는 [rag/README.md](rag/README.md) 의 "점수 공식 주의" 참고.

## 일정 (7/29 수 ~ 8/6 목, 토·일 휴무)

| 날짜 | 데이터/DB (원상우) | RAG/매칭 (고세석) | 백엔드 (문정서) | 프론트 (김예지) |
|---|---|---|---|---|
| 7/29 (수) | 데이터 정리 착수, ERD 설계 | Chroma 환경 세팅 | FastAPI 뼈대 | 와이어프레임 |
| 7/30 (목) | 제품 카탈로그·성분표 완성 | 인덱싱 완료 | 로그인/프로필 API | 로그인 화면 |
| 7/31 (금) | MariaDB 생성·데이터 적재 | 매칭 로직 + API화 | 리스트/상세 API | 화면 연결 |
| 8/3 (월) | - | 매칭 API 완성, 정확도 점검 | 정렬/조건부 로직 | 상세 UI |
| 8/4 (화) | 여유일 | 정확도 점검 마무리 | API 통합 | 점수뱃지 UI |
| 8/5 (수) | 전체 통합 · 버그 픽스 (전원) | | | |
| 8/6 (목) | 데모 리허설 · 발표자료 · 제출 (전원) | | | |

## 순서 
1. python main.py 실행 → 홈 화면 — 김예지
2. 로그인/회원가입 팝업 제출 → /api/auth/* → MariaDB(users, skin_profiles) 조회/저장 — 김예지 → 문정서 (DB는 원상우가 만든 것)
3. 카테고리 클릭 → /api/products → MariaDB(products) 조회 → 정렬된 리스트 응답 — 문정서 → 김예지
4. 제품 클릭 → 제품 상세 → /api/products/{id}/analysis 요청 — 김예지 → 문정서
5. 서버가 MariaDB에서 ①사용자 피부프로필 ②이 제품의 성분리스트 조회 — 문정서
6. 서버가 고세석의 retriever.py 호출 (성분리스트+고민 전달) — 문정서 → 고세석
7.[임베딩 단계] 제품의 성분명들을 Ollama 임베딩 모델(nomic-embed-text 등)로 벡터화 — 고세석
8.[검색 단계] 그 벡터로 Chroma에서 유사도 검색 — 미리 저장해둔 "성분 효능 지식" 벡터들과 비교, concern_type 필터 + 유사도 0.75 이상만 채택 — 고세석
9[점수 계산] 매칭된 성분들로 점수 공식 적용 (기본50 + 긍정기여 − 주의감점) — 고세석
10[LLM 생성 단계] 8번에서 검색된 근거 문서(성분 설명 텍스트)만 컨텍스트로 넘겨서, Ollama LLM(생성 모델, 임베딩 모델과는 별개)이 "왜 이 성분이 도움되는지" 한두 줄 자연어 설명을 생성
 — 이때 프롬프트로 "검색된 문맥 밖의 내용은 말하지 마라"고 제한해서 근거 없는 소리 못 하게 막음 — 고세석
11.점수 + 매칭성분 + 생성된 설명 + 근거(PMID/DOI)를 서버가 받아서 MariaDB(analysis_results)에 저장 — 문정서
12. 최종 응답을 클라이언트가 받아서 점수 링·성분 리스트·설명 문구 렌더링 — 김예지
