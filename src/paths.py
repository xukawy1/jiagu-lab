"""One place that decides where the app's data lives.

The source tree used to derive every path from ``__file__``. That works while
running from the repo, but a frozen exe has no source tree: ``__file__`` points
into PyInstaller's temporary extraction directory, which is deleted on exit.
So the runtime root is:

  1. ``JIAGU_ROOT`` if explicitly set (tests, portable installs),
  2. the directory containing the exe when frozen,
  3. the repo root when running from source.

Data and the web UI sit next to the executable on purpose. The 1.9 GB rubbing
archive cannot be embedded in an exe, and keeping the JSON files external lets
a user swap in a newer corpus without rebuilding the program.
"""

import os
import sys


def detect_root():
    env = os.environ.get("JIAGU_ROOT")
    if env:
        return os.path.abspath(env)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


ROOT = detect_root()


def data(*parts):
    return os.path.join(ROOT, "data", *parts)


def web(*parts):
    return os.path.join(ROOT, "web", *parts)
