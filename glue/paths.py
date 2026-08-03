"""sys.path 세팅 + rag/.env 로딩. 다른 glue 모듈은 전부 이 모듈을 먼저 import 한다.

rag/ 는 __init__.py 가 없는 일반 폴더다(팀원이 관리 중이라 손대지 않는다).
PROJECT_ROOT 를 sys.path 에 얹으면 네임스페이스 패키지로 `from rag import
retriever` 가 그대로 동작한다.

retriever.py 의 load_dotenv() 는 인자 없이 호출되어 현재 작업 디렉터리 기준으로
.env 를 찾는다. glue/run.py 를 프로젝트 루트가 아닌 곳에서 실행하면 못 찾을 수
있으므로, retriever 를 import 하기 전에 여기서 rag/.env 경로를 명시해 먼저
로드해 둔다(dotenv 는 기본적으로 이미 설정된 환경변수를 덮어쓰지 않는다).
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
RAG_DIR = PROJECT_ROOT / "rag"

if not (RAG_DIR / "retriever.py").exists():
    raise RuntimeError(f"rag/retriever.py 를 찾을 수 없습니다: {RAG_DIR}")

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(RAG_DIR / ".env")

# .env 가 없으면 retriever 가 host=localhost, user='' 로 접속을 시도해서
# "Access denied for user ..." 라는, 원인과 무관해 보이는 권한 오류로 죽는다.
# 진짜 원인을 바로 알 수 있게 여기서 먼저 막는다.
if not os.getenv("DB_HOST") or not os.getenv("DB_USER"):
    raise RuntimeError(
        f"DB 접속 정보가 없습니다. {RAG_DIR / '.env'} 를 만들어야 합니다.\n"
        f"    cp {RAG_DIR / '.env.example'} {RAG_DIR / '.env'}\n"
        "그리고 DB_HOST / DB_PORT / DB_USER / DB_PASSWORD / DB_NAME 실제 값을\n"
        "팀 채널(Slack/Notion)에서 받아 채워 넣으세요.\n"
        ".env 는 .gitignore 로 제외돼 있어 git pull 로는 받아지지 않습니다."
    )
