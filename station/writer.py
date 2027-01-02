"""Mesh monitor station: writes a file whole or not at all.

A reader sees the old content or the new one, never a part. When a write fails, for example on a full card, the old file
stays as it was and nothing half done is left behind.
"""
import contextlib
import os
import tempfile


def write(path, content, mode=0o600, mark=".new-"):
    """mode: who may read the file, whatever the umask says. mark: how the name of the unfinished file begins. Each program has its
    own, so that it can clear up after a power cut and does not touch what another one is writing."""
    raw = content.encode() if isinstance(content, str) else content
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=mark)
    try:
        with os.fdopen(handle, "wb") as out:
            os.fchmod(out.fileno(), mode)
            out.write(raw)
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise
