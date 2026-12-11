"""脚本入口：``python pdfcut.py cut ...``，等价于 ``python -m pdfcut``。"""

import sys

from pdfcut.cli import main

if __name__ == "__main__":
    sys.exit(main())
