"""配电网本体模型构建与知识推理 FastAPI 后端入口。

一键启动：
    .venv/Scripts/python.exe run_server.py
或：
    .venv/Scripts/uvicorn.exe backend.api.app:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.agent import AgentExecutor
from backend.env import load_env_file
from .schemas import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    OntologyResponse,
    QuestionMetaOut,
    QuestionRunResponse,
    RunAllQuestionsResponse,
    SimulateRequest,
    TopologyResponse,
)
from .service import DEFAULT_ABOX, DEFAULT_TBOX, GridApiService


class ErrorDetailOut(BaseModel):
    detail: str


class UTF8JSONResponse(JSONResponse):
    """显式声明 charset=utf-8，确保 Windows PowerShell 5.1 Invoke-RestMethod 中文不乱码。"""

    media_type = "application/json; charset=utf-8"


ERROR_RESPONSES = {
    400: {"model": ErrorDetailOut, "description": "参数语义或实体类型不合法"},
    404: {"model": ErrorDetailOut, "description": "请求的实体或验证题编号不存在"},
}


def _clean_exc_msg(exc: Exception) -> str:
    """去掉 KeyError 默认 str(exc) 外层多余的 Python repr 单引号。"""
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])
    return str(exc)


def create_app(tbox_path: Path = DEFAULT_TBOX, abox_path: Path = DEFAULT_ABOX) -> FastAPI:
    service = GridApiService(tbox_path=tbox_path, abox_path=abox_path)
    executor = AgentExecutor(service)

    app = FastAPI(
        title="配电网本体模型与知识推理 API",
        version="1.1.0",
        default_response_class=UTF8JSONResponse,
        description=(
            "基于 OWL 2 (rdflib + owlrl) 与确定性业务规则 (R1-R9) 的配电网知识推理服务。"
            "自然语言对话接口严格采用神经符号解耦：模型仅将自然语言翻译为结构化查询计划，所有推理与数值结论均由本体推理引擎生成并附带完整规则链。"
        ),
    )

    @app.middleware("http")
    async def ensure_utf8_json_charset(request: Request, call_next):
        response = await call_next(request)
        ct = response.headers.get("content-type", "")
        if ct.lower() == "application/json":
            response.headers["content-type"] = "application/json; charset=utf-8"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse, tags=["系统"])
    def health() -> HealthResponse:
        base = service.reasoner.run_state()
        llm_ok, llm_model, llm_thinking = executor.translator.get_llm_status()
        return HealthResponse(
            ontology_classes=len(service.reasoner.get_tbox_classes()),
            base_triples=base.base_triple_count,
            inferred_triples=base.inferred_triple_count,
            policy=service.get_policy(),
            llm_configured=llm_ok,
            llm_model=llm_model,
            llm_thinking_enabled=llm_thinking,
        )

    @app.get("/api/ontology", response_model=OntologyResponse, tags=["本体模型"])
    def get_ontology() -> OntologyResponse:
        return service.get_ontology()

    @app.get("/api/topology", response_model=TopologyResponse, tags=["沙盘拓扑"])
    def get_topology() -> TopologyResponse:
        return service.get_topology()

    @app.post("/api/simulate", response_model=TopologyResponse, responses=ERROR_RESPONSES, tags=["沙盘拓扑"])
    def simulate_topology(req: SimulateRequest) -> TopologyResponse:
        try:
            return service.get_topology(
                switch_overrides=req.switch_overrides,
                faulted_equipment=req.faulted_equipment,
                isolated_equipment=req.isolated_equipment,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=_clean_exc_msg(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=_clean_exc_msg(exc)) from exc

    @app.get("/api/questions", response_model=list[QuestionMetaOut], tags=["推理验证题"])
    def list_questions() -> list[QuestionMetaOut]:
        return service.list_questions()

    @app.post("/api/questions/run-all", response_model=RunAllQuestionsResponse, tags=["推理验证题"])
    def run_all_questions(
        include_topology: bool = Query(default=False, description="是否附带每道题的拓扑快照"),
    ) -> RunAllQuestionsResponse:
        results = [
            service.run_question(q.question_id, include_topology=include_topology)
            for q in service.list_questions()
        ]
        return RunAllQuestionsResponse(total=len(results), results=results)

    @app.post(
        "/api/questions/{question_id}",
        response_model=QuestionRunResponse,
        responses=ERROR_RESPONSES,
        tags=["推理验证题"],
    )
    def run_question(
        question_id: str,
        include_topology: bool = Query(default=True, description="是否附带推演后的拓扑快照"),
    ) -> QuestionRunResponse:
        try:
            return service.run_question(question_id.lower(), include_topology=include_topology)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=_clean_exc_msg(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=_clean_exc_msg(exc)) from exc

    @app.post("/api/chat", response_model=ChatResponse, responses=ERROR_RESPONSES, tags=["自然语言 Agent"])
    def chat(req: ChatRequest) -> ChatResponse:
        try:
            return executor.answer_question(
                question=req.question,
                include_topology=req.include_topology,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=_clean_exc_msg(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=_clean_exc_msg(exc)) from exc

    # 挂载预构建的前端静态产物，实现前后端单端口访问
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


load_env_file()
app = create_app()
