"""文件查找工具: 供各业务入口定位输入文件。

所有匹配都走 ``glob_any``,它会把模式末尾的 ``.xlsx`` 同时展开为 ``.xlsx/.xls/.csv``,
这样各来源注册表里的 pattern 只需写一种格式,不必为支持 xls/csv 逐个改。
"""

from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path

SUPPORTED_FORMATS = (".xlsx", ".xls", ".csv")


def expand_pattern(pattern: str) -> list[str]:
    """把 ``*.xlsx`` 展开成三种受支持格式。"""
    lower = pattern.lower()
    if lower.endswith(".xlsx"):
        stem = pattern[: -len(".xlsx")]
        return [pattern, f"{stem}.xls", f"{stem}.csv"]
    return [pattern]


def _skip(name: str) -> bool:
    # Excel 打开文件时会生成 ~$xxx.xlsx 锁定文件,读它会抛权限错;我们自己的半成品也跳过
    return name.startswith("~$") or ".partial" in name


def glob_any(directory: str | Path, patterns: tuple[str, ...] | list[str]) -> list[Path]:
    """在目录下按模式查找受支持格式的文件(大小写不敏感,结果按文件名排序)。"""
    target = Path(directory)
    if not target.is_dir():
        return []

    expanded: list[str] = []
    for pattern in patterns:
        expanded.extend(expand_pattern(pattern))
    expanded_lower = [item.lower() for item in expanded]

    found: dict[str, Path] = {}
    for path in target.iterdir():
        if not path.is_file() or _skip(path.name):
            continue
        name_lower = path.name.lower()
        if any(fnmatch(name_lower, pattern) for pattern in expanded_lower):
            found[path.name] = path
    return sorted(found.values(), key=lambda path: path.name)


def find_latest(directory: Path, pattern: str) -> Path:
    """返回目录下匹配该模式(含 xls/csv)、修改时间最新的文件。

    :raises FileNotFoundError: 目录不存在,或目录下没有匹配文件
    """
    if not directory.is_dir():
        raise FileNotFoundError(f"目录不存在: {directory}")

    candidates = glob_any(directory, (pattern,))
    if not candidates:
        raise FileNotFoundError(f"{directory} 下找不到匹配 {pattern} 的文件")

    return max(candidates, key=lambda path: path.stat().st_mtime)


def is_within(path: str | Path, directory: str | Path) -> bool:
    """``path`` 是否在 ``directory`` 里(按解析后的真实路径比较)。

    工具"只读输入目录"的校验用它: 用户手选的文件落在目录外就拒绝。
    """
    try:
        Path(path).resolve().relative_to(Path(directory).resolve())
    except (ValueError, OSError):
        return False
    return True


def estimate_rows(path: str | Path) -> tuple[int | None, bool]:
    """预检用的轻量行数估算,返回 (行数, 是否估算值)。

    - .xlsx: 读 zip 里的 <dimension>,毫秒级且准确
    - .xls : 不是 zip,取不到 -> None(不为估值去做 4~6 秒的全量解析)
    - .csv : 按 1MB 块数换行符,几十 MB 约百毫秒
    """
    import re
    import zipfile

    target = Path(path)
    suffix = target.suffix.lower()
    try:
        if suffix == ".csv":
            count = 0
            with open(target, "rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    count += chunk.count(b"\n")
            return max(count - 1, 0), True  # 减表头
        if suffix in (".xlsx", ".xlsm"):
            with zipfile.ZipFile(target) as archive:
                name = sorted(
                    item
                    for item in archive.namelist()
                    if re.match(r"xl/worksheets/sheet\d+\.xml", item)
                )[0]
                head = archive.open(name).read(4096).decode("utf-8", "ignore")
                match = re.search(r'<dimension ref="A1:([A-Z]+)(\d+)"', head)
                return (int(match.group(2)) - 1, False) if match else (None, False)
    except (OSError, KeyError, IndexError, zipfile.BadZipFile):
        return None, False
    return None, False
