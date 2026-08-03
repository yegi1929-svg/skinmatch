"""
Chroma 벡터 DB 접속 - IP/포트를 코드에 직접 쓰지 않고 .env 에서 읽는다.

이 파일을 GitHub 에 올려도 사내망 IP 는 노출되지 않는다. 실제 값은 .env 에만
있고, .env 는 .gitignore 로 제외돼 있다(레포 루트의 .env.example 참고).

사용법:
    from rag.chroma_client import get_client, get_collection

    client = get_client()
    col = get_collection("ingredients")   # embedding_function=None 으로 연다
"""

from __future__ import annotations

import os

import chromadb
from dotenv import load_dotenv

load_dotenv()  # .env 가 있으면 읽어서 os.environ 에 채운다. 없으면 조용히 무시.

CHROMA_HOST = os.environ.get("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.environ.get("CHROMA_PORT", "8000"))

_client = None


def get_client() -> chromadb.HttpClient:
    """프로세스당 한 번만 연결한다."""
    global _client
    if _client is None:
        _client = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
    return _client


def get_collection(name: str):
    """embedding_function=None 필수 - 안 하면 Chroma 가 기본 384차원 모델로
    재임베딩을 시도해서 bge-m3(1024차원) 벡터와 어긋난다."""
    return get_client().get_collection(name, embedding_function=None)
