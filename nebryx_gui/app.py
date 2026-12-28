"""NEBRYX system center. Native window decorations work on X11 and Wayland."""
import os
import shlex
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QBoxLayout, QFrame, QLayout, QMainWindow, QPushButton, QScrollArea

from nebryx_cli import api, __version__
from nebryx_cli.api import ReadOnlyPreview
from . import pages
from .jobs import Jobs
from .theme import apply_theme, icon, theme_name
from .widgets import box, button, details, label, row


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NEBRYX")
        self.setWindowIcon(icon("nebryx"))
        self.jobs = Jobs(self, self._finished)
        self.stack = []
        self.current = None
        self.system = ""
        available = self.screen().availableGeometry()
        self.resize(min(1440, available.width()), min(960, available.height() - 48))
        self.setMinimumSize(720, 480)
        self.configure(api.settings())
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.back)
        QShortcut(QKeySequence("Esc"), self, activated=self.escape)
        QShortcut(QKeySequence("F5"), self, activated=self.refresh)
        QApplication.styleHints().colorSchemeChanged.connect(self._appearance_changed)

    def tr_text(self, ru, en):
        return ru if self.config["language"] == "ru" else en

    def _appearance_changed(self):
        if self.config["theme"] == "system" and not self.jobs.writing:
            self.configure(self.config)

    def configure(self, config):
        self.config = config
        self.theme = theme_name(config["theme"])
        apply_theme(self, self.theme, config["large_text"])
        tr = self.tr_text
        root = box(gap=0)
        self.setCentralWidget(root)
        bar = box("bar", horizontal=True, pad=(24, 4, 20, 4), gap=18)
        bar.setFixedHeight(56)
        bar.layout().addWidget(label("NEBRYX   /   UNIVERSAL", 14, bold=True, wrap=False))
        self.back_button = button(tr("Назад", "Back"), self.back, "flat")
        self.back_button.setToolTip("Alt+Left")
        bar.layout().addWidget(self.back_button)
        bar.layout().addStretch()
        bar.layout().addWidget(button(__version__, self.about, "flat",
                                      name=tr("О программе", "About"), art=icon("info", self.theme)))
        root.layout().addWidget(bar)
        main = box(horizontal=True, gap=0)
        root.layout().addWidget(main, 1)
        self.rail = box("rail", pad=(12, 20, 12, 20), gap=7)
        main.layout().addWidget(self.rail)
        sidebar = self.rail.layout()
        brand = box(horizontal=True, pad=(4, 0, 4, 0), gap=12)
        logo = label("", wrap=False)
        logo.setPixmap(icon("nebryx").pixmap(QSize(50, 50), self.devicePixelRatioF()))
        brand.layout().addWidget(logo)
        self.brand_name = box(gap=0)
        self.brand_name.layout().addWidget(label("NEBRYX", 22, bold=True, wrap=False))
        self.brand_name.layout().addWidget(label("System center", 12, "muted", wrap=False))
        brand.layout().addWidget(self.brand_name, 1)
        sidebar.addWidget(brand)
        self.nav_title = label("   " + tr("УПРАВЛЕНИЕ", "MANAGEMENT"), 11, "muted", True, False)
        self.nav_title.setContentsMargins(0, 28, 0, 4)
        sidebar.addWidget(self.nav_title)
        self.nav = {}
        for page, (title, _, _) in pages.PAGES.items():
            caption = tr(*title)
            item = button(caption, lambda key=page: self.navigate(key), "nav", art=icon(page, self.theme))
            item.setIconSize(QSize(22, 22))
            item.setCheckable(True)
            item.setToolTip(caption)
            sidebar.addWidget(item)
            self.nav[page] = item
        sidebar.addStretch()
        self.os_card = box("row", pad=16)
        self.os_card.setMinimumHeight(88)
        self.platform = label(self.system or tr("Не определено", "Unknown"), 14, bold=True)
        self.os_card.layout().addWidget(self.platform)
        self.os_card.layout().addWidget(label(tr("Локальный режим", "Local mode"), 12, "muted"))
        sidebar.addWidget(self.os_card)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        main.layout().addWidget(self.scroll, 1)
        self._fit()
        self.navigate(self.current or "overview", remember=False)

    def _fit(self):
        compact = self.width() < (1300 if self.config["large_text"] else 1120)
        short = self.height() < 740
        self.rail.setFixedWidth(82 if compact else (290 if self.config["large_text"] else 258))
        self.brand_name.setVisible(not compact)
        self.nav_title.setVisible(not compact and not short)
        self.os_card.setVisible(not compact and not short)
        self.rail.layout().setSpacing(3 if short else 9)
        for item in self.nav.values():
            item.setFixedHeight(38 if self.height() < 550 else (44 if short else 50))
            item.setText("" if compact else "  " + item.accessibleName())
            if item.property("compact") != compact:
                item.setProperty("compact", compact)
                item.style().unpolish(item)
                item.style().polish(item)

        if hasattr(self, "content") and self.scroll.widget():
            for panel in self.content.findChildren(QFrame, "columns"):
                self.fit_columns(panel)

    def fit_columns(self, panel):
        direction = QBoxLayout.Direction
        stack = self.width() < 940
        panel.layout().setDirection(direction.TopToBottom if stack else direction.LeftToRight)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "nav"):
            self._fit()

    def keyPressEvent(self, event):
        # A compositor without window activation can deliver the key event
        # without triggering the application shortcut (e.g. bare Xvfb).
        if event.key() == Qt.Key.Key_Escape:
            self.escape()
            return
        focus = self.focusWidget()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(focus, QPushButton):
            focus.click()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.jobs.writing:
            event.ignore()
            return
        self.jobs.cancel()
        super().closeEvent(event)

    def escape(self):
        if self.jobs.job:
            if not self.jobs.writing:
                self.jobs.cancel()
                self.cancelled()
        else:
            self.back()

    def back(self):
        if self.stack and not self.jobs.writing:
            self.navigate(self.stack.pop(), remember=False)

    def refresh(self):
        self.navigate(self.current, remember=False)

    def navigate(self, page, remember=True):
        if self.jobs.writing:
            return
        self.jobs.cancel()
        if remember and self.current and self.current != page:
            self.stack.append(self.current)
        self.current = page
        self.back_button.setVisible(bool(self.stack))
        for key, item in self.nav.items():
            item.setChecked(page == key)
        view = box("page", pad=(32, 24, 32, 32), gap=10)
        view.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.scroll.setWidget(view)
        title, subtitle, build = pages.PAGES[page]
        heading = box(horizontal=True, gap=14)
        text = box(gap=12)
        text.layout().addWidget(label(self.tr_text(*title), 29, bold=True))
        text.layout().addWidget(label(self.tr_text(*subtitle), 15, "muted"))
        heading.layout().addWidget(text, 1)
        heading.layout().addWidget(button(self.tr_text("Обновить", "Refresh"), self.refresh,
                                         art=icon("updates", self.theme)))
        view.layout().addWidget(heading)
        view.layout().addSpacing(4)
        self.notice = box()
        self.notice.hide()
        view.layout().addWidget(self.notice)
        self.content = box(gap=10)
        view.layout().addWidget(self.content)
        view.layout().addStretch()
        self.scroll.verticalScrollBar().setValue(0)
        build(self)

    def about(self):
        details(self, self.tr_text("О программе", "About"),
                f"NEBRYX {__version__}  /  Universal\n\n"
                "© 2026 vakarman-dev\nMIT License\nhttps://github.com/vakarman-dev/NEBRYX",
                symbol="nebryx")

    def add(self, widget):
        self.content.layout().addWidget(widget)

    def section(self, text):
        self.content.layout().addSpacing(18)
        self.add(label(text, 19, bold=True))

    def message(self, symbol="", title="", detail="", action=None):
        layout = self.notice.layout()
        while layout.count():
            old = layout.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        if symbol:
            layout.addWidget(row(self.theme, symbol, title, detail, action=action))
            self.scroll.verticalScrollBar().setValue(0)
        self.notice.setVisible(bool(symbol))

    def cancelled(self):
        self.message("close", self.tr_text("Операция отменена", "Operation cancelled"))

    def read(self, work, done):
        if self.jobs.writing:
            return
        tr = self.tr_text
        self.message("search", tr("Получение данных…", "Loading…"),
                     action=button(tr("Отмена", "Cancel"), self.escape))
        self.jobs.start(work, done)

    def write(self, work, done, *, terminal=False):
        if self.jobs.job:
            return
        tr = self.tr_text
        self.rail.setEnabled(False)
        self.content.setEnabled(False)
        self.back_button.setEnabled(False)
        self.message("terminal" if terminal else "storage",
                     tr("Выполняется…", "Working…"),
                     tr("Продолжите в терминале", "Continue in the terminal") if terminal else "")
        self.jobs.start(work, done, write=True)

    def _finished(self, work, done, value, error, writing):
        tr = self.tr_text
        self.rail.setEnabled(True)
        self.content.setEnabled(True)
        self.back_button.setEnabled(True)
        self.message()
        if isinstance(error, api.Cancelled):
            self.cancelled()
        elif error:
            timeout = isinstance(error, TimeoutError)
            title = tr("Истекло время ожидания", "Timed out") if timeout else tr("Ошибка", "Failed")
            retry = None if writing else button(tr("Повторить", "Retry"), lambda: self.read(work, done))
            self.message("error", title, str(error), retry)
        else:
            done(value)

    def success(self, text):
        self.message("check", self.tr_text("Готово", "Done"), str(text),
                     button(self.tr_text("История", "History"), lambda: self.navigate("history")))

    def plan(self, args):
        self.read(lambda: api.plan(args), lambda text: self.confirm(text, args))

    def confirm(self, text, args):
        tr = self.tr_text
        if isinstance(text, ReadOnlyPreview):
            details(self, tr("Изменений нет", "No changes"), text)
            return
        explanation = tr("Проверьте план. Авторизация и подтверждение менеджера выполняются в терминале.",
                         "Review the plan. Authorize and confirm with the package manager in a terminal.")
        command = shlex.join(["nebryx", *args])
        if details(self, tr("Подтверждение", "Confirmation"), f"{text}\n\n{command}\n\n{explanation}",
                   tr("Продолжить в терминале", "Continue in terminal"), symbol="terminal"):
            self.write(lambda: api.apply(args), self.success, terminal=True)
        else:
            self.cancelled()


def run(args=None):
    if os.geteuid() == 0:
        print("NEBRYX GUI requires a regular user account.", file=sys.stderr)
        return 2
    app = QApplication([sys.argv[0], *(args or ())])
    app.setApplicationName("NEBRYX")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("nebryx")
    window = Window()
    window.show()
    return app.exec()
