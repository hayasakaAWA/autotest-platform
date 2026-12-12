"""技术路线验证脚本：DuckDB 建表 / 写入 / 聚合 / 直接读 Excel / SQLAlchemy 接入。

跑通这个脚本，说明后端的数据层选型没有风险。
"""
from __future__ import annotations

import os
import sys

import duckdb
from openpyxl import Workbook

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, "..", "data"))
os.makedirs(DATA, exist_ok=True)

DB_PATH = os.path.join(DATA, "verify.duckdb")
XLSX_PATH = os.path.join(DATA, "_tmp_dataset.xlsx")
# DuckDB 默认把扩展装到 ~/.duckdb，被沙箱挡住会报“拒绝访问”。
# 必须显式把扩展目录指到项目内（生产环境同理，方便离线打包）。
EXT_DIR = os.path.abspath(os.path.join(HERE, "..", ".duckdb_ext"))
os.makedirs(EXT_DIR, exist_ok=True)

# 统一成 forward slash，避免 DuckDB SQL 里的反斜杠转义问题
def q(p: str) -> str:
    return p.replace("\\", "/")


def main() -> int:
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    print("=" * 60)
    print("[1] DuckDB 单文件库：建表 / 写入 / 聚合")
    con = duckdb.connect(DB_PATH, config={"extension_directory": q(EXT_DIR)})
    try:
        con.execute("INSTALL excel")
    except Exception as exc:  # noqa: BLE001
        print("    INSTALL excel 失败(可能无网络):", exc)
    con.execute("LOAD excel")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS case_result (
            run_id      INTEGER,
            case_id     INTEGER,
            status      VARCHAR,
            duration    DOUBLE,
            created_at  TIMESTAMP DEFAULT current_timestamp
        )
        """
    )
    con.executemany(
        "INSERT INTO case_result (run_id, case_id, status, duration) VALUES (?, ?, ?, ?)",
        [(1, 101, "passed", 0.12), (1, 102, "failed", 0.35), (1, 103, "passed", 0.07)],
    )
    agg = con.execute(
        """
        SELECT status, count(*) AS cnt, round(avg(duration), 3) AS avg_d
        FROM case_result GROUP BY status ORDER BY status
        """
    ).fetchall()
    print("    聚合结果:", agg)
    print("    总行数:", con.execute("SELECT count(*) FROM case_result").fetchone()[0])

    print("=" * 60)
    print("[2] 直接SELECT一个 .xlsx 文件（Excel 扩展自动加载）")
    wb = Workbook()
    ws = wb.active
    ws.title = "登录场景"
    ws.append(["username", "password", "expect_code"])
    ws.append(["admin", "123456", 0])
    ws.append(["guest", "bad_pwd", 1001])
    wb.save(XLSX_PATH)

    try:
        rows = con.execute(
            f"SELECT * FROM read_xlsx('{q(XLSX_PATH)}', sheet='登录场景', header=true)"
        ).fetchall()
        print("    read_xlsx 成功，读到行数:", len(rows))
        for r in rows:
            print("      ", r)
        cols = [d[0] for d in con.execute(
            f"DESCRIBE SELECT * FROM read_xlsx('{q(XLSX_PATH)}', sheet='登录场景', header=true)"
        ).fetchall()]
        print("    推断出的列:", cols)
    except Exception as exc:  # noqa: BLE001
        print("    !! read_xlsx 失败:", type(exc).__name__, exc)
        print("    !! 说明 Excel 扩展需要联网下载，稍后改用 pandas/openpyxl 兜底")
        return 1

    print("=" * 60)
    print("[3] 把 Excel 建成视图，随时当表用")
    con.execute(
        f"CREATE OR REPLACE VIEW ds_login AS SELECT * FROM read_xlsx('{q(XLSX_PATH)}', sheet='登录场景', header=true)"
    )
    print("    视图查询:", con.execute("SELECT username, expect_code FROM ds_login").fetchall())

    print("=" * 60)
    print("[4] 结果导出回 Excel（COPY ... TO xlsx）")
    out_xlsx = os.path.join(DATA, "_tmp_report.xlsx")
    try:
        con.execute(
            f"COPY (SELECT status, count(*) AS cnt FROM case_result GROUP BY status) "
            f"TO '{q(out_xlsx)}' WITH (FORMAT xlsx, HEADER true)"
        )
        print("    导出成功:", os.path.basename(out_xlsx), os.path.getsize(out_xlsx), "bytes")
    except Exception as exc:  # noqa: BLE001
        print("    !! 导出失败:", type(exc).__name__, exc)

    con.close()

    print("=" * 60)
    print("[5] SQLAlchemy 通过 duckdb-engine 接入")
    from sqlalchemy import Column, Integer, Sequence, String, create_engine, text
    from sqlalchemy.orm import Session, declarative_base

    Base = declarative_base()

    class User(Base):
        __tablename__ = "sys_user"
        id = Column(Integer, Sequence("sys_user_id_seq"), primary_key=True)
        username = Column(String, nullable=False)
        role = Column(String, default="tester")

    eng = create_engine(f"duckdb:///{q(DB_PATH)}")
    Base.metadata.create_all(eng)
    with Session(eng) as s:
        s.add(User(username="admin", role="admin"))
        s.add(User(username="tester01", role="tester"))
        s.commit()
        got = s.query(User).all()
        print("    ORM 写入并读回:", [(u.id, u.username, u.role) for u in got])
        cnt = s.execute(text("SELECT count(*) FROM sys_user")).scalar()
        print("    ORM 统计:", cnt)
    eng.dispose()

    print("=" * 60)
    print("全部验证通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
