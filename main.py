import sys
from pathlib import Path

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget

from screens.home_screen import HomeScreen
from screens.product_list_screen import ProductListScreen
from screens.product_detail_screen import ProductDetailScreen
from screens.myinfo_screen import MyInfoScreen
from screens.login_dialog import LoginDialog
from core.state import state

BASE_DIR = Path(__file__).parent
FONT_DIR = BASE_DIR / "resources" / "fonts"
QSS_PATH = BASE_DIR / "resources" / "style.qss"


def load_bundled_fonts():
    for font_file in FONT_DIR.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font_file))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("스킨매치")
        self.resize(480, 800)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.home = HomeScreen()
        self.product_list = ProductListScreen()
        self.product_detail = ProductDetailScreen()
        self.myinfo = MyInfoScreen()

        for w in (self.home, self.product_list, self.product_detail, self.myinfo):
            self.stack.addWidget(w)

        self.home.open_login.connect(self._open_login)
        self.home.open_myinfo.connect(self._go_myinfo)
        self.home.category_selected.connect(self._go_list)

        self.product_list.back_home.connect(self._go_home)
        self.product_list.product_selected.connect(self._go_detail)

        self.product_detail.back_list.connect(lambda: self.stack.setCurrentWidget(self.product_list))
        self.product_detail.open_login.connect(self._open_login)

        self.myinfo.back_home.connect(self._go_home)
        self.myinfo.logged_out.connect(self._go_home)

        self._go_home()

    def _open_login(self):
        dialog = LoginDialog(self)
        if dialog.exec():
            self.home.refresh()
            # 로그인 전에 보고 있던 화면도 다시 그린다. 안 그리면 상세 화면에
            # 로그인 유도 카드가 그대로 남는다.
            if not state.logged_in:
                return
            current = self.stack.currentWidget()
            if current is self.product_detail and state.current_product_id:
                self.product_detail.set_product(state.current_product_id)
            elif current is self.myinfo:
                self.myinfo.refresh()

    def _go_home(self):
        self.home.refresh()
        self.stack.setCurrentWidget(self.home)

    def _go_list(self, category):
        self.product_list.set_category(category)
        self.stack.setCurrentWidget(self.product_list)

    def _go_detail(self, product_id):
        self.product_detail.set_product(product_id)
        self.stack.setCurrentWidget(self.product_detail)

    def _go_myinfo(self):
        self.myinfo.refresh()
        self.stack.setCurrentWidget(self.myinfo)


def main():
    app = QApplication(sys.argv)
    load_bundled_fonts()
    with open(QSS_PATH, encoding="utf-8") as f:
        app.setStyleSheet(f.read())

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
