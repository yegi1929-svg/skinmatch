"""통합 앱 진입점.

    cd "/media/ko/새 볼륨/testproject0"
    .venv/bin/python -m glue.run          # 권장
    .venv/bin/python glue/run.py          # 직접 실행해도 동작한다

DB 접속 정보는 rag/.env 를 따른다(항목 설명은 rag/.env.example). Ollama(EXAONE)가 없거나
꺼져 있어도 앱은 죽지 않는다 - 추천 이유/주의 문구가 DB 원문 그대로만
보일 뿐이다.
"""
if __package__ in (None, ""):
    import os
    import sys as _sys

    _sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import glue  # noqa: F401

    __package__ = "glue"

from . import paths  # noqa: F401

import sys

from . import bootstrap


def main():
    from PySide6.QtWidgets import QApplication

    # 1) 화면들이 core.api_client 를 import 하기 전에 backend 를 꽂는다.
    bootstrap.install_backend()

    # 2) 이 시점에 screens/* 가 import 된다(위 치환이 반영된 채로).
    import main as app_module

    # 3) 위젯을 만들기 전에 로그인 실패 경로를 붙인다.
    bootstrap.patch_login()

    app = QApplication(sys.argv)
    app_module.load_bundled_fonts()
    with open(app_module.QSS_PATH, encoding="utf-8") as f:
        app.setStyleSheet(f.read())

    window = app_module.MainWindow()
    window.setWindowTitle("스킨매치 - 실 DB 연동")
    bootstrap.attach_async_reason(window.product_detail)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
