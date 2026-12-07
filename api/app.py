"""FastAPI 应用（V2：AI Agent 范态，ADR-0001/0002）。

- 仅 Agent 模式：所有对话经 LLM 自主循环（api/agent/），无 V1 规则链降级形态；
- 传输双形态共享同一轮循环与状态源：同步 JSON（POST /messages，测试与简单客户端）
  与 SSE 流式（POST /stream，逐步即时推送轨迹步骤 + turn.end，V2-T02 契约）；
- 旧 V1 会话编排（checkup_flow/hunt_flow）已按 ADR-0002 移除；规则引擎、DAL、
  护栏、观测日志保留为 Agent 工具层的实现；
- 会话存内存（api/store.py）；LLM Key 由 .env/环境注入，缺失给配置引导 503。
"""

import json
import sqlite3
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from api import llm, obs, security, store
from api.agent import build_system_prompt
from api.agent.runtime import iter_turn, run_turn
from api.guards import GuardError, GuardedDAL, QueryBudget
from api.llm import LLMNotConfigured, LLMUnavailable
from api.obs import log
from api.paths import runtime_root
from api.report_html import render_html
from api.schemas import AgentCreate, AgentTurnResponse, MessageIn
from datapack.build_pack import ensure_pack
from datapack.meta import PACK_VERSION

ROOT = runtime_root()   # HA_HOME/APK 与 PyInstaller exe 覆盖语义见 api/paths.py（T-P1 收拢）
DB_PATH = ROOT / "datapack" / "pack_v0.sqlite"

app = FastAPI(title="好居智检Agent API", version="0.3.0",
              description="V2 Agent 范式：LLM 自主 Plan→Act→Observe→Re-plan + 9 工具面 + 硬漏斗 + 轨迹审计")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def log_requests(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        log("http.request", method=request.method, path=request.url.path,
            status=response.status_code, ms=round((time.perf_counter() - t0) * 1000, 1))
    return response


@app.exception_handler(GuardError)
def guard_burnout(request, exc: GuardError):
    return JSONResponse(status_code=429, content={"detail": f"护栏熔断：{exc}"})


@app.exception_handler(RequestValidationError)
def validation_echo_sanitized(request, exc: RequestValidationError):
    """SR4-E 真根因：pydantic v2 在字符串类型层拒绝孤立代理项（422），但默认错误体
    会把原值（含 \\ud800）回显进响应 → starlette UTF-8 编码 → 裸 500。净化回显再返。"""
    from api.schemas import _clean_text

    def _clean(o):
        if isinstance(o, str):
            return _clean_text(o)
        if isinstance(o, list):
            return [_clean(x) for x in o]
        if isinstance(o, dict):
            return {str(k): _clean(v) for k, v in o.items()}
        return o

    cleaned = json.loads(json.dumps(_clean(exc.errors()), default=str, ensure_ascii=False))
    return JSONResponse(status_code=422, content={"detail": cleaned})


@app.exception_handler(LLMNotConfigured)
def llm_not_configured(request, exc: LLMNotConfigured):
    """未配置态（ADR-0002）：明确的配置引导错误，不做规则降级。"""
    return JSONResponse(status_code=503, content={"detail": str(exc), "hint": "配置 LLM_API_KEY 后重启服务"})


@app.exception_handler(LLMUnavailable)
def llm_unavailable(request, exc: LLMUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc), "hint": "检查网络或更换 LLM_BASE_URL/LLM_MODEL"})


def get_dal(budget: QueryBudget | None = None, sid: str | None = None) -> GuardedDAL:
    ensure_pack(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    try:
        return GuardedDAL(conn, budget=budget, sid=sid)
    except Exception:
        conn.close()
        raise


def _budget(sess: dict | None = None) -> QueryBudget:
    """会话级查表预算（护栏）：跨消息持久，单会话总量受控。"""
    if sess is not None:
        if "_budget" not in sess:
            sess["_budget"] = QueryBudget()
        return sess["_budget"]
    return QueryBudget()


# ---- Agent 会话（V2：同步 + SSE 双形态）----

def _agent_session_or_404(sid: str) -> dict:
    sess = store.get(sid)
    if not sess or sess["mode"] != "agent":
        raise HTTPException(404, f"agent 会话不存在：{sid}")
    return sess


def _resume_if_reopened(sess: dict, body: MessageIn) -> bool:
    """finish 收口≠会话坟墓（2026-12-06 prompt-lab CODE-1）：用户再来实质上行
    （文本/点选/多选/跳过/熔断/补充）即复位 finished 续跑，全轨迹记忆保留——
    此前追问「把第一个小区详细体检一下」会被空返回吞掉。空上行仍按收口态直接返回。"""
    if not sess["finished"]:
        return True
    if body.text or body.selection or body.selections or body.supplement or body.skip or body.force_query:
        sess["finished"] = False
        log("session.reopen", sid=sess["session_id"])
        return True
    return False


def _new_agent_session(profile: str, deal: str = "buy") -> dict:
    canary = security.new_canary()           # T-S2：会话完整性令牌埋入系统提示词尾
    return store.new_session({"mode": "agent", "profile": profile, "deal": deal,
                              "messages": [{"role": "system",
                                            "content": build_system_prompt(deal=deal)
                                                       + security.canary_block(canary)}],
                              "trajectory": [],
                              "funnel": {"pending_candidates": [], "confirmed": None,
                                         "rings_evidenced": [], "checkup_result": None},
                              "waiting": None, "counters": {"steps": 0, "llm_calls": 0},
                              "finished": False, "report": None, "candidates": [],
                              "canary": canary, "legit_scores": set(), "stage": "agent"})


def _agent_resp(sess: dict, out: dict) -> AgentTurnResponse:
    return AgentTurnResponse(session_id=sess["session_id"], state=out["state"],
                             deal=sess.get("deal", "buy"),
                             ask=out["ask"], new_steps=out["new_steps"],
                             finished=sess["finished"],
                             report_available=bool(sess.get("report")))


def _turn_end_payload(sess: dict) -> dict:
    waiting = sess.get("waiting")
    ask = {k: waiting[k] for k in ("ask_id", "kind", "prompt", "options", "input_hint", "multi")} if waiting else None
    return {"session_id": sess["session_id"], "deal": sess.get("deal", "buy"),
            "state": "running_ask" if waiting else ("finished" if sess["finished"] else "idle"),
            "ask": ask, "finished": sess["finished"],
            "report_available": bool(sess.get("report"))}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _stream_turn(sess: dict, inbound: dict, announce_sid: bool = False) -> StreamingResponse:
    """SSE 流式执行一轮：轨迹步骤即时推送（event 名 = 轨迹 type），轮末 turn.end 收口。

    打字机为前端渲染职责（T03）：SSE 契约保证的是「步骤产生即推送」。
    announce_sid（T-F4）：建会话流先推 session.start 携 sid——客户端在首轮流中途
    也能拿到 sid 调 cancel 停止（不进轨迹，仅传输层事件）。
    """
    if not getattr(llm.AGENT_LLM, "enabled", False):
        raise LLMNotConfigured(
            "未配置 LLM_API_KEY——请在 04_program/.env 写入 LLM_API_KEY（DeepSeek 等 "
            "OpenAI 兼容服务，可配 LLM_BASE_URL/LLM_MODEL）后重启服务")
    sid = sess["session_id"]
    dal = get_dal(_budget(sess), sid=sid)

    def gen():
        if announce_sid:
            yield _sse("session.start", {"session_id": sid})
        try:
            for step in iter_turn(sess, llm.AGENT_LLM, dal, inbound):
                yield _sse(step["type"], step)
        except LLMUnavailable as e:                      # 流已开（200 头已发）：以事件收场，不裸断流
            yield _sse("agent.error", {"detail": str(e)})
        finally:
            dal.conn.close()
        yield _sse("turn.end", _turn_end_payload(sess))

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/agent/sessions", response_model=AgentTurnResponse)
def create_agent_session(body: AgentCreate):
    sess = _new_agent_session(body.profile, body.deal)
    sid = sess["session_id"]
    log("session.create", mode="agent", deal=sess["deal"], sid=sid, text=body.message[:80])
    log("msg.in", mode="agent", deal=sess["deal"], sid=sid, text=body.message[:80])
    dal = get_dal(_budget(sess), sid=sid)      # 会话先建、预算先挂——首轮即有归因
    try:
        out = run_turn(sess, llm.AGENT_LLM, dal, {"text": body.message})
        return _agent_resp(sess, out)
    finally:
        dal.conn.close()


@app.post("/api/agent/sessions/stream")
def create_agent_session_stream(body: AgentCreate):
    """建会话并流式执行首轮（SSE 契约，V2-T02）。"""
    sess = _new_agent_session(body.profile, body.deal)
    sid = sess["session_id"]
    log("session.create", mode="agent", deal=sess["deal"], sid=sid, stream=True, text=body.message[:80])
    log("msg.in", mode="agent", deal=sess["deal"], sid=sid, stream=True, text=body.message[:80])
    return _stream_turn(sess, {"text": body.message}, announce_sid=True)


@app.post("/api/agent/sessions/{sid}/cancel")
def agent_cancel_turn(sid: str):
    """中断当前轮（T-F4）：置取消标记（按轮世代匹配）——运行时在步骤间隙生效
    （在飞 LLM 调用返回后），消息历史回滚到本轮前，已流出轨迹保留。幂等：
    无在飞轮时不影响后续轮（陈旧取消被世代隔离）。"""
    sess = _agent_session_or_404(sid)
    sess["cancel_gen"] = sess.get("turn_gen", 0)
    log("turn.cancel.request", sid=sid)
    return {"ok": True}


@app.post("/api/agent/sessions/{sid}/messages", response_model=AgentTurnResponse)
def agent_message(sid: str, body: MessageIn):
    sess = _agent_session_or_404(sid)
    if not _resume_if_reopened(sess, body):
        return _agent_resp(sess, {"state": "idle", "ask": None, "new_steps": []})
    log("msg.in", mode="agent", deal=sess.get("deal", "buy"), sid=sid,
        text=(body.text or "")[:80] or None,
        selection=body.selection, supplement=body.supplement,
        selections=body.selections, skip=body.skip or None,
        force_query=body.force_query or None)   # 三件套字段入日志（2026-12-06 真机排查盲区）
    dal = get_dal(_budget(sess), sid=sid)
    try:
        out = run_turn(sess, llm.AGENT_LLM, dal,
                       {"text": body.text, "selection": body.selection,
                        "supplement": body.supplement, "selections": body.selections,
                        "skip": body.skip, "force_query": body.force_query})
        return _agent_resp(sess, out)
    finally:
        dal.conn.close()


@app.post("/api/agent/sessions/{sid}/stream")
def agent_stream(sid: str, body: MessageIn):
    """Agent 会话上行（SSE 流式）：答复挂起提问或继续对话，步骤即时推送。"""
    sess = _agent_session_or_404(sid)
    if not _resume_if_reopened(sess, body):
        def done():
            yield _sse("turn.end", _turn_end_payload(sess))
        return StreamingResponse(done(), media_type="text/event-stream")
    log("msg.in", mode="agent", deal=sess.get("deal", "buy"), sid=sid, stream=True,
        text=(body.text or "")[:80] or None, selection=body.selection, supplement=body.supplement,
        selections=body.selections, skip=body.skip or None,
        force_query=body.force_query or None)
    return _stream_turn(sess, {"text": body.text, "selection": body.selection,
                               "supplement": body.supplement, "selections": body.selections,
                               "skip": body.skip, "force_query": body.force_query})


@app.get("/api/agent/sessions/{sid}/candidates")
def agent_candidates(sid: str):
    """寻房候选（search_candidates 工具落会话后可取；低分沉底不隐藏由前端排序呈现）。"""
    sess = _agent_session_or_404(sid)
    cands = sess.get("candidates", [])
    return {"total": len(cands), "candidates": cands}


@app.get("/api/agent/sessions/{sid}/trajectory")
def agent_trajectory(sid: str):
    """全量轨迹（断线重放/审计复盘；与 obs 日志同构）。"""
    sess = _agent_session_or_404(sid)
    return {"session_id": sid, "finished": sess["finished"],
            "report_available": bool(sess.get("report")),
            "counters": sess["counters"], "trajectory": sess["trajectory"]}


@app.get("/api/agent/sessions/{sid}/report")
def agent_report(sid: str):
    sess = _agent_session_or_404(sid)
    if not sess.get("report"):
        raise HTTPException(409, "报告尚未生成（会话未完成评分与漏斗）")
    return sess["report"]


@app.get("/api/agent/sessions/{sid}/report/export", response_class=HTMLResponse)
def agent_report_export(sid: str):
    sess = _agent_session_or_404(sid)
    if not sess.get("report"):
        raise HTTPException(409, "报告尚未生成（会话未完成评分与漏斗）")
    dal = get_dal()
    try:
        meta_rows = []
        for t in dal.tables():
            st = ("已入包·画像待校准" if t["in_pack"] and t["pending"]
                  else ("已入包·模拟" if t["in_pack"] else "缺口"))
            meta_rows.append((t, st))
        return render_html(sess["report"], meta_rows)
    finally:
        dal.conn.close()


# ---- 配置 / 数据来源 ----

@app.get("/api/config")
def get_config():
    from rules.indicators import RUBRIC

    tiers = json.loads((ROOT / "config" / "tiers.json").read_text(encoding="utf-8"))
    weights = json.loads((ROOT / "config" / "weights.json").read_text(encoding="utf-8"))
    dal = get_dal()
    try:
        return {"tiers": tiers, "weights": weights, "rubric": RUBRIC, "pack_info": dal.pack_info()}
    finally:
        dal.conn.close()


@app.get("/api/sources")
def get_sources():
    dal = get_dal()
    try:
        return {"tables": dal.tables()}
    finally:
        dal.conn.close()


@app.get("/api/health")
def health():
    return {"ok": True, "pack_version": PACK_VERSION}


# ---- 观测日志（T07）----

@app.get("/api/logs")
def get_logs(date: str | None = None, kind: str | None = None, sid: str | None = None,
             level: str | None = None, limit: int = 200):
    """交互日志查询（JSONL 落盘于 logs/agent_YYYY-MM-DD.jsonl，断网可查）。"""
    return {"total": len(obs.read_logs(date, kind, sid, level, limit=10 ** 7)),
            "records": obs.read_logs(date, kind, sid, level, limit=limit)}


# ---- 静态前端（V2-T03：Vue3+Vite 产物 frontend/dist；源码在 frontend/，npm run build 生成）----
from fastapi.staticfiles import StaticFiles  # noqa: E402

DIST_DIR = ROOT / "frontend" / "dist"


@app.middleware("http")
async def _entry_no_cache(request, call_next):
    """入口文档强制回源验证（2026-12-07 真机反馈根治）：APK 升级安装保留应用数据，
    WebView 对 index.html/manifest 的启发式缓存会让新前端装了却打开旧页。no-cache =
    每次带 ETag/Last-Modified 回源，未变 304、变了即新；内容哈希命名的 js/css 不受影响。"""
    resp = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith(".html") or p.endswith(".webmanifest"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


if DIST_DIR.is_dir():
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="web")
