"""Path containment for the custom tools. FilesystemBackend does not protect functions we write ourselves."""

import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath


class PathRejected(ValueError):
    """The requested path is not allowed. Nothing was read or written."""


def redact(text: str, *folders: Path) -> str:
    """Remove local folder names from a message that goes into reports, logs or a model's context."""
    roots = {Path(sys.prefix), Path(sys.base_prefix), Path.home(), *folders}
    names = {str(path) for root in roots for path in (root, root.resolve())}
    for name in sorted(names - {"/"}, key=len, reverse=True):
        text = text.replace(name, "[local]")
    return text


def _contained(root: Path, path: Path) -> Path:
    root, resolved = root.resolve(), path.resolve()  # resolve() also follows symlinks
    if not resolved.is_relative_to(root):
        raise PathRejected("the path resolves outside the working folder")
    return resolved


def _parts(value: str) -> tuple[str, ...]:
    if not value or "\x00" in value or "\\" in value:
        raise PathRejected("the path is empty or contains a forbidden character")
    if PurePosixPath(value).is_absolute() or PureWindowsPath(value).drive or value.startswith("~"):
        raise PathRejected("absolute paths are not allowed; use a path relative to the working folder")
    parts = PurePosixPath(value).parts
    if ".." in parts:
        raise PathRejected("'..' is not allowed")
    return parts


def resolve_input(root: Path, relative: str) -> Path:
    """An existing regular file inside `root`, given as a relative path."""
    path = _contained(root, root.joinpath(*_parts(relative)))
    if not path.is_file():
        raise PathRejected(f"no such file in the working folder: {relative}")
    return path


def resolve_output_dir(root: Path, relative: str) -> Path:
    """A folder inside `root`; created if missing."""
    path = _contained(root, root.joinpath(*_parts(relative)))
    path.mkdir(parents=True, exist_ok=True)
    return path


def check_output_name(name: str) -> str:
    """A bare .pptx file name. Returns the stem."""
    parts = _parts(name)
    if len(parts) != 1 or "/" in name:
        raise PathRejected("output_name must be a file name only, without folders")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,60}\.pptx", name):
        raise PathRejected("output_name must look like deck.pptx (letters, digits, '-' and '_')")
    return name.removesuffix(".pptx")
