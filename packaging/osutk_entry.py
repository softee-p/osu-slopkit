"""PyInstaller entry point: `osutk` with no arguments opens the desktop window."""
import sys

from osutk.cli import main

if __name__ == "__main__":
    args = sys.argv[1:]
    sys.exit(main(args or ["desktop"]))
