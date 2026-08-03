"""screens/*.py 의 core.api_client 를 대체한다. HTTP 대신 실 DB(읽기)와
rag/retriever.py 를 직접 호출한다.

- 로그인: users/skin_profiles 를 bcrypt로 검증한다(읽기 전용).
- 회원가입/프로필 수정: 팀이 같이 쓰는 라이브 DB에 쓰지 않는다. 이번 실행에서만
  유효한 로컬 세션으로 처리한다(원본 화면도 서버 실패 시 이렇게 동작하므로
  화면 코드를 바꿀 필요가 없다).
- 즐겨찾기: favorites 테이블에 쓰지 않고 세션 메모리(state.favorite_ids)만 쓴다.
- 추천 점수/성분 근거: rag/retriever.compute_score() 를 그대로 쓴다(즉시 응답).
  자연어 문장(EXAONE)은 몇 초 걸리므로 여기서는 부르지 않는다 -
  glue/bootstrap.py 가 상세 화면에서 백그라운드로 돌린다.
"""
from . import paths  # noqa: F401
from . import auth, catalog
from rag import retriever

SORT_KEYS = {
    "가격 높은순": lambda p: -p["price"],
    "가격 낮은순": lambda p: p["price"],
    "판매 많은순": lambda p: -p["sales_count"],
    "판매 적은순": lambda p: p["sales_count"],
}


class _Session:
    def __init__(self):
        self.user = None
        self.profile = None  # ui_profile dict (gender/age_group/skin_type/concerns/...)

    def reset(self):
        self.user = None
        self.profile = None


_session = _Session()


def _fallback_text(ingredients, verb):
    """EXAONE 없이도 항상 뭔가는 보여준다 - DB 문구를 그대로 나열한다."""
    if not ingredients:
        return ""
    names = ", ".join(i["name"] for i in ingredients)
    return f"{names} 성분이 {verb} 것으로 DB에 기록되어 있습니다."


def _shorten(text, limit=60):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------------
# core.api_client 공개 인터페이스
# ---------------------------------------------------------------------------

def get_categories():
    return [{"category_id": i, "name": name}
            for i, name in enumerate(catalog.CATEGORY_NAMES, start=1)]


def get_products(category, sort):
    items = [p for p in catalog.PRODUCTS if category is None or p["category"] == category]
    items.sort(key=SORT_KEYS.get(sort, SORT_KEYS["가격 높은순"]))
    return items


def get_product_detail(product_id):
    return catalog.BY_ID.get(product_id)


def get_analysis(product_id, token=None):
    """상세 화면이 기대하는 dict. 즉시 응답(EXAONE 호출 없음)이라 이 함수는 빠르다.

    _raw_positive/_raw_caution/_product_name 은 화면이 읽지 않는 내부용 키다.
    bootstrap.py 가 같은 근거로 EXAONE 문장을 비동기 생성할 때 재사용한다.
    """
    empty = {"score": 0, "concern_summary": "", "positive_ingredients": [],
             "caution_ingredients": [], "caution_note": "",
             "_raw_positive": [], "_raw_caution": [], "_product_name": product_id}
    product = catalog.BY_ID.get(product_id)
    if product is None:
        return empty

    profile = _session.profile
    if not profile or not profile.get("concerns"):
        return {**empty, "concern_summary": "분석 준비 안 됨",
                "caution_note": "내 정보에서 피부 고민을 저장하면 맞춤 점수가 나옵니다."}

    concerns = profile["concerns"]
    result = retriever.compute_score(product_id, concerns)
    positives_raw = result["positive_ingredients"]
    cautions_raw = result["caution_ingredients"]

    positives = [
        {"name": i["name"], "reason": _shorten(i["reason"]),
         "evidence": _shorten(i.get("evidence") or "", 40)}
        for i in positives_raw
    ]
    skin_type = profile.get("skin_type") or ""
    concern_label = " · ".join(concerns[:2])
    concern_summary = f"{skin_type} · {concern_label} 기준" if concern_label else skin_type

    return {
        "score": result["score"],
        "concern_summary": concern_summary,
        "positive_ingredients": positives,
        "caution_ingredients": cautions_raw,
        "caution_note": _fallback_text(cautions_raw, "주의가 필요한"),
        "_raw_positive": positives_raw,
        "_raw_caution": cautions_raw,
        "_product_name": product["name"],
    }


def toggle_favorite(product_id, token=None):
    return {"success": True, "product_id": product_id}


def get_favorites(favorite_ids, token=None):
    ids = set(favorite_ids or [])
    return [p for p in catalog.PRODUCTS if p["product_id"] in ids]


def login(login_id, password):
    """항상 dict 를 돌려준다. 실패해도 원본 화면처럼 통과시키지 않기 위해
    glue/bootstrap.py 가 LoginDialog._do_login 을 갈아끼워 이 결과를 확인한다.
    """
    from core.state import state

    user, result = auth.authenticate(login_id, password)
    if user is None:
        _session.reset()
        return {"success": False, "error": result}

    _session.user = user
    _session.profile = result
    state.profile.update(result)
    return {"success": True, "access_token": f"user-{user['user_id']}", "user": user}


def register(payload):
    """공유 DB에 쓰지 않는다 - 이번 실행에서만 유효한 로컬 세션으로 처리한다.

    payload 로 _session.profile 을 채워야 한다. 안 채우면 get_analysis() 가
    프로필 없음으로 보고 영구히 0점을 돌려준다.
    """
    _session.user = {"user_id": None, "login_id": payload.get("login_id"),
                     "nickname": None, "email": payload.get("email")}
    _session.profile = {
        "gender": payload.get("gender"),
        "age_group": payload.get("age_group"),
        "skin_type": payload.get("skin_type"),
        "concerns": list(payload.get("concerns") or []),
        "external_factors": list(payload.get("external_factors") or []),
    }
    return {"success": True, "access_token": "local-only", "persisted": False}


def logout(token=None):
    _session.reset()
    return {"success": True}


def update_profile(payload, token=None):
    """공유 DB에 쓰지 않는다 - 원본 화면이 반환값과 무관하게 state.profile 을
    직접 갱신하므로 로컬 세션 관점에서는 이걸로 충분하다.
    """
    if _session.profile is None:
        _session.profile = {"gender": None, "age_group": None, "skin_type": None,
                            "concerns": [], "external_factors": []}
    _session.profile.update(payload)
    return {"success": True, "persisted": False}
