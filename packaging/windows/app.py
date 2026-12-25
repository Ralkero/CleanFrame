"""CleanFrame.exe: the window."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from cleanframe.ui.app import run

    sys.exit(run(sys.argv[1:]))
