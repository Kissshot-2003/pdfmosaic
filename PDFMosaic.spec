# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
hiddenimports += collect_submodules('pdfmosaic')


a = Analysis(
    ['pdfmosaic.py'],
    pathex=[],
    binaries=[],
    datas=[('templates', 'templates'), ('assets', 'assets')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'torch', 'torchvision', 'torchaudio', 'tensorflow', 'pandas', 'numpy',
        'matplotlib', 'scipy', 'PIL', 'IPython', 'notebook',
        # PyMuPDF 的可选依赖（未调用对应 API）
        'lxml', 'fontTools', '_brotli', 'zopfli',
        # 未使用的 Qt 模块（仅用 QtCore / QtGui / QtWidgets）
        'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick',
        'PySide6.QtQuickWidgets', 'PySide6.QtQuickControls2', 'PySide6.QtPdf',
        'PySide6.QtSvg', 'PySide6.QtSvgWidgets', 'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets', 'PySide6.QtVirtualKeyboard', 'PySide6.QtTest',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# ---------------------------------------------------------------------------
# 打包瘦身（不发行为变更）：
# - Qt 的链接依赖会把未使用的 Qt 模块（Quick/Qml/Network/Pdf/Svg/OpenGL/
#   VirtualKeyboard）与软件 OpenGL、翻译文件、TLS/输入插件一起带入；
#   本程序只使用 QtCore/QtGui/QtWidgets 与 qwindows/qoffscreen 平台插件。
# - 环境 PATH 中其它软件的 libcrypto/libssl（如 elinks）会被误采，一并剔除
#   （Python 自带的 libcrypto-3.dll / libssl-3.dll 保留）。
# - 不使用 UPX（降低杀软误报）。
# ---------------------------------------------------------------------------
_DROP_BINARY_NAMES = {
    'pyside6\\opengl32sw.dll',
    'pyside6\\qt6quick.dll',
    'pyside6\\qt6qml.dll',
    'pyside6\\qt6qmlmodels.dll',
    'pyside6\\qt6qmlmeta.dll',
    'pyside6\\qt6qmlworkerscript.dll',
    'pyside6\\qt6network.dll',
    'pyside6\\qt6pdf.dll',
    'pyside6\\qt6svg.dll',
    'pyside6\\qt6opengl.dll',
    'pyside6\\qt6virtualkeyboard.dll',
    'pyside6\\qtnetwork.pyd',
    'pyside6\\plugins\\platforms\\qdirect2d.dll',
    'pyside6\\plugins\\platforms\\qminimal.dll',
    'pyside6\\plugins\\imageformats\\qpdf.dll',
    'pyside6\\plugins\\imageformats\\qsvg.dll',
    'libcrypto-3-x64.dll',
    'libssl-3-x64.dll',
}
_DROP_BINARY_PREFIXES = (
    'pyside6\\translations\\',
    'pyside6\\plugins\\tls\\',
    'pyside6\\plugins\\networkinformation\\',
    'pyside6\\plugins\\generic\\',
    'pyside6\\plugins\\platforminputcontexts\\',
    'pyside6\\plugins\\iconengines\\',
)


def _keep_binary(entry):
    dest = str(entry[0]).replace('/', '\\').lower()
    if dest in _DROP_BINARY_NAMES:
        return False
    return not dest.startswith(_DROP_BINARY_PREFIXES)


a.binaries = [e for e in a.binaries if _keep_binary(e)]
a.datas = [
    e for e in a.datas
    if not str(e[0]).replace('/', '\\').lower().startswith('pyside6\\translations\\')
]

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PDFMosaic',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/PDFMosaic.ico'],
    version='version_info.txt',
)
