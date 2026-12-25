"""Silent Guardian - 2-minute demo for judges.

    python demo.py           # paced for presenting
    python demo.py --fast    # no pauses
    python demo.py --live    # also send real WhatsApp messages (needs .env)
"""

import sys

from silent_guardian.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["demo", *sys.argv[1:]]))
