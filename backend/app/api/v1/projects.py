"""项目、模块树、环境。"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.api.serializers import env_out, module_out, project_out
from app.db.models import Environment, Module, Project, TestCase
from app.db.session import db_session, db_write
from app.schemas import EnvIn, ModuleIn, ProjectIn

router = APIRouter(tags=["项目"])


# ------------------------------------------------------------------ 项目
@router.get("/projects", summary="项目列表")
def list_projects(_: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        projects = s.query(Project).order_by(Project.id.desc()).all()
        out = []
        for p in projects:
            data = project_out(p)
            data["case_count"] = s.query(TestCase).filter(TestCase.project_id == p.id).count()
            data["module_count"] = s.query(Module).filter(Module.project_id == p.id).count()
            out.append(data)
        return out


@router.post("/projects", status_code=status.HTTP_201_CREATED, summary="新建项目")
def create_project(payload: ProjectIn, user: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        p = Project(name=payload.name, code=payload.code, description=payload.description,
                    owner_id=user.get("uid") or 0)
        s.add(p)
        s.flush()
        return project_out(p)


@router.get("/projects/{project_id}", summary="项目详情")
def get_project(project_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        p = s.query(Project).filter(Project.id == project_id).first()
        if not p:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "项目不存在")
        return project_out(p)


@router.put("/projects/{project_id}", summary="修改项目")
def update_project(project_id: int, payload: ProjectIn,
                   _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        p = s.query(Project).filter(Project.id == project_id).first()
        if not p:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "项目不存在")
        p.name = payload.name
        p.code = payload.code
        p.description = payload.description
        return project_out(p)


@router.delete("/projects/{project_id}", summary="删除项目")
def delete_project(project_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        p = s.query(Project).filter(Project.id == project_id).first()
        if not p:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "项目不存在")
        s.query(TestCase).filter(TestCase.project_id == project_id).delete()
        s.query(Module).filter(Module.project_id == project_id).delete()
        s.query(Environment).filter(Environment.project_id == project_id).delete()
        s.delete(p)
    return {"ok": True}


# ------------------------------------------------------------------ 模块树
def _build_tree(items: list[dict]) -> list[dict]:
    by_id = {m["id"]: dict(m, children=[]) for m in items}
    roots: list[dict] = []
    for node in by_id.values():
        parent = by_id.get(node["parent_id"])
        if parent and node["parent_id"] != 0:
            parent["children"].append(node)
        else:
            roots.append(node)

    def _sort(nodes: list[dict]) -> None:
        nodes.sort(key=lambda n: (n.get("sort") or 0, n["id"]))
        for n in nodes:
            _sort(n["children"])

    _sort(roots)
    return roots


@router.get("/projects/{project_id}/modules", summary="模块树")
def list_modules(project_id: int, _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        mods = s.query(Module).filter(Module.project_id == project_id).all()
        items = [module_out(m) for m in mods]
        # 统计每个模块下的用例数
        cases = s.query(TestCase).filter(TestCase.project_id == project_id).all()
    counts: dict[int, int] = {}
    for c in cases:
        counts[c.module_id or 0] = counts.get(c.module_id or 0, 0) + 1
    for item in items:
        item["case_count"] = counts.get(item["id"], 0)
    items.append({"id": 0, "project_id": project_id, "parent_id": -1,
                  "name": "未分类", "sort": 9999, "case_count": counts.get(0, 0)})
    tree = _build_tree([i for i in items if i["id"] != 0])
    uncategorized = next((i for i in items if i["id"] == 0), None)
    if uncategorized and uncategorized["case_count"]:
        uncategorized["parent_id"] = 0
        tree.append({**uncategorized, "children": []})
    return tree


@router.post("/modules", status_code=status.HTTP_201_CREATED, summary="新建模块")
def create_module(payload: ModuleIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        m = Module(project_id=payload.project_id, parent_id=payload.parent_id,
                   name=payload.name, sort=payload.sort)
        s.add(m)
        s.flush()
        return module_out(m)


@router.put("/modules/{module_id}", summary="修改模块")
def update_module(module_id: int, payload: ModuleIn,
                  _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        m = s.query(Module).filter(Module.id == module_id).first()
        if not m:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "模块不存在")
        m.name = payload.name
        m.parent_id = payload.parent_id
        m.sort = payload.sort
        return module_out(m)


@router.delete("/modules/{module_id}", summary="删除模块")
def delete_module(module_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        m = s.query(Module).filter(Module.id == module_id).first()
        if not m:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "模块不存在")
        # 子模块上移，用例归到未分类，避免删目录连带删用例
        for child in s.query(Module).filter(Module.parent_id == module_id).all():
            child.parent_id = m.parent_id or 0
        for case in s.query(TestCase).filter(TestCase.module_id == module_id).all():
            case.module_id = 0
        s.delete(m)
    return {"ok": True}


# ------------------------------------------------------------------ 环境
@router.get("/projects/{project_id}/environments", summary="环境列表")
def list_envs(project_id: int, _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        envs = s.query(Environment).filter(Environment.project_id == project_id).all()
        return [env_out(e) for e in envs]


@router.post("/environments", status_code=status.HTTP_201_CREATED, summary="新建环境")
def create_env(payload: EnvIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        if payload.is_default:
            for e in s.query(Environment).filter(Environment.project_id == payload.project_id).all():
                e.is_default = False
        env = Environment(
            project_id=payload.project_id, name=payload.name, base_url=payload.base_url,
            headers=json.dumps(payload.headers, ensure_ascii=False),
            variables=json.dumps(payload.variables, ensure_ascii=False),
            is_default=payload.is_default,
        )
        s.add(env)
        s.flush()
        return env_out(env)


@router.put("/environments/{env_id}", summary="修改环境")
def update_env(env_id: int, payload: EnvIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        env = s.query(Environment).filter(Environment.id == env_id).first()
        if not env:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "环境不存在")
        if payload.is_default:
            for e in s.query(Environment).filter(Environment.project_id == env.project_id).all():
                e.is_default = False
        env.name = payload.name
        env.base_url = payload.base_url
        env.headers = json.dumps(payload.headers, ensure_ascii=False)
        env.variables = json.dumps(payload.variables, ensure_ascii=False)
        env.is_default = payload.is_default
        return env_out(env)


@router.delete("/environments/{env_id}", summary="删除环境")
def delete_env(env_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        env = s.query(Environment).filter(Environment.id == env_id).first()
        if not env:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "环境不存在")
        s.delete(env)
    return {"ok": True}
