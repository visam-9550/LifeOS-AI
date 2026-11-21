"""Private file storage for uploaded statements.

Files are written under a configured directory that is never served by the web server. Storage keys are generated here
(`<user id>/<random>.dat`), so a user-supplied file name can never reach the filesystem path and path traversal is impossible.
"""
import asyncio
import re
import uuid
from pathlib import Path

_KEY = re.compile(r"^[0-9a-f]{24}/[0-9a-f]{32}\.dat$")


class FileStoreError(Exception):
    pass


class LocalFileStore:
    def __init__(self, root: str) -> None:
        self._root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        if not _KEY.match(key):
            raise FileStoreError("invalid storage key")
        path = (self._root / key).resolve()
        if self._root not in path.parents:  # defence in depth: the resolved path must stay inside the storage root
            raise FileStoreError("invalid storage key")
        return path

    async def save(self, user_id: str, data: bytes) -> str:
        key = f"{user_id}/{uuid.uuid4().hex}.dat"
        path = self._path(key)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            try:
                path.chmod(0o600)  # owner-only where the platform supports it
            except OSError:
                pass

        await asyncio.to_thread(write)
        return key

    async def read(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as exc:
            raise FileStoreError("stored file is missing") from exc

    async def delete(self, key: str) -> None:
        path = self._path(key)
        await asyncio.to_thread(lambda: path.unlink(missing_ok=True))
