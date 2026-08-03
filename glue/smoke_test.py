"""GUI 없이 접착층을 검증한다.

    .venv/bin/python -m glue.smoke_test

Qt 를 띄우지 않으므로 디스플레이 없는 환경에서도 돌릴 수 있다.
"""
if __package__ in (None, ""):
    import os
    import sys as _sys

    _sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import glue  # noqa: F401

    __package__ = "glue"

from . import paths  # noqa: F401

from . import auth, backend, catalog

FAILED = []


def check(label, condition, detail=""):
    mark = "O" if condition else "X"
    print(f"  {mark} {label}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILED.append(label)


def main():
    print("[1] 카탈로그")
    check("제품 있음", len(catalog.PRODUCTS) > 0, f"{len(catalog.PRODUCTS)}개")
    check("product_id 중복 없음", len(catalog.BY_ID) == len(catalog.PRODUCTS))
    check("성분 없는 제품 없음", all(p["ingredients"] for p in catalog.PRODUCTS),
          str([p["product_id"] for p in catalog.PRODUCTS if not p["ingredients"]]))

    home_categories = ["스킨", "로션", "선크림", "폼클렌징"]
    covered = {p["category"] for p in catalog.PRODUCTS}
    check("DB 카테고리가 홈 화면 4종과 일치", covered <= set(home_categories),
          f"DB={sorted(covered)}")
    for name in home_categories:
        n = sum(1 for p in catalog.PRODUCTS if p["category"] == name)
        check(f"'{name}' 카테고리에 제품 있음", n > 0, f"{n}개")

    print("\n[2] 로그인 실패 경로 (실 DB 조회, 읽기 전용)")
    user, result = auth.authenticate("존재하지않는아이디", "아무거나")
    check("없는 아이디 거부", user is None, result)
    user, result = auth.authenticate("test01", "확실히틀린비밀번호")
    check("틀린 비밀번호 거부", user is None, result)

    print("\n[3] 채점 (rag/retriever.compute_score, 세션 프로필을 직접 주입)")
    backend._session.profile = {
        "gender": "여성", "age_group": "20대", "skin_type": "지성",
        "concerns": ["모공"], "external_factors": [],
    }
    sample = catalog.PRODUCTS[0]
    analysis = backend.get_analysis(sample["product_id"])
    required = {"score", "concern_summary", "positive_ingredients",
                "caution_ingredients", "caution_note"}
    check("화면이 읽는 키 전부 존재", required <= set(analysis), str(sorted(analysis)))
    check("score 가 0~100", 0 <= analysis["score"] <= 100, str(analysis["score"]))
    check("concern_summary 채워짐", bool(analysis["concern_summary"]),
          analysis["concern_summary"])
    print(f"     {sample['name']}: {analysis['score']}점, "
          f"긍정 {len(analysis['positive_ingredients'])}종, "
          f"주의 {len(analysis['caution_ingredients'])}종")

    print("\n[4] 프로필 없을 때 안내 문구")
    backend._session.profile = None
    empty = backend.get_analysis(sample["product_id"])
    check("점수 0", empty["score"] == 0)
    check("안내 문구 있음", bool(empty["caution_note"]), empty["caution_note"])

    print(f"\n{'모두 통과' if not FAILED else f'{len(FAILED)}개 실패: ' + ', '.join(FAILED)}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
