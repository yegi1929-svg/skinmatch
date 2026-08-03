"""users/skin_profiles 를 읽기 전용으로 조회해 로그인만 검증한다.

회원가입·프로필 수정은 팀이 같이 쓰는 라이브 DB에 쓰지 않기로 했으므로
(다른 팀원도 동시에 계정을 만들고 있다) 여기엔 쓰기 함수가 없다 - backend.py
의 register()/update_profile() 은 이번 실행에서만 유효한 로컬 세션으로 처리한다.
"""
import json

import bcrypt

from . import paths  # noqa: F401
from rag import retriever

# 아이디가 없을 때도 돌릴 더미 해시 - 존재 여부에 따라 응답 시간이 달라지는 것을 막는다.
_DUMMY_HASH = bcrypt.hashpw(b"never-matches", bcrypt.gensalt(rounds=12))
_MAX_PASSWORD_BYTES = 72

FAIL_MESSAGE = "아이디 또는 비밀번호가 올바르지 않습니다."


def _fetch_user(login_id):
    conn = retriever.get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, login_id, password_hash, nickname, email "
                "FROM users WHERE login_id = %s OR email = %s LIMIT 1",
                (login_id, login_id),
            )
            return cur.fetchone()
    finally:
        conn.close()


def _fetch_profile(user_id):
    conn = retriever.get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT gender, age_group, skin_type, concerns_json, external_factors_json "
                "FROM skin_profiles WHERE user_id = %s ORDER BY updated_at DESC LIMIT 1",
                (user_id,),
            )
            return cur.fetchone()
    finally:
        conn.close()


def _as_list(value):
    """concerns_json 등은 드라이버가 이미 list 로 주기도, 문자열로 주기도 한다."""
    if isinstance(value, list):
        return [str(v) for v in value if v]
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return [str(v) for v in parsed if v] if isinstance(parsed, list) else []
    return []


def to_ui_profile(profile_row):
    if not profile_row:
        return {"gender": None, "age_group": None, "skin_type": None,
                "concerns": [], "external_factors": []}
    return {
        "gender": profile_row.get("gender"),
        "age_group": profile_row.get("age_group"),
        "skin_type": profile_row.get("skin_type"),
        "concerns": _as_list(profile_row.get("concerns_json")),
        "external_factors": _as_list(profile_row.get("external_factors_json")),
    }


def _verify_password(password, password_hash):
    if not password or not password_hash:
        return False
    raw = password.encode("utf-8")
    if len(raw) > _MAX_PASSWORD_BYTES:
        return False
    if isinstance(password_hash, str):
        password_hash = password_hash.encode("utf-8")
    try:
        return bcrypt.checkpw(raw, password_hash)
    except (ValueError, TypeError):
        return False


def authenticate(login_id, password):
    """(user dict, ui_profile dict) 를 돌려준다. 실패하면 (None, 실패사유)."""
    login_id = (login_id or "").strip()
    if not login_id or not password:
        return None, "아이디와 비밀번호를 모두 입력하세요."

    row = _fetch_user(login_id)
    stored = row["password_hash"] if row else _DUMMY_HASH
    ok = _verify_password(password, stored)
    if not row or not ok:
        return None, FAIL_MESSAGE

    profile_row = _fetch_profile(row["user_id"])
    user = {"user_id": row["user_id"], "login_id": row["login_id"],
            "nickname": row.get("nickname"), "email": row.get("email")}
    return user, to_ui_profile(profile_row)
