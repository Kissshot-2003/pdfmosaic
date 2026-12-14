"""QApplication / MainWindow 生命周期。

``QT_QPA_PLATFORM=offscreen`` 时也能构建窗口与导出，供自动化测试使用。
"""

from __future__ import annotations

import os
import sys

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from .mainwindow import MainWindow

# 中文字体候选（Windows 常见路径）；找不到时退回系统默认字体
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyh.ttf",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
)


def resource_path(name: str) -> str:
    """打包（PyInstaller onefile）或源码运行时定位随附资源。"""
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, name)


def app_icon() -> QIcon:
    path = resource_path(os.path.join("assets", "PDFMosaic.ico"))
    return QIcon(path) if os.path.isfile(path) else QIcon()


def _install_ui_font(app: QApplication) -> None:
    """显式加载中文字体：offscreen 平台下默认字体常缺中文，会显示成方块。"""
    for path in _FONT_CANDIDATES:
        if not os.path.isfile(path):
            continue
        font_id = QFontDatabase.addApplicationFont(path)
        if font_id < 0:
            continue
        families = QFontDatabase.applicationFontFamilies(font_id)
        if not families:
            continue
        app.setFont(QFont(families[0], 10))
        return


def create_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv) if argv is not None else sys.argv[:1])
    app.setApplicationName("PDFMosaic")
    app.setApplicationVersion("2.2.0")
    app.setStyle("Fusion")
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    _install_ui_font(app)
    return app


def open_paths(window, paths: list[str] | None) -> None:
    """按扩展名打开：工程文件走 load_project，其余按 PDF 打开。"""
    if not paths:
        return
    projects = [p for p in paths if p.lower().endswith((".pdfmosaic", ".pdfcut"))]
    pdfs = [p for p in paths if p not in projects]
    if projects:
        window.load_project(projects[0])
    if pdfs:
        window.load_files(pdfs)


def create_window(
    paths: list[str] | None = None, size: tuple[int, int] = (1440, 900)
) -> tuple[QApplication, MainWindow]:
    """创建（不显示）主窗口，测试与截图用。"""
    app = create_app()
    window = MainWindow()
    window.setWindowIcon(app.windowIcon())
    window.resize(*size)
    open_paths(window, paths)
    return app, window


def run(paths: list[str] | None = None) -> int:
    app = create_app()
    window = MainWindow()
    window.setWindowIcon(app.windowIcon())
    open_paths(window, paths)
    window.show()
    window.raise_()
    return app.exec()
