"""testproject0 UI(core/, screens/, main.py)를 파일 수정 없이 rag/retriever.py +
실 DB에 연결한다. 원본은 하나도 건드리지 않는다 - 팀원이 계속 push 하는
저장소라 직접 고치면 다음 pull 때 충돌이 나기 때문이다. 기법은 세 가지뿐이다.

1. 모듈 치환 - sys.modules['core.api_client'] 에 backend 를 꽂는다.
   screens/*.py 의 `from core import api_client` 가 그대로 이쪽으로 온다.
2. 메서드 교체 - 원본 LoginDialog._do_login() 은 응답이 무엇이든 로그인시킨다
   (서버 실패 = mock 통과 로직). 실 DB로 비밀번호를 검증하려면 실패 경로가
   있어야 하므로 메서드를 통째로 갈아끼운다.
3. 인스턴스 확장 - 상세 화면에 '추천 이유' 라벨을 하나 끼우고 set_product 를
   감싼다. EXAONE 생성(몇 초 걸림)은 백그라운드 스레드로 돌리고, 완료되면
   Qt 시그널로 위젯을 갱신한다(위젯은 메인 스레드에서만 만져야 하므로).
"""
import sys
import threading

from PySide6.QtCore import QObject, Signal

from . import paths  # noqa: F401
from . import auth, backend, catalog


def install_backend():
    """core.api_client 를 backend 로 바꿔치기한다. screens 를 import 하기 전에 부를 것."""
    if "core.api_client" in sys.modules and sys.modules["core.api_client"] is not backend:
        raise RuntimeError(
            "core.api_client 가 이미 원본으로 import 된 뒤입니다. "
            "install_backend() 를 screens 보다 먼저 호출해야 합니다."
        )
    import core

    sys.modules["core.api_client"] = backend
    core.api_client = backend


def patch_login():
    """로그인 다이얼로그에 실패 경로를 만든다. 위젯 생성 전에 부를 것.

    원본 _do_login() 은 아래처럼 응답이 무엇이든 통과시킨다.

        result = api_client.login(...)
        if not result:
            result = {"access_token": "mock-token", "success": True}
        state.login(result.get("access_token"), state.profile)
        self.accept()

    실 DB로 비밀번호를 검증해도 이 함수를 그대로 두면 의미가 없어서 갈아끼운다.
    """
    from PySide6.QtWidgets import QMessageBox
    from screens import login_dialog

    def _do_login(self):
        from core.state import state

        result = backend.login(self.login_email.text(), self.login_password.text())
        if not result or not result.get("success"):
            QMessageBox.warning(self, "로그인 실패",
                                (result or {}).get("error") or auth.FAIL_MESSAGE)
            self.login_password.clear()
            self.login_password.setFocus()
            return
        # backend.login() 이 이미 state.profile 을 실 프로필로 채워 뒀다.
        state.login(result.get("access_token"), state.profile)
        self.accept()

    login_dialog.LoginDialog._do_login = _do_login


class _Signals(QObject):
    reason_ready = Signal(str, str)   # product_id, text
    caution_ready = Signal(str, str)  # product_id, text


def attach_async_reason(detail_screen):
    """상세 화면에 '추천 이유' 라벨을 추가하고, DB 근거문(즉시) -> EXAONE 문장
    (백그라운드, 준비되는 대로) 순서로 채운다. 캡션(주의) 라벨도 같은 방식으로
    EXAONE 문구가 준비되면 교체한다.

    product_id 뿐 아니라 epoch 로도 한 번 더 확인한다 - 사용자가 같은 제품을
    다시 열면 product_id 는 같지만 이전 요청의 결과가 뒤늦게 와서 최신 화면을
    덮어쓸 수 있기 때문이다.
    """
    from PySide6.QtWidgets import QLabel

    signals = _Signals()
    reason_label = QLabel()
    reason_label.setObjectName("loginPromptText")  # 기존 QSS 의 본문 스타일 재사용
    reason_label.setWordWrap(True)
    reason_label.setVisible(False)

    layout = detail_screen.layout
    index = layout.indexOf(detail_screen.score_block)
    layout.insertWidget(index + 1, reason_label)
    detail_screen.reason_label = reason_label

    current = {"product_id": None, "epoch": 0}

    def on_reason(product_id, text):
        if product_id == current["product_id"] and text:
            reason_label.setText(text)
            reason_label.setVisible(True)

    def on_caution(product_id, text):
        if product_id == current["product_id"] and text:
            detail_screen.caution_label.setText(f"⚠ {text}")
            detail_screen.caution_frame.setVisible(True)

    signals.reason_ready.connect(on_reason)
    signals.caution_ready.connect(on_caution)

    original_set_product = detail_screen.set_product

    def set_product(product_id):
        original_set_product(product_id)
        current["product_id"] = product_id
        current["epoch"] += 1
        my_epoch = current["epoch"]

        from core.state import state
        if not state.logged_in:
            reason_label.setVisible(False)
            return

        analysis = backend.get_analysis(product_id)
        positives_raw = analysis.get("_raw_positive") or []
        cautions_raw = analysis.get("_raw_caution") or []
        product_name = analysis.get("_product_name") or product_id

        fallback = backend._fallback_text(positives_raw, "도움이 되는")
        reason_label.setText(fallback)
        reason_label.setVisible(bool(fallback))

        if not positives_raw and not cautions_raw:
            return

        # 워커 스레드가 시작되기 전에 프로필을 지금 값으로 붙잡아 둔다.
        session_profile = backend._session.profile

        def worker():
            from rag import retriever
            if positives_raw:
                text = retriever.generate_reason_text(product_name, positives_raw,
                                                     session_profile)
                if current["epoch"] == my_epoch:
                    signals.reason_ready.emit(product_id, text)
            if cautions_raw:
                text = retriever.generate_caution_text(product_name, cautions_raw)
                if current["epoch"] == my_epoch:
                    signals.caution_ready.emit(product_id, text)

        threading.Thread(target=worker, daemon=True).start()

    detail_screen.set_product = set_product
    # signals 를 detail_screen 이 들고 있게 해서 GC 로 끊기지 않게 한다.
    detail_screen._glue_signals = signals
