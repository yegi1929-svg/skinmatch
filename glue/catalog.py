"""실 DB(categories/products/product_ingredients/ingredients)에서 UI가 기대하는
제품 스키마를 조립한다. core/, screens/ 는 건드리지 않는다.
"""
import re

from . import paths  # noqa: F401
from rag import retriever


def _normalize_category(name):
    """DB 카테고리명은 "스킨(토너)"처럼 괄호 부연설명이 붙어 있다. 원본 UI
    홈 화면(screens/home_screen.py)이 "스킨"/"로션"/"선크림"/"폼클렌징" 4종을
    하드코딩해 두므로 괄호를 걷어내 그 표기에 맞춘다.
    """
    return re.sub(r"\(.*?\)", "", name).strip()


def _load():
    conn = retriever.get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT category_id, name FROM categories ORDER BY category_id")
            categories = cur.fetchall()

            cur.execute(
                "SELECT product_id, name, brand, price, sales_count, category_id "
                "FROM products ORDER BY product_id"
            )
            products = cur.fetchall()

            cur.execute(
                "SELECT pi.product_id, i.korean_name AS name "
                "FROM product_ingredients pi "
                "JOIN ingredients i ON i.ingredient_id = pi.ingredient_id "
                "ORDER BY pi.product_id, pi.display_order"
            )
            ing_rows = cur.fetchall()
    finally:
        conn.close()

    cat_name = {c["category_id"]: _normalize_category(c["name"]) for c in categories}
    ing_by_product = {}
    for row in ing_rows:
        ing_by_product.setdefault(row["product_id"], []).append(row["name"])

    out = []
    for p in products:
        out.append({
            "product_id": p["product_id"],
            "name": p["name"],
            "brand": p["brand"] or "",
            "price": p["price"] or 0,
            "sales_count": p["sales_count"] or 0,
            "category": cat_name.get(p["category_id"], "기타"),
            "ingredients": ing_by_product.get(p["product_id"], []),
        })
    names = sorted({p["category"] for p in out})
    return names, out


CATEGORY_NAMES, PRODUCTS = _load()
BY_ID = {p["product_id"]: p for p in PRODUCTS}
