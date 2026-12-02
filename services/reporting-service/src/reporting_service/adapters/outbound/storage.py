from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LocalFileStorage:
    """Docker volume'u. Excel geçici dosyaya yazılıp atomik `rename` edilir; indiren taraf
    yarım dosya görmez."""

    CHUNK = 64 * 1024

    def __init__(self, root: str) -> None:
        self._root = Path(root)

    def _resolve(self, path: str) -> Path:
        target = (self._root / path).resolve()
        if self._root.resolve() not in target.parents:
            raise ValueError("Geçersiz dosya yolu")
        return target

    @contextmanager
    def atomic(self, path: str) -> Iterator[str]:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=".xlsx")
        os.close(fd)
        try:
            yield tmp
            os.replace(tmp, target)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def size(self, path: str) -> int:
        return self._resolve(path).stat().st_size

    def open(self, path: str) -> Iterator[bytes]:
        handle = self._resolve(path).open("rb")  # FileNotFoundError burada, yanıt başlamadan

        def chunks() -> Iterator[bytes]:
            with handle:
                while chunk := handle.read(self.CHUNK):
                    yield chunk

        return chunks()

    def delete(self, path: str) -> None:
        self._resolve(path).unlink(missing_ok=True)
