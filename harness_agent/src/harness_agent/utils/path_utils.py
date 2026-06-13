"""
路径安全工具
防止路径遍历攻击
"""

from pathlib import Path


def safe_path(p: str, base_dir: Path) -> Path:
    """
    解析路径并确保不逃逸出基础工作目录

    Args:
        p: 用户输入的路径
        base_dir: 允许的基础工作目录

    Returns:
        解析后的绝对路径

    Raises:
        ValueError: 路径逃逸出工作目录
    """
    path = (base_dir / p).resolve()
    if not path.is_relative_to(base_dir):
        raise ValueError(f"Path escapes workspace: {p}")
    return path
