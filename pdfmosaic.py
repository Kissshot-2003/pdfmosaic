"""脚本入口：``python pdfmosaic.py cut ...``，等价于 ``python -m pdfmosaic``。"""

import sys

from pdfmosaic.cli import main

if __name__ == "__main__":
    sys.exit(main())
