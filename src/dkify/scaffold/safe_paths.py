"""Project-relative path guard for retirement writes and deletes. [NOLOG]"""

from pathlib import Path


def safe_project_path(project_root: Path, path: Path) -> bool:
    """Reject linked components and paths resolving outside the project."""
    try:
        relative = path.relative_to(project_root)
    except ValueError:
        return False
    if not relative.parts or any(part in (".", "..") for part in relative.parts):
        return False
    cursor = project_root
    for part in relative.parts:
        cursor /= part
        if cursor.is_symlink():
            return False
    return path.resolve().is_relative_to(project_root.resolve())
