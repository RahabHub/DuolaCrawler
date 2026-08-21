"""报告文件路径解析与旧数据兼容。

Author: Rahab
"""

from pathlib import Path


_FORMAT_LABELS = {"docx": "word", "pdf": "pdf"}


def resolve_report_file(
    full_content: str,
    fmt: str,
    *,
    reports_dir: Path,
) -> Path | None:
    """解析旧报告路径，并确保目标始终位于报告目录内。"""
    label = _FORMAT_LABELS.get(fmt.lower())
    if label is None:
        return None

    root = reports_dir.resolve()
    for line in (full_content or "").splitlines():
        key, separator, raw_path = line.partition(":")
        if not separator or key.strip().lower() != label:
            continue
        candidate = Path(raw_path.strip()).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return candidate
    return None
