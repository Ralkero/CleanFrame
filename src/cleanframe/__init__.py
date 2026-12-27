"""CleanFrame: paint over something in a video, get it removed."""

# The only place where the version is written. Everything else, from the installer to the release tag, reads it here.
__version__ = "0.4.0-preview.3"

import os as _os

if _os.environ.get("CLEANFRAME_KEEP_OUT"):  # Tests and tools: refuse to touch the user's real data.
    from . import guard as _guard  # noqa: F401
