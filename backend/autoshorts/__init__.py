"""AutoShorts: automated short-video studio."""

import os as _os
from importlib import metadata as _metadata
from pathlib import Path as _Path

# backend/VERSION is the one place the version is written. Installed copies carry it in their package metadata.
_file = _Path(__file__).resolve().parent.parent / "VERSION"
try:
    __version__ = _file.read_text().strip() if _file.exists() else _metadata.version("autoshorts")
except _metadata.PackageNotFoundError:
    __version__ = "0"

# The project used to be called ClipForge: keep old CLIPFORGE_* environment variables working.
for _k, _v in list(_os.environ.items()):
    if _k.startswith("CLIPFORGE_") and "AUTOSHORTS_" + _k[10:] not in _os.environ:
        _os.environ["AUTOSHORTS_" + _k[10:]] = _v
