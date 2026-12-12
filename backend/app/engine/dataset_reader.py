"""数据集读取：直接查询本地 Excel / CSV，不需要任何导入步骤。

这是 DuckDB 相对其他嵌入式库的核心优势，也是“数据集”模块的实现基础：
上传的 .xlsx 放在 uploads 目录，查询时用 read_xlsx 现读现用，改了文件下次执行立即生效。
"""
from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from app.core.config import settings
from app.db.models import Dataset

logger = logging.getLogger(__name__)

MAX_ROWS = 5000


class DatasetError(RuntimeError):
    pass


def _safe(path: str) -> str:
    return path.replace("\\", "/").replace("'", "''")


def resolve_file(dataset: Dataset) -> Path:
    p = Path(dataset.file_path)
    if not p.is_absolute():
        p = settings.upload_dir / dataset.file_path
    if not p.exists():
        raise DatasetError(f"数据集文件不存在: {p}")
    return p


def build_sql(dataset: Dataset) -> str:
    """生成读取该数据集的 SQL。"""
    if dataset.source_type == "table":
        if not dataset.sql_text:
            raise DatasetError("表类型数据集缺少 SQL")
        return dataset.sql_text.strip().rstrip(";")

    if dataset.source_type in ("excel", "xlsx"):
        path = _safe(str(resolve_file(dataset)))
        sheet = f", sheet='{_safe(dataset.sheet)}'" if dataset.sheet else ""
        # all_varchar=true：避免 Excel 里的 200 被读成 200.0 导致断言假失败
        return (
            f"SELECT * FROM read_xlsx('{path}'{sheet}, header=true, all_varchar=true)"
        )

    if dataset.source_type == "csv":
        path = _safe(str(resolve_file(dataset)))
        return f"SELECT * FROM read_csv_auto('{path}', header=true, all_varchar=true)"

    if dataset.source_type == "sql":
        if not dataset.sql_text:
            raise DatasetError("自定义 SQL 数据集缺少 SQL")
        return dataset.sql_text.strip().rstrip(";")

    raise DatasetError(f"不支持的数据集类型: {dataset.source_type}")


def load_rows(dataset: Dataset, limit: int = MAX_ROWS) -> list[dict]:
    """把数据集读成 [{列名: 值}, ...]。"""
    sql = build_sql(dataset)
    settings.ensure_dirs()
    con = duckdb.connect(
        str(settings.db_path),
        config={"extension_directory": str(settings.extension_dir).replace("\\", "/")},
    )
    try:
        try:
            con.execute("LOAD excel")
        except Exception:  # noqa: BLE001
            # excel 扩展首次使用需要联网安装；失败时把真实原因暴露给用户
            try:
                con.execute("INSTALL excel")
                con.execute("LOAD excel")
            except Exception as exc:  # noqa: BLE001
                raise DatasetError(
                    f"Excel 扩展加载失败（首次使用需联网下载，或检查 .duckdb_ext 目录）: {exc}"
                ) from exc
        rel = con.sql(sql)
        columns = list(rel.columns)
        # DuckDB 2.0 起 Relation 不再保留结果集，fetchmany 已移除，
        # 必须用 limit().fetchall() 一次性取回。
        rows = rel.limit(limit).fetchall()
        return [dict(zip(columns, row)) for row in rows]
    finally:
        con.close()


def preview(dataset: Dataset, limit: int = 20) -> tuple[list[str], list[dict]]:
    rows = load_rows(dataset, limit=limit)
    columns = list(rows[0].keys()) if rows else []
    return columns, rows
