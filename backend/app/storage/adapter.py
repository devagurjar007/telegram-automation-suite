"""Pluggable file storage adapter (local disk implemented, S3-compatible ready)."""

from __future__ import annotations

import hashlib
import os
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    size_bytes: int
    sha256: str


class StorageBackend(ABC):
    @abstractmethod
    def save_stream(self, stream: BinaryIO, suffix: str = "", max_bytes: int = 50 * 1024 * 1024) -> StoredFile:
        ...

    @abstractmethod
    def open_read(self, storage_key: str) -> BinaryIO:
        ...

    @abstractmethod
    def delete(self, storage_key: str) -> bool:
        ...

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        ...


class LocalDiskStorageAdapter(StorageBackend):
    """Stores files outside web root using UUID keys and SHA-256 verification."""

    def __init__(self, root_path: str) -> None:
        self.root = Path(root_path).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, storage_key: str) -> Path:
        candidate = (self.root / storage_key).resolve()
        if not str(candidate).startswith(str(self.root) + os.sep):
            raise ValueError("Invalid storage key (path traversal blocked)")
        return candidate

    def save_stream(self, stream: BinaryIO, suffix: str = "", max_bytes: int = 50 * 1024 * 1024) -> StoredFile:
        safe_suffix = "".join(ch for ch in suffix.lower() if ch.isalnum() or ch == ".")[:12]
        key = f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}{safe_suffix}"
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)

        hasher = hashlib.sha256()
        total = 0
        try:
            with open(target, "wb") as out:
                while chunk := stream.read(64 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"File exceeds maximum allowed size ({max_bytes} bytes)")
                    hasher.update(chunk)
                    out.write(chunk)
        except Exception:
            if target.exists():
                target.unlink()
            raise

        return StoredFile(storage_key=key, size_bytes=total, sha256=hasher.hexdigest())

    def open_read(self, storage_key: str) -> BinaryIO:
        return open(self._safe_path(storage_key), "rb")

    def delete(self, storage_key: str) -> bool:
        path = self._safe_path(storage_key)
        if path.exists():
            path.unlink()
            return True
        return False

    def exists(self, storage_key: str) -> bool:
        return self._safe_path(storage_key).exists()
