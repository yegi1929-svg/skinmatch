# chroma_db/ — 로컬 벡터 DB (git 추적 안 됨)

BGE-M3(1024차원, cosine)로 임베딩한 컬렉션 4개. `aihubdata3/chroma_db`를
그대로 복사해 온 것 - sqlite 파일 하나가 GitHub 100MB 제한을 넘어서 git으로는
못 받으므로 `.gitignore`에서 제외돼 있다.

## 구조

| 컬렉션 | 건수 | 내용 |
|---|---:|---|
| `02_qa` | 8,927 | 문제성피부 메이크업추천 QA 케이스 |
| `03_qa` | 26,629 | 스킨케어 성분효능추천 케이스 + 단계별 청크 |
| `bibliography` | 3,082 | 참고문헌·지식자료 카탈로그 |
| `ingredients` | 2,465 | 화장품 원료·성분 사전 (AIHub 원본 - `skinmatch_db.ingredients`와는 다른, 더 큰 별도 데이터) |

## 필요한 것

- `chromadb` (`rag/requirements.txt`)
- 이 폴더 대신 팀 Chroma 서버로 붙일 수도 있다 - `rag/.env` 의 `CHROMA_HOST` /
  `CHROMA_PORT` 로 결정한다. 비워두면 이 폴더를 파일로 직접 연다. 폴더를 다른
  위치에 뒀으면 `CHROMA_DB_PATH` 로 알려준다. 항목별 설명은
  [../rag/.env.example](../rag/.env.example) 주석 참고.
- 조회 시 반드시 `embedding_function=None`을 넘길 것 - 안 그러면 Chroma
  기본 ONNX(384차원) 임베더가 붙어서 여기 저장된 1024차원 BGE-M3 벡터와
  차원이 안 맞아 검색이 조용히 깨진다.
- 쓰는 쪽(`rag/retriever.py`의 `get_context_explanation`)은 Ollama `bge-m3`로
  질의를 임베딩해서 `03_qa`만 조회한다. 나머지 3개 컬렉션은 이 프로젝트
  코드에서 아직 안 쓰인다.

## 다시 만들려면

이 폴더는 원본을 복사한 것이라 여기서 직접 재생성하지 않는다. 원본은
`aihubdata3/chroma_index.py` + `aihubdata3/build_chroma_index.py`가
관리한다 - 인덱스를 새로 만들거나 갱신해야 하면 그쪽에서 하고 다시 복사해
올 것.
