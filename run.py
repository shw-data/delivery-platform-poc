#!/usr/bin/env python
"""Entry point of the delivery side, on Windows:  python run.py <command> [args] [--mode fake|api|omnigent]"""
import subprocess
import sys
import warnings
from pathlib import Path

if not sys.flags.utf8_mode:      # same file encoding on every machine
    sys.exit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
warnings.filterwarnings("ignore")

from dp import delivery  # noqa: E402

sys.exit(delivery.main(sys.argv[1:]))
