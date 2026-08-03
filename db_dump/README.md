# db_dump/ — MySQL 스냅샷 (JSON, git 추적 안 됨)

`skinmatch_db`를 통째로 내려받은 정적 JSON. **git에 안 올라간다**
(`.env`/`password_hash` 등 실 데이터를 포함하므로 `.gitignore`에서 `db_dump/`
전체를 제외해 뒀다).

## 구조

테이블당 JSON 파일 하나 + 메타 파일 2개.

| 파일 | 내용 |
|---|---|
| `products.json`, `categories.json`, `product_ingredients.json`, `ingredients.json`, `rag_documents.json` | 카탈로그/근거 데이터 |
| `users.json`, `skin_profiles.json` | 계정 - `password_hash`, `email` 포함 (민감 정보) |
| `favorites.json`, `analysis_results.json` | 현재 비어 있음(0 rows) |
| `_schema.sql` | 전 테이블 `CREATE TABLE` 문 |
| `_manifest.json` | 테이블별 row 수·바이트 수 요약 |

## 필요한 것

- 이 폴더 자체는 아무 의존성도 없다 - 그냥 JSON.
- **직접 사용하는 코드는 지금 없다.** `glue/catalog.py`·`rag/retriever.py`는
  전부 라이브 DB를 SQL로 직접 조회하므로 이 스냅샷을 읽지 않는다.
  오프라인 참고용/백업 용도.

## 다시 받으려면

라이브 DB에 접속 가능한 환경에서 (접속 정보는 `rag/.env` 에서 읽는다,
항목 설명은 [../rag/.env.example](../rag/.env.example)):

```bash
set -a && . ../rag/.env && set +a
mysql -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p "$DB_NAME" -e "SHOW TABLES"
# 또는 aihubdata3/db_dump.py 방식(pymysql로 테이블별 JSON + _schema.sql 생성)을 참고
```

## 주의

라이브 DB는 팀원이 계속 데이터를 바꾸고 있다 - 이 스냅샷은 특정 시점 기준이라
곧 낡는다(예: 이 스냅샷 생성 후 `ingredients`가 3,153건 → 1,510건으로 정리됨).
현재 값이 필요하면 스냅샷 대신 라이브 DB를 조회할 것.
