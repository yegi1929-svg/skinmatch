"""
chroma_db/ 를 읽기 전용으로 여는 인덱스. 로컬 사본과 팀 공유 서버 양쪽 다 쓸 수 있다.

두 가지 접속 모드가 있고, 아무 코드도 고칠 필요 없이 .env 만으로 전환된다.

  local  (기본)  이 폴더 옆의 chroma_db/ 를 파일로 직접 연다 (PersistentClient).
                 이 리포를 clone 한 다음, chroma_db/ 를 팀 채널(USB/사내
                 공유폴더 등)로 따로 전달받아 이 자리에 두면 된다. chroma_db
                 안의 sqlite3 파일이 GitHub 100MB 제한을 넘기 때문에 git으로는
                 못 받는다.

  remote        .env 에 CHROMA_HOST 를 설정하면 사내망에 떠 있는 Chroma 서버로
                 접속한다(HttpClient). chroma_db/ 사본이 없어도 되고, 여러
                 사람이 항상 같은(최신) 데이터를 본다.

어느 모드든 이 파일 자체는 바뀌지 않는다 - IP·경로는 전부 .env 에서 읽으므로
GitHub 에 올려도 그대로다. .env 는 .gitignore 로 제외되고, 커밋되는 건
값이 비어있는 .env.example 뿐이다.

컬렉션은 반드시 embedding_function=None 으로 연다. 이걸 빼면 Chroma 가 기본
ONNX 모델(384차원)을 내려받아 우리 1024차원 bge-m3 벡터와 차원이 어긋나고
검색이 조용히 망가진다. 질의 벡터는 Ollama 의 bge-m3 에서 직접 만들어 넘긴다.

무결성 검증(--verify)은 두 단계다.
  1) 구조 검사 - Ollama 없이 돈다. 건수/차원/벡터 노름/자기질의 순위.
  2) 재임베딩 대조 - 저장된 본문을 지금의 bge-m3 로 다시 임베딩해 저장된
     벡터와 코사인을 잰다. 색인 당시 모델과 지금 모델이 같은지를 본다.

사용법:
    cp .env.example .env        # 처음 한 번, 접속 정보 채우기

    python chroma_index.py --stats
    python chroma_index.py --verify                    # 컬렉션당 5건 재임베딩
    python chroma_index.py --verify --sample 20
    python chroma_index.py --verify --structural       # Ollama 없이 구조만
    python chroma_index.py --search "모공이 넓어요" --only 02_qa -k 3
    python chroma_index.py --get 03_ingredient:NIACINAMIDE --only ingredients

다른 코드에서 쓸 때:
    from chroma_index import open_index
    idx = open_index()
    for hit in idx.search("02_qa", "30대 복합성 피부 모공", k=5):
        print(hit.score, hit.id, hit.document[:60])

환경변수 (.env 로 설정, README 참고):
    CHROMA_HOST  설정하면 원격 서버로 접속. 비어있으면 로컬 chroma_db/ 사용
    CHROMA_PORT  (기본 8000)
    CHROMA_PATH  로컬 모드일 때 chroma_db 경로 (기본: 이 스크립트 옆 chroma_db)
    OLLAMA_HOST  (기본 http://localhost:11434)
    EMBED_MODEL  (기본 bge-m3)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field

import numpy as np
from dotenv import load_dotenv

load_dotenv()  # .env 가 있으면 os.environ 에 채운다. 없으면 조용히 무시하고 기본값 사용.

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

CHROMA_HOST = os.environ.get("CHROMA_HOST", "").strip()
CHROMA_PORT = int(os.environ.get("CHROMA_PORT", "8000"))
CHROMA_PATH = os.environ.get("CHROMA_PATH", os.path.join(SCRIPT_DIR, "chroma_db"))

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")

EMBED_DIM = 1024

# 재임베딩 코사인이 이 값 아래면 실패로 본다. bge-m3 는 결정적이므로 정상이면
# float32 반올림 오차 수준(1e-6)까지 붙는다. 1e-3 이나 벌어지면 모델이 다르다.
COSINE_TOLERANCE = 0.999

# 저장 벡터는 정규화되어 있어야 한다(코사인 거리 = 1 - 유사도 가정의 전제).
NORM_TOLERANCE = 1e-3

# build_chroma_index.py 의 SOURCES 와 같은 이름·순서다. (원본 jsonl 은 이
# 리포에 없으므로 건수 대조는 하지 않는다 - README 참고)
COLLECTIONS = [
    ("02_qa", "문제성피부 메이크업추천 QA 케이스"),
    ("03_qa", "스킨케어 성분효능추천 케이스 + 단계별 청크"),
    ("bibliography", "참고문헌·지식자료 카탈로그"),
    ("ingredients", "화장품 원료·성분 사전"),
]

COLLECTION_NAMES = [name for name, _ in COLLECTIONS]


# ---------------------------------------------------------------------------
# Ollama (bge-m3 임베딩)
# ---------------------------------------------------------------------------

def _post_json(url: str, payload: dict, timeout: int) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_ollama() -> None:
    try:
        with urllib.request.urlopen(f"{OLLAMA_HOST}/api/version", timeout=5) as r:
            json.loads(r.read())
    except Exception as e:
        raise RuntimeError(
            f"Ollama({OLLAMA_HOST}) 에 연결할 수 없습니다: {e}\n"
            "`ollama serve` 가 떠 있는지, .env 의 OLLAMA_HOST 가 맞는지 확인하세요."
        )


def embed(text: str) -> np.ndarray:
    """단건 임베딩. 정규화해서 돌려주므로 내적이 곧 코사인이다."""
    return embed_batch([text])[0]


def embed_batch(texts: list[str]) -> np.ndarray:
    """(n, 1024) 정규화 행렬. Ollama /api/embed 는 배치 입력을 받는다."""
    if not texts:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)
    try:
        body = _post_json(f"{OLLAMA_HOST}/api/embed",
                          {"model": EMBED_MODEL, "input": texts}, timeout=300)
    except urllib.error.URLError as e:
        raise RuntimeError(f"임베딩 호출 실패({EMBED_MODEL}): {e}")
    vecs = np.asarray(body["embeddings"], dtype=np.float32)
    if vecs.ndim != 2 or vecs.shape[1] != EMBED_DIM:
        raise RuntimeError(
            f"{EMBED_MODEL} 이 {vecs.shape} 를 돌려줬습니다. (n, {EMBED_DIM}) 이어야 합니다."
        )
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / (norms + 1e-9)


# ---------------------------------------------------------------------------
# 조회 결과
# ---------------------------------------------------------------------------

@dataclass
class Hit:
    """검색 결과 한 건."""
    id: str
    document: str
    metadata: dict
    distance: float
    collection: str

    @property
    def score(self) -> float:
        """코사인 유사도. Chroma 의 cosine 거리는 1 - 유사도다."""
        return 1.0 - self.distance


@dataclass
class CollectionStat:
    name: str
    description: str
    count: int
    space: str | None


@dataclass
class CheckResult:
    """검사 한 항목. ok=None 은 '판정 못 함'(건너뜀)이다."""
    name: str
    ok: bool | None
    detail: str


@dataclass
class CollectionReport:
    name: str
    checks: list[CheckResult] = field(default_factory=list)

    def add(self, name: str, ok: bool | None, detail: str) -> None:
        self.checks.append(CheckResult(name, ok, detail))

    @property
    def failed(self) -> list[CheckResult]:
        return [c for c in self.checks if c.ok is False]

    @property
    def ok(self) -> bool:
        return not self.failed


# ---------------------------------------------------------------------------
# 메타데이터 복원
# ---------------------------------------------------------------------------

def parse_metadata(meta: dict, keep_joined: bool = False) -> dict:
    """flatten_metadata 가 문자열로 눌러 담은 리스트/딕트를 되돌린다.

    build_chroma_index.py 는 Chroma 가 스칼라만 받기 때문에 리스트·딕트를
    JSON 문자열로 저장하고, 리스트는 "<키>_joined" 에 사람이 읽을 사본을 하나
    더 둔다. 여기서는 JSON 쪽을 되살리고 파생 사본은 기본적으로 버린다.
    """
    out: dict = {}
    for key, value in (meta or {}).items():
        if key.endswith("_joined") and not keep_joined:
            continue
        if isinstance(value, str):
            stripped = value.lstrip()
            if stripped[:1] in ("[", "{"):
                try:
                    out[key] = json.loads(value)
                    continue
                except json.JSONDecodeError:
                    pass    # JSON 처럼 생겼지만 아닌 본문 - 원문 그대로 둔다
        out[key] = value
    return out


# ---------------------------------------------------------------------------
# 인덱스
# ---------------------------------------------------------------------------

class ChromaIndex:
    """chroma_db 컬렉션들을 읽기 전용으로 감싼다. 로컬/원격 둘 다 지원한다."""

    def __init__(self, path: str = CHROMA_PATH,
                host: str | None = None, port: int | None = None):
        host = CHROMA_HOST if host is None else host
        port = CHROMA_PORT if port is None else port

        try:
            import chromadb
        except ImportError as e:
            raise RuntimeError(f"chromadb 를 불러오지 못했습니다: {e}\n설치: pip install chromadb")

        if host:
            self.mode = "remote"
            self.path = f"{host}:{port}"
            self._client = chromadb.HttpClient(host=host, port=port)
        else:
            if not os.path.isdir(path):
                raise RuntimeError(
                    f"로컬 chroma_db 가 없습니다: {path}\n"
                    "README 의 '데이터 받기' 를 참고해 chroma_db/ 를 이 폴더에 두거나,\n"
                    ".env 에 CHROMA_HOST 를 설정해 팀 서버에 원격 접속하세요."
                )
            self.mode = "local"
            self.path = path
            self._client = chromadb.PersistentClient(path=path)

        self._cache: dict = {}

    # -- 컬렉션 -------------------------------------------------------------

    def collection(self, name: str):
        """embedding_function=None 으로 연 컬렉션. 열어본 것은 캐시한다."""
        if name in self._cache:
            return self._cache[name]
        try:
            col = self._client.get_collection(name, embedding_function=None)
        except Exception as e:
            raise RuntimeError(f"컬렉션 '{name}' 을 열 수 없습니다: {e}")
        self._cache[name] = col
        return col

    def names(self) -> list[str]:
        """실제로 존재하는 컬렉션 이름. COLLECTIONS 순서를 지킨다."""
        present = {c.name for c in self._client.list_collections()}
        known = [n for n in COLLECTION_NAMES if n in present]
        extra = sorted(present - set(COLLECTION_NAMES))
        return known + extra

    def stats(self) -> list[CollectionStat]:
        described = dict(COLLECTIONS)
        out = []
        for name in self.names():
            col = self.collection(name)
            meta = col.metadata or {}
            out.append(CollectionStat(
                name=name,
                description=meta.get("description") or described.get(name, ""),
                count=col.count(),
                space=self._space(col),
            ))
        return out

    @staticmethod
    def _space(col) -> str | None:
        """거리 함수. Chroma 버전에 따라 노출 위치가 달라 둘 다 본다."""
        try:
            cfg = col.configuration_json or {}
            space = (cfg.get("hnsw") or {}).get("space")
            if space:
                return space
        except Exception:
            pass
        return (col.metadata or {}).get("hnsw:space")

    # -- 조회 ---------------------------------------------------------------

    def get(self, name: str, chunk_id: str, with_embedding: bool = False):
        """chunk_id 로 한 건 꺼낸다. 없으면 None."""
        include = ["documents", "metadatas"]
        if with_embedding:
            include.append("embeddings")
        got = self.collection(name).get(ids=[chunk_id], include=include)
        if not got.get("ids"):
            return None
        return _first_row(got, include_embedding=with_embedding)

    def peek(self, name: str, limit: int = 3, offset: int = 0) -> list[Hit]:
        """앞에서부터 훑어본다. 저장된 값이 어떻게 생겼는지 확인용."""
        got = self.collection(name).get(
            limit=limit, offset=offset, include=["documents", "metadatas"],
        )
        return _rows_to_hits(got, name)

    def search(self, name: str, query: str, k: int = 5, where: dict | None = None) -> list[Hit]:
        """질의문을 bge-m3 로 임베딩해서 검색한다."""
        return self.search_by_vector(name, embed(query), k=k, where=where)

    def search_by_vector(self, name: str, qvec, k: int = 5,
                         where: dict | None = None) -> list[Hit]:
        """이미 만들어 둔 1024차원 벡터로 검색한다."""
        vec = np.asarray(qvec, dtype=np.float32).ravel()
        if vec.shape[0] != EMBED_DIM:
            raise ValueError(f"질의 벡터가 {vec.shape[0]}차원입니다. {EMBED_DIM}차원이어야 합니다.")
        vec = vec / (np.linalg.norm(vec) + 1e-9)

        res = self.collection(name).query(
            query_embeddings=[vec.tolist()],
            n_results=max(1, k),
            where=where or None,
            include=["documents", "metadatas", "distances"],
        )
        hits = []
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        for i, cid in enumerate(ids):
            hits.append(Hit(
                id=cid,
                document=docs[i] if i < len(docs) else "",
                metadata=parse_metadata(metas[i] if i < len(metas) else {}),
                distance=float(dists[i]) if i < len(dists) else float("nan"),
                collection=name,
            ))
        return hits

    def search_all(self, query: str, k: int = 5,
                   only: list[str] | None = None) -> dict[str, list[Hit]]:
        """컬렉션마다 Top-K. 임베딩은 한 번만 만든다."""
        qvec = embed(query)
        targets = only or self.names()
        return {n: self.search_by_vector(n, qvec, k=k) for n in targets}


def open_index(path: str = CHROMA_PATH, host: str | None = None,
               port: int | None = None) -> ChromaIndex:
    return ChromaIndex(path, host=host, port=port)


def _first_row(got: dict, include_embedding: bool):
    hits = _rows_to_hits(got, "")
    if not hits:
        return None
    hit = hits[0]
    if include_embedding:
        emb = got.get("embeddings")
        if emb is not None and len(emb) > 0:
            return hit, np.asarray(emb[0], dtype=np.float32)
        return hit, None
    return hit


def _rows_to_hits(got: dict, name: str) -> list[Hit]:
    ids = got.get("ids") or []
    docs = got.get("documents") or []
    metas = got.get("metadatas") or []
    out = []
    for i, cid in enumerate(ids):
        out.append(Hit(
            id=cid,
            document=docs[i] if i < len(docs) else "",
            metadata=parse_metadata(metas[i] if i < len(metas) else {}),
            distance=0.0,
            collection=name,
        ))
    return out


# ---------------------------------------------------------------------------
# 무결성 검증
# ---------------------------------------------------------------------------

def _sample_offsets(count: int, sample: int) -> list[int]:
    """컬렉션 전체에 고르게 퍼진 오프셋. 재실행해도 같은 자리를 뽑는다.

    난수를 안 쓰는 이유는 검증 실패를 재현할 수 있어야 하기 때문이다.
    """
    n = min(sample, count)
    if n <= 0:
        return []
    step = count / n
    return sorted({int(i * step) for i in range(n)})


def verify_collection(index: ChromaIndex, stat: CollectionStat,
                      sample: int, structural_only: bool,
                      log=print) -> CollectionReport:
    """컬렉션 하나를 검사한다. 구조 4항목 + 재임베딩 1항목."""
    name = stat.name
    report = CollectionReport(name)
    col = index.collection(name)

    report.add("건수", stat.count > 0, f"{stat.count:,}건")
    report.add("거리함수", stat.space == "cosine", str(stat.space))

    if stat.count == 0:
        report.add("샘플", False, "비어 있어 더 볼 것이 없습니다")
        return report

    offsets = _sample_offsets(stat.count, sample)
    rows = []          # (chunk_id, document, stored_vec)
    for off in offsets:
        got = col.get(limit=1, offset=off,
                      include=["documents", "metadatas", "embeddings"])
        ids = got.get("ids") or []
        if not ids:
            continue
        emb = got.get("embeddings")
        if emb is None or len(emb) == 0:
            continue
        docs = got.get("documents") or [""]
        rows.append((ids[0], docs[0] or "", np.asarray(emb[0], dtype=np.float32)))

    if not rows:
        report.add("샘플", False, f"{len(offsets)}개 오프셋에서 한 건도 못 읽었습니다")
        return report

    dims = {int(v.shape[0]) for _, _, v in rows}
    report.add("차원", dims == {EMBED_DIM}, f"{sorted(dims)} (샘플 {len(rows)}건)")

    norms = np.array([float(np.linalg.norm(v)) for _, _, v in rows])
    worst_norm = float(np.max(np.abs(norms - 1.0)))
    report.add("정규화", worst_norm <= NORM_TOLERANCE,
               f"노름 {norms.min():.6f}~{norms.max():.6f} (허용 오차 {NORM_TOLERANCE})")

    # 자기질의 - 저장된 벡터로 조회하면 자기 자신이 1위(거리 0)여야 한다.
    self_fail = []
    for cid, _, vec in rows:
        res = col.query(query_embeddings=[vec.tolist()], n_results=1,
                        include=["distances"])
        top_id = (res.get("ids") or [[None]])[0][0]
        top_dist = float((res.get("distances") or [[9.9]])[0][0])
        if top_id != cid or top_dist > 1e-4:
            self_fail.append((cid, top_id, top_dist))
    report.add("자기질의", not self_fail,
               "전부 1위" if not self_fail
               else f"{len(self_fail)}/{len(rows)}건 불일치 (예: {self_fail[0][0]} -> {self_fail[0][1]})")

    # 재임베딩 대조 - bge-m3 무결성 검증의 본체.
    if structural_only:
        report.add(f"재임베딩({EMBED_MODEL})", None, "--structural 이라 건너뜀")
        return report

    texts = [doc for _, doc, _ in rows]
    empty = sum(1 for t in texts if not t.strip())
    usable = [(cid, doc, vec) for cid, doc, vec in rows if doc.strip()]
    if not usable:
        report.add(f"재임베딩({EMBED_MODEL})", False,
                   "샘플 본문이 모두 비어 있어 대조할 수 없습니다")
        return report

    log(f"  {EMBED_MODEL} 로 {len(usable)}건 재임베딩 중...")
    fresh = embed_batch([doc for _, doc, _ in usable])

    stored = np.stack([v for _, _, v in usable])
    stored = stored / (np.linalg.norm(stored, axis=1, keepdims=True) + 1e-9)
    cosines = np.sum(stored * fresh, axis=1)

    bad = [(usable[i][0], float(c)) for i, c in enumerate(cosines) if c < COSINE_TOLERANCE]
    detail = (f"코사인 {cosines.min():.6f}~{cosines.max():.6f} "
              f"(평균 {cosines.mean():.6f}, {len(usable)}건, 기준 {COSINE_TOLERANCE})")
    if empty:
        detail += f" / 본문 빈 {empty}건 제외"
    if bad:
        detail += f" / 미달 {len(bad)}건: " + ", ".join(f"{i}={c:.4f}" for i, c in bad[:3])
    report.add(f"재임베딩({EMBED_MODEL})", not bad, detail)
    return report


def verify(index: ChromaIndex, only: list[str] | None = None, sample: int = 5,
           structural_only: bool = False, log=print) -> list[CollectionReport]:
    if not structural_only:
        check_ollama()

    stats = index.stats()
    if only:
        stats = [s for s in stats if s.name in set(only)]

    reports = []
    for stat in stats:
        log(f"\n[{stat.name}] {stat.description}")
        report = verify_collection(index, stat, sample, structural_only, log=log)
        for check in report.checks:
            mark = "OK  " if check.ok else ("....  " if check.ok is None else "실패")
            log(f"  {mark} {check.name:<22} {check.detail}")
        reports.append(report)
    return reports


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_stats(index: ChromaIndex) -> None:
    stats = index.stats()
    print(f"모드: {index.mode}  ({index.path})\n")
    print(f"{'컬렉션':<16}{'건수':>10}  {'거리':<8} 설명")
    print("-" * 70)
    total = 0
    for s in stats:
        total += s.count
        print(f"{s.name:<16}{s.count:>10,}  {str(s.space):<8} {s.description}")
    print("-" * 70)
    print(f"{'전체':<16}{total:>10,}")


def _print_hit(hit: Hit, meta_keys: int = 6) -> None:
    doc = (hit.document or "").replace("\n", " ")
    print(f"  [{hit.score:.4f}] {hit.id}")
    print(f"          {doc[:160]}{'...' if len(doc) > 160 else ''}")
    keys = sorted(hit.metadata)[:meta_keys]
    if keys:
        more = f" (외 {len(hit.metadata) - len(keys)}개)" if len(hit.metadata) > len(keys) else ""
        print(f"          메타: {', '.join(keys)}{more}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="chroma_db 읽기 전용 인덱스 / bge-m3 무결성 검증 (로컬·원격 겸용)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--path", default=CHROMA_PATH,
                        help=f"로컬 chroma_db 경로 (기본 {CHROMA_PATH}, .env 의 CHROMA_HOST 가 있으면 무시됨)")
    parser.add_argument("--host", default=None, help="원격 Chroma 호스트 (기본: .env 의 CHROMA_HOST)")
    parser.add_argument("--port", type=int, default=None, help="원격 Chroma 포트 (기본 8000)")
    parser.add_argument("--only", action="append", metavar="NAME",
                        help="특정 컬렉션만 (반복 가능)")
    parser.add_argument("--stats", action="store_true", help="컬렉션 현황")
    parser.add_argument("--verify", action="store_true",
                        help="무결성 검증 (구조 + bge-m3 재임베딩 대조)")
    parser.add_argument("--sample", type=int, default=5,
                        help="컬렉션당 검증 샘플 수 (기본 5)")
    parser.add_argument("--structural", action="store_true",
                        help="Ollama 없이 구조 검사만")
    parser.add_argument("--search", metavar="TEXT", help="질의문으로 검색")
    parser.add_argument("-k", type=int, default=5, help="Top-K (기본 5)")
    parser.add_argument("--get", metavar="CHUNK_ID", help="chunk_id 로 한 건 조회")
    parser.add_argument("--peek", action="store_true", help="컬렉션마다 앞 3건 훑어보기")
    args = parser.parse_args()

    if args.only:
        unknown = set(args.only) - set(COLLECTION_NAMES)
        if unknown:
            print(f"알 수 없는 컬렉션: {', '.join(sorted(unknown))}", file=sys.stderr)
            print(f"사용 가능: {', '.join(COLLECTION_NAMES)}", file=sys.stderr)
            return 1

    try:
        index = open_index(args.path, host=args.host, port=args.port)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1

    # 아무 동작도 안 주면 현황을 보여준다.
    if not any([args.stats, args.verify, args.search, args.get, args.peek]):
        args.stats = True

    if args.stats:
        _print_stats(index)

    if args.peek:
        for name in (args.only or index.names()):
            print(f"\n[{name}] 앞 3건")
            for hit in index.peek(name, limit=3):
                _print_hit(hit)

    if args.get:
        found = False
        for name in (args.only or index.names()):
            hit = index.get(name, args.get)
            if hit:
                found = True
                print(f"\n[{name}]")
                _print_hit(hit, meta_keys=99)
                print("\n  전체 메타데이터:")
                print("  " + json.dumps(hit.metadata, ensure_ascii=False, indent=2).replace("\n", "\n  "))
        if not found:
            print(f"'{args.get}' 를 찾지 못했습니다.", file=sys.stderr)
            return 1

    if args.search:
        try:
            check_ollama()
            results = index.search_all(args.search, k=args.k, only=args.only)
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"\n질의: {args.search}")
        for name, hits in results.items():
            print(f"\n[{name}] Top-{len(hits)}")
            for hit in hits:
                _print_hit(hit)

    if args.verify:
        try:
            reports = verify(index, only=args.only, sample=args.sample,
                             structural_only=args.structural)
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1

        failed = [r for r in reports if not r.ok]
        print()
        if not reports:
            print("검사할 컬렉션이 없습니다.")
            return 1
        if failed:
            print(f"무결성 검증 실패: {len(failed)}/{len(reports)} 컬렉션")
            for r in failed:
                for c in r.failed:
                    print(f"  - [{r.name}] {c.name}: {c.detail}")
            return 1
        skipped = sum(1 for r in reports for c in r.checks if c.ok is None)
        note = f" (건너뜀 {skipped}항목)" if skipped else ""
        print(f"무결성 검증 통과: {len(reports)}/{len(reports)} 컬렉션{note}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
