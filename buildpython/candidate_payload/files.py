"""Bounded regular-file snapshots and exclusive fd-relative payload output."""

import os
import re
import stat
from pathlib import Path

MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_FILES = 512


def read_file(name: str | Path, *, directory: int | None = None) -> bytes:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as source:
        details = os.fstat(source.fileno())
        if not stat.S_ISREG(details.st_mode) or details.st_size > MAX_FILE:
            raise ValueError("Payload input must be a bounded regular file.")
        data = source.read(MAX_FILE + 1)
    if len(data) != details.st_size or len(data) > MAX_FILE:
        raise ValueError("Payload input changed size or exceeded its bound.")
    return data


def read_tree(root: Path, *, source: bool = False) -> dict[str, bytes]:
    """No directory symlinks/FIFOs/sockets; source bytecode alone is excluded.

    The caller owns trusted, cooperative parent directories. fd-relative descent
    prevents redirected child symlinks; this is not a hostile-filesystem sandbox.
    """
    files: dict[str, bytes] = {}
    folded: set[str] = set()
    total = 0

    def descend(directory: int, prefix: str, depth: int) -> None:
        nonlocal total
        names = os.listdir(directory)
        if len(names) > MAX_FILES or depth > 12:
            raise ValueError("Payload directory inventory exceeds its bound.")
        for name in sorted(names):
            if re.fullmatch(r"[A-Za-z0-9_+.-]+", name) is None or name in {".", ".."}:
                raise ValueError("Unsafe payload path.")
            mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise ValueError("Payload symlink or special entry is forbidden.")
            if source and name == "__pycache__" and stat.S_ISDIR(mode):
                continue
            relative = prefix + name
            if relative.casefold() in folded or len(folded) >= MAX_FILES:
                raise ValueError("Duplicate or excessive payload inventory.")
            folded.add(relative.casefold())
            if stat.S_ISDIR(mode):
                child = os.open(
                    name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory
                )
                try:
                    descend(child, relative + "/", depth + 1)
                finally:
                    os.close(child)
            else:
                if mode & 0o7111:
                    raise ValueError("Executable or privileged payload entry is forbidden.")
                data = read_file(name, directory=directory)
                total += len(data)
                if total > MAX_TOTAL:
                    raise ValueError("Payload exceeds total size bound.")
                files[relative] = data

    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        descend(directory, "", 0)
    finally:
        os.close(directory)
    return files


def write_tree(output: Path, members: dict[str, bytes], completion: bytes) -> None:
    """Fresh output only; failed writes leave incomplete evidence, never clean it."""
    if output.name in {"", ".", ".."}:
        raise ValueError("Expected a fresh named output directory.")
    parent = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.mkdir(output.name, mode=0o700, dir_fd=parent)
        root = os.open(output.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            directories = {"": root}
            try:
                for name, data in [
                    *sorted(members.items()),
                    ("candidate-payload.json", completion),
                ]:
                    parts = name.split("/")
                    prefix = ""
                    for part in parts[:-1]:
                        next_prefix = prefix + part + "/"
                        if next_prefix not in directories:
                            os.mkdir(part, mode=0o700, dir_fd=directories[prefix])
                            directories[next_prefix] = os.open(
                                part,
                                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                dir_fd=directories[prefix],
                            )
                        prefix = next_prefix
                    descriptor = os.open(
                        parts[-1],
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600,
                        dir_fd=directories[prefix],
                    )
                    with os.fdopen(descriptor, "wb") as target:
                        target.write(data)
                        target.flush()
                        os.fsync(target.fileno())
                for directory in reversed(list(directories.values())):
                    os.fsync(directory)
            finally:
                for directory in directories.values():
                    if directory != root:
                        os.close(directory)
        finally:
            os.close(root)
        os.fsync(parent)
    finally:
        os.close(parent)
