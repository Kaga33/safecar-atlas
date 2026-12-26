"""Local, operator-controlled inputs and outputs kept outside Git worktrees."""
import os
from pathlib import Path, PureWindowsPath
import re
import stat


def _check_windows_path(path: PureWindowsPath) -> None:
    """Reject device names and special Windows syntax before any filesystem lookup."""
    if not re.fullmatch(r"[a-zA-Z]:", path.drive) or any(
        re.search(r'[:<>|?*"\x00-\x1f]|[. ]$', part)
        or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", part.partition(".")[0].rstrip().upper())
        for part in path.parts[1:] if part != ".."
    ):
        raise ValueError("请使用本机普通路径")


def local_path(path: Path, *, allow_parent_steps=False) -> Path:
    """Inspect the original spelling, including every ancestor, before normalizing."""
    if str(path).startswith(("//", "\\\\")):
        raise ValueError("请使用本机路径，不能使用网络共享")
    if os.name == "nt" and path.drive and not path.is_absolute():
        raise ValueError("请勿使用相对盘符路径")
    path = Path.cwd() / path
    if os.name == "nt":
        _check_windows_path(path)
    if ".." in path.parts and not allow_parent_steps:
        raise ValueError("请使用不含父目录跳转的路径")
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("路径不能包含符号链接或重解析点")
        if not stat.S_ISDIR(info.st_mode) and not (
            item == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        ):
            raise ValueError("请使用独立普通文件和目录")
    return path.resolve()


def external_path(path: Path, repo: Path, *, allow_parent_steps=False) -> Path:
    checked = local_path(path, allow_parent_steps=allow_parent_steps)
    root = repo.resolve()
    if checked.is_relative_to(root) or root.is_relative_to(checked):
        raise ValueError("请使用仓库外的独立目录，不能与仓库相互包含")
    for directory in (*reversed(checked.parents), checked):
        if directory == checked and checked.is_file():
            continue
        try:
            (directory / ".git").lstat()
        except FileNotFoundError:
            continue
        raise ValueError("请使用仓库外的独立目录")
    return checked
