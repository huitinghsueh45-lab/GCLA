"""支援 `python -m gcla_kb.gen ...` 執行入口。"""

import sys

from gcla_kb.gen.cli import main

if __name__ == "__main__":
    sys.exit(main())
