"""兼容入口：PDFCut 已更名为 PDFMosaic（V2.2.0）。

保留一个版本：打印迁移提示后把参数原样转发给 ``pdfmosaic.cli.main``，
不会静默失败。请改用 ``python -m pdfmosaic`` 或 ``dist\\PDFMosaic.exe``。
"""

import multiprocessing
import sys

MESSAGE = "PDFCut 已更名为 PDFMosaic，请改用 python -m pdfmosaic"


def main(argv: list[str] | None = None) -> int:
    print(MESSAGE, file=sys.stderr)
    from pdfmosaic.cli import main as mosaic_main

    return mosaic_main(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
