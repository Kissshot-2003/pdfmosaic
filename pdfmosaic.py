"""脚本入口：``python pdfmosaic.py cut ...``，等价于 ``python -m pdfmosaic``。"""

import multiprocessing
import sys

from pdfmosaic.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
