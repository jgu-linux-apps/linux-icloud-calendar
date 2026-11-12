#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if __name__ == "__main__" and "--update-icon" in sys.argv:
    from lic import dockicon  # no Qt: fast, used by the systemd user timer
    dockicon.install()
    sys.exit(0)

from lic.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
