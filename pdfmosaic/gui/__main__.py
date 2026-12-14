"""``python -m pdfmosaic.gui`` 入口。"""

import sys

from .app import run

if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
