"""用例与数据集。"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status

from app.api.deps import get_current_user
from app.api.serializers import case_out, dataset_out
from app.core.config import settings
from app.db.models import Dataset, Environment, TestCase
from app.db.session import db_session, db_write
from app.engine import runner
from app.engine.dataset_reader import DatasetError, preview
from app.engine.renderer import render_case_function
from app.schemas import CaseIn, DatasetIn

router = APIRouter(tags=["用例"])

ALLOWED_UPLOAD = {".xlsx", ".xlsm", ".csv"}


# ================================================================== 用例
@router.get("/projects/{project_id}/cases", summary="用例列表（分页/筛选）")
def list_cases(
    project_id: int,
    module_id: int | None = Query(default=None, description="按模块筛选，-1 表示全部"),
    keyword: str = Query(default=""),
    priority: str = Query(default=""),
    enabled: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
    _: dict = Depends(get_current_user),
) -> dict:
    with db_session() as s:
        q = s.query(TestCase).filter(TestCase.project_id == project_id)
        if module_id is not None and module_id >= 0:
            q = q.filter(TestCase.module_id == module_id)
        if keyword:
            q = q.filter(TestCase.name.contains(keyword))
        if priority:
            q = q.filter(TestCase.priority == priority)
        if enabled is not None:
            q = q.filter(TestCase.enabled == enabled)
        total = q.count()
        rows = q.order_by(TestCase.id.desc()).offset((page - 1) * size).limit(size).all()
        items = [case_out(c) for c in rows]
    return {"total": total, "page": page, "size": size, "items": items}


@router.post("/cases", status_code=status.HTTP_201_CREATED, summary="新建用例")
def create_case(payload: CaseIn, user: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        c = TestCase(
            project_id=payload.project_id,
            module_id=payload.module_id,
            name=payload.name,
            description=payload.description,
            method=payload.method.upper(),
            path=payload.path,
            headers=json.dumps(payload.headers, ensure_ascii=False),
            query=json.dumps(payload.query, ensure_ascii=False),
            body=payload.body,
            body_type=payload.body_type,
            assertions=json.dumps([a.model_dump() for a in payload.assertions], ensure_ascii=False),
            extracts=json.dumps([e.model_dump(by_alias=True) for e in payload.extracts],
                                ensure_ascii=False),
            dataset_id=payload.dataset_id,
            priority=payload.priority,
            tags=payload.tags,
            enabled=payload.enabled,
            created_by=user.get("uid") or 0,
        )
        s.add(c)
        s.flush()
        return case_out(c)


@router.get("/cases/{case_id}", summary="用例详情")
def get_case(case_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        c = s.query(TestCase).filter(TestCase.id == case_id).first()
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用例不存在")
        return case_out(c)


@router.put("/cases/{case_id}", summary="修改用例")
def update_case(case_id: int, payload: CaseIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        c = s.query(TestCase).filter(TestCase.id == case_id).first()
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用例不存在")
        c.module_id = payload.module_id
        c.name = payload.name
        c.description = payload.description
        c.method = payload.method.upper()
        c.path = payload.path
        c.headers = json.dumps(payload.headers, ensure_ascii=False)
        c.query = json.dumps(payload.query, ensure_ascii=False)
        c.body = payload.body
        c.body_type = payload.body_type
        c.assertions = json.dumps([a.model_dump() for a in payload.assertions], ensure_ascii=False)
        c.extracts = json.dumps([e.model_dump(by_alias=True) for e in payload.extracts],
                                ensure_ascii=False)
        c.dataset_id = payload.dataset_id
        c.priority = payload.priority
        c.tags = payload.tags
        c.enabled = payload.enabled
        c.updated_at = datetime.now()
        return case_out(c)


@router.delete("/cases/{case_id}", summary="删除用例")
def delete_case(case_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        c = s.query(TestCase).filter(TestCase.id == case_id).first()
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用例不存在")
        s.delete(c)
    return {"ok": True}


@router.post("/cases/batch-delete", summary="批量删除用例")
def batch_delete(payload: dict, _: dict = Depends(get_current_user)) -> dict:
    ids = payload.get("ids") or []
    if not ids:
        return {"deleted": 0}
    with db_write() as s:
        n = s.query(TestCase).filter(TestCase.id.in_(ids)).delete(synchronize_session=False)
    return {"deleted": n}


@router.get("/cases/{case_id}/preview-code", summary="查看生成的 pytest 代码")
def preview_code(case_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        c = s.query(TestCase).filter(TestCase.id == case_id).first()
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用例不存在")
        payload = runner._case_payload(c)
        payload["uid"] = f"{c.id}#0"
        payload["row"] = {}
    return {"code": render_case_function(payload)}


@router.post("/cases/{case_id}/debug", summary="调试执行单条用例")
def debug_case(case_id: int, environment_id: int = Query(default=0),
               user: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        c = s.query(TestCase).filter(TestCase.id == case_id).first()
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "用例不存在")
        project_id = c.project_id
        if not environment_id:
            default_env = (s.query(Environment)
                           .filter(Environment.project_id == project_id,
                                   Environment.is_default == True)  # noqa: E712
                           .first())
            environment_id = default_env.id if default_env else 0
    run_id = runner.create_run(
        project_id=project_id, case_ids=[case_id], environment_id=environment_id,
        name="单条调试", operator_id=user.get("uid") or 0, trigger_type="debug",
    )
    runner.dispatch(run_id)
    return {"run_id": run_id}


# ================================================================== 数据集
@router.get("/projects/{project_id}/datasets", summary="数据集列表")
def list_datasets(project_id: int, _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        rows = s.query(Dataset).filter(Dataset.project_id == project_id).all()
        return [dataset_out(d) for d in rows]


@router.post("/datasets", status_code=status.HTTP_201_CREATED, summary="新建数据集")
def create_dataset(payload: DatasetIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        d = Dataset(project_id=payload.project_id, name=payload.name,
                    source_type=payload.source_type, file_path=payload.file_path,
                    sheet=payload.sheet, sql_text=payload.sql_text, remark=payload.remark)
        s.add(d)
        s.flush()
        return dataset_out(d)


@router.put("/datasets/{dataset_id}", summary="修改数据集")
def update_dataset(dataset_id: int, payload: DatasetIn,
                   _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        d = s.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not d:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "数据集不存在")
        d.name = payload.name
        d.source_type = payload.source_type
        d.file_path = payload.file_path
        d.sheet = payload.sheet
        d.sql_text = payload.sql_text
        d.remark = payload.remark
        return dataset_out(d)


@router.delete("/datasets/{dataset_id}", summary="删除数据集")
def delete_dataset(dataset_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        d = s.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not d:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "数据集不存在")
        s.delete(d)
    return {"ok": True}


@router.post("/datasets/upload", summary="上传 Excel / CSV 文件")
async def upload_dataset_file(file: UploadFile = File(...),
                              _: dict = Depends(get_current_user)) -> dict:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_UPLOAD:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"只支持 {', '.join(sorted(ALLOWED_UPLOAD))}；"
                            f"注意 DuckDB 不支持老式 .xls，请另存为 .xlsx")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{datetime.now():%Y%m%d%H%M%S}_{Path(file.filename).name}"
    target = settings.upload_dir / safe_name
    with target.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    return {"file_path": safe_name, "size": target.stat().st_size, "name": file.filename}


@router.get("/datasets/{dataset_id}/preview", summary="预览数据集前 N 行")
def preview_dataset(dataset_id: int, limit: int = Query(default=20, ge=1, le=200),
                    _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        d = s.query(Dataset).filter(Dataset.id == dataset_id).first()
        if not d:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "数据集不存在")
    try:
        columns, rows = preview(d, limit=limit)
    except DatasetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return {"columns": columns, "rows": rows, "count": len(rows)}
