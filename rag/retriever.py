"""스킨매치 매칭 점수 계산 + 근거 설명.

- 점수 계산(compute_score)은 MySQL(skinmatch_db)을 SQL로 직접 조회해서 산출한다.
- 근거 설명 보강(get_context_explanation)은 Chroma(03_qa 컬렉션) 검색 결과를 덧붙이는
  보너스 기능이라 실패해도 빈 리스트를 반환할 뿐, 예외를 올리지 않는다.
"""
import json
import os
import urllib.error
import urllib.request

import pymysql
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", ""),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "skinmatch_db"),
}

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", os.path.join(_PROJECT_ROOT, "chroma_db"))
# CHROMA_HOST가 채워져 있으면 팀 서버(HttpClient)로 붙고, 비어 있으면 이 폴더
# 옆의 chroma_db/ 를 파일로 직접 연다(PersistentClient). 어느 쪽이든 호출부
# (get_context_explanation) 코드는 그대로다 - 접속 방식만 .env가 결정한다.
CHROMA_HOST = os.getenv("CHROMA_HOST", "").strip()
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8000"))
CHROMA_QA_COLLECTION = "03_qa"
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")

# 추천/주의 문장 생성 - Ollama 로컬 EXAONE. compute_score()가 DB에서 이미
# 찾아둔 성분·근거(rag_documents.description)만 컨텍스트로 넘겨서, 모델이
# 근거 밖의 효능이나 부작용을 지어내지 못하게 한다.
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
CHAT_MODEL = os.getenv("CHAT_MODEL", "exaone3.5:7.8b")


def get_db_connection():
    return pymysql.connect(cursorclass=pymysql.cursors.DictCursor, **DB_CONFIG)


def get_product_name(product_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM products WHERE product_id = %s", (product_id,))
            row = cur.fetchone()
            return row["name"] if row else product_id
    finally:
        conn.close()


def compute_score(product_id, user_concerns):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM product_ingredients WHERE product_id = %s",
                (product_id,),
            )
            total_ingredients = cur.fetchone()["cnt"]

            positive_ingredients = []
            caution_ingredients = []
            if user_concerns:
                placeholders = ", ".join(["%s"] * len(user_concerns))
                # GROUP BY 로 (성분, polarity) 하나당 한 행만 남긴다. 안 하면 같은
                # 성분이 고민·문서 수만큼 중복되어 점수 분자가 성분 수를 넘고,
                # 화면 성분 목록에도 같은 이름이 여러 번 나온다.
                # source_title 은 근거(PMID/DOI)라서 같이 가져온다.
                cur.execute(
                    f"""
                    SELECT i.ingredient_id,
                           i.korean_name AS name,
                           r.polarity,
                           MIN(r.description) AS reason,
                           MIN(r.source_title) AS evidence
                    FROM product_ingredients pi
                    JOIN ingredients i ON i.ingredient_id = pi.ingredient_id
                    JOIN rag_documents r ON r.ingredient_id = i.ingredient_id
                    WHERE pi.product_id = %s AND r.concern_type IN ({placeholders})
                    GROUP BY i.ingredient_id, i.korean_name, r.polarity
                    """,
                    (product_id, *user_concerns),
                )
                for row in cur.fetchall():
                    item = {"name": row["name"], "reason": row["reason"],
                            "evidence": row["evidence"] or ""}
                    if row["polarity"] == "positive":
                        positive_ingredients.append(item)
                    elif row["polarity"] == "caution":
                        caution_ingredients.append(item)
    finally:
        conn.close()

    score = 50.0
    if total_ingredients > 0:
        # 비율을 1.0 으로 잘라서 상한 포화를 막는다. 안 잘라내면 긍정 기여가
        # 100점을 넘겨버려서 주의 성분 감점이 아예 반영되지 않는다.
        pos_ratio = min(len(positive_ingredients) / total_ingredients, 1.0)
        cau_ratio = min(len(caution_ingredients) / total_ingredients, 1.0)
        score += pos_ratio * 40
        score -= cau_ratio * 30
    score = round(max(0.0, min(100.0, score)))

    return {
        "score": score,
        "positive_ingredients": positive_ingredients,
        "caution_ingredients": caution_ingredients,
    }


def _profile_to_sentence(user_profile):
    age_group = user_profile.get("age_group", "")
    gender = user_profile.get("gender", "")
    skin_type = user_profile.get("skin_type", "")
    concerns = user_profile.get("concerns") or []
    concern_text = ", ".join(concerns) if concerns else "특별한 고민 없음"
    return f"{age_group} {gender}이며 {skin_type} 피부이고 {concern_text}이 고민입니다"


def _embed_query(text):
    """Ollama의 bge-m3로 질의문을 임베딩하고 정규화해서 돌려준다."""
    req = urllib.request.Request(
        f"{OLLAMA_HOST}/api/embed",
        data=json.dumps({"model": EMBED_MODEL, "input": [text]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    vec = body["embeddings"][0]
    norm = sum(x * x for x in vec) ** 0.5
    return [x / (norm + 1e-9) for x in vec]


# MySQL rag_documents.concern_type -> Chroma 03_qa의 metadata.target_concern.
# 표기가 서로 달라(예: "여드름" vs "여드름/뾰루지") 그냥 IN 필터로는 매칭이 안 된다.
CONCERN_TO_TARGET = {
    "모공": "모공",
    "여드름": "여드름/뾰루지",
    "미백": "미백(색소침착/기미/칙칙함)",
    "주름": "주름",
    "붉어짐": "붉어짐(홍조)",
}


def _chroma_client():
    import chromadb

    if CHROMA_HOST:
        return chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
    return chromadb.PersistentClient(path=CHROMA_DB_PATH)


def get_context_explanation(user_profile):
    try:
        client = _chroma_client()

        query_text = _profile_to_sentence(user_profile)
        query_embedding = _embed_query(query_text)

        # embedding_function=None 필수: 빠지면 Chroma가 기본 ONNX(384차원) 임베더를
        # 써서 우리 1024차원 bge-m3 벡터와 차원이 어긋나 검색이 조용히 깨진다.
        collection = client.get_collection(CHROMA_QA_COLLECTION, embedding_function=None)

        concerns = user_profile.get("concerns") or []
        targets = [CONCERN_TO_TARGET[c] for c in concerns if c in CONCERN_TO_TARGET]
        where = {"target_concern": {"$in": targets}} if targets else None

        results = collection.query(query_embeddings=[query_embedding], n_results=3, where=where)
        documents = results.get("documents") or [[]]
        return list(documents[0])
    except Exception:
        return []


REASON_SYSTEM = (
    "너는 [사용자 프로필]과 [성분 함량 데이터]를 함께 고려해서 이 제품이 왜 이 사용자에게 "
    "맞는지 설명하는 어시스턴트다.\n"
    "규칙:\n"
    "- [성분 함량 데이터]에 있는 성분명만 언급하라. 거기 없는 성분은 언급조차 하지 마라.\n"
    "- [유사 사례 문서]가 주어지면 이는 이 사용자 프로필과 비슷한 다른 사례의 배경 맥락일 "
    "뿐, 이 제품에 대한 데이터가 아니다. 사례 속 제품명·성분명을 이 제품의 것처럼 말하지 "
    "마라. 왜 이런 피부 고민이 생기는지, 어떤 관리가 일반적으로 권장되는지 같은 맥락만 "
    "참고하라.\n"
    "- 제공된 문맥 밖의 내용은 절대 말하지 마라. 근거에 없는 효능·수치를 지어내지 마라.\n"
    "- '효과가 있다', '개선된다', '치료된다'처럼 단정하지 말고, "
    "'관련 근거 문서에서 진정·보습 등과 연관성이 높게 검색되었다'처럼 문서 근거 기반 "
    "표현만 사용하라.\n"
    "- 의학적 진단이나 처방은 하지 마라.\n"
    "- 존댓말로 2~3문장, 200자 이내로 요약해서 설명 문장만 출력하라(규칙·근거·문서 번호 언급 금지)."
)

WARNING_SYSTEM = (
    "너는 주어진 [근거] 안의 문장만 바꿔 말해서 화장품 사용 주의 문구를 쓰는 어시스턴트다.\n"
    "규칙:\n"
    "- 제공된 문맥 밖의 내용은 절대 말하지 마라. 근거에 없는 부작용을 지어내지 마라.\n"
    "- [성분 목록]에 있는 성분명만 언급하라. 목록에 없는 성분은 언급조차 하지 마라.\n"
    "- '부작용이 있다'처럼 단정하지 말고, '관련 문서에서 자극 가능성이 언급되었다'처럼 "
    "문서 근거 기반 표현만 사용하고, 사용 전 패치 테스트를 권장하라.\n"
    "- 의학적 진단이나 처방은 하지 마라.\n"
    "- 존댓말로 1~2문장, 150자 이내로 요약해서 문구만 출력하라(규칙·근거·문서 번호 언급 금지)."
)


def _call_exaone(system_prompt, user_prompt, max_tokens=160):
    req = urllib.request.Request(
        f"{OLLAMA_HOST}/api/chat",
        data=json.dumps({
            "model": CHAT_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": max_tokens},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return " ".join((body.get("message") or {}).get("content", "").split())


def _evidence_block(ingredients):
    return "\n".join(f"[성분: {item['name']}]\n{item['reason']}" for item in ingredients)


def _fallback_text(ingredients, verb):
    names = ", ".join(item["name"] for item in ingredients)
    return f"{names} 성분이 {verb} 것으로 DB에 기록되어 있습니다."


def generate_reason_text(product_name, positive_ingredients, user_profile=None, extra_context=None):
    """[사용자 프로필] + [성분 함량 데이터](필수)에 [유사 사례 문서](있으면 보너스)를
    더해 추천 이유를 생성한다. 사례 문서는 배경 맥락일 뿐 이 제품의 데이터가 아니다."""
    if not positive_ingredients:
        return "근거가 충분하지 않습니다."

    profile_line = _profile_to_sentence(user_profile) if user_profile else "정보 없음"
    case_block = "\n\n".join(f"[사례 {i + 1}]\n{doc[:300]}" for i, doc in enumerate(extra_context or []))

    prompt = (
        f"[제품]\n{product_name}\n\n"
        f"[사용자 프로필]\n{profile_line}\n\n"
        f"[성분 함량 데이터] (이 이름만 사용 가능)\n"
        f"{', '.join(i['name'] for i in positive_ingredients)}\n\n"
        f"[근거]\n{_evidence_block(positive_ingredients)}\n\n"
        + (f"[유사 사례 문서]\n{case_block}\n\n" if case_block else "")
        + "위 자료를 바탕으로 이 제품이 이 사용자 프로필에 왜 맞는지 한국어로 설명하라."
    )
    try:
        return _call_exaone(REASON_SYSTEM, prompt, max_tokens=280) or _fallback_text(
            positive_ingredients, "도움이 되는"
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return _fallback_text(positive_ingredients, "도움이 되는")


def generate_caution_text(product_name, caution_ingredients):
    """caution_ingredients(=DB rag_documents.description)만 근거로 주의 문구를 생성한다."""
    if not caution_ingredients:
        return "특별히 주의할 성분은 발견되지 않았습니다."
    prompt = (
        f"[제품]\n{product_name}\n\n"
        f"[성분 목록] (이 이름만 사용 가능)\n"
        f"{', '.join(i['name'] for i in caution_ingredients)}\n\n"
        f"[근거]\n{_evidence_block(caution_ingredients)}\n\n"
        f"위 근거만 바탕으로 사용 시 주의할 점을 한국어로 설명하라."
    )
    try:
        return _call_exaone(WARNING_SYSTEM, prompt) or _fallback_text(caution_ingredients, "주의가 필요한")
    except (urllib.error.URLError, TimeoutError, OSError):
        return _fallback_text(caution_ingredients, "주의가 필요한")


DISCLAIMER = (
    "본 서비스는 화장품 성분 정보와 문서 관련성을 제공할 뿐, 피부 질환을 진단하거나 "
    "치료를 처방하지 않습니다. 주의 성분 정보는 사용자가 입력한 정보와 공개 문서를 "
    "바탕으로 하므로 사용 전 패치 테스트와 전문가 확인이 필요하며, 통증·염증·급격한 "
    "악화 등이 있다면 피부과 등 전문가 상담을 권장합니다."
)


def analyze(product_id, user_profile):
    concerns = user_profile.get("concerns") or []
    score_result = compute_score(product_id, concerns)
    extra_context = get_context_explanation(user_profile)

    product_name = get_product_name(product_id)
    reason_text = generate_reason_text(
        product_name, score_result["positive_ingredients"], user_profile, extra_context
    )
    caution_text = generate_caution_text(product_name, score_result["caution_ingredients"])

    return {
        "score": score_result["score"],
        "positive_ingredients": score_result["positive_ingredients"],
        "caution_ingredients": score_result["caution_ingredients"],
        "reason_text": reason_text,
        "caution_text": caution_text,
        "extra_context": extra_context,
        "disclaimer": DISCLAIMER,
    }


if __name__ == "__main__":
    sample_product_id = "p_001"
    sample_profile = {
        "gender": "여성",
        "age_group": "20대",
        "skin_type": "지성",
        "concerns": ["모공"],
    }
    result = analyze(sample_product_id, sample_profile)
    print(json.dumps(result, ensure_ascii=False, indent=2))
