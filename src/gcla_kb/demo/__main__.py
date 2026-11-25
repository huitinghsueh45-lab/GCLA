"""支援 `python -m gcla_kb.demo check|calibrate` 執行入口。"""

import sys

from gcla_kb.demo.check import main

if __name__ == "__main__":
    sys.exit(main())
