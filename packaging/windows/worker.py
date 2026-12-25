"""CleanFrameWorker.exe: does the video and AI work for the window, and everything that is possible from a terminal.

A separate program, because ``CleanFrame.exe`` cannot use a console. It has no icon in the task bar and no window.
"""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from cleanframe.__main__ import command

    sys.exit(command(sys.argv[1:] or ["--help"]))
