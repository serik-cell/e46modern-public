"""Stage one re-encoded PNG for a specific local Codex terminal."""

import os
import re
import sys
import tempfile
from pathlib import Path


def save_image(token: str, data: bytes) -> Path:
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 16 * 1024**2:
        raise ValueError
    folder = Path("/tmp") / ("e46-clip-" + token)  # noqa: S108 - private session directory
    info = folder.lstat()
    if info.st_uid != os.getuid() or info.st_mode != 0o40700:
        raise PermissionError
    with tempfile.NamedTemporaryFile(
        dir=folder, prefix="paste-", suffix=".png", delete=False
    ) as image:
        image.write(data)
        return Path(image.name)


if __name__ == "__main__":
    print(save_image(sys.argv[1], sys.stdin.buffer.read(16 * 1024**2 + 1)))
