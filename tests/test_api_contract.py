"""契约测试（V2-T02 重写）：yaml 校验 + 路由同步 + 配置/来源/健康 + 错误码。

V1 体检/寻房会话契约随 flows 移除（ADR-0002）；Agent 行为契约在
test_agent_core.py / test_agent_sse.py。
"""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from openapi_spec_validator import validate as validate_spec

from api import llm
from api.app import app
from conftest import FakeAgentLLM, call, tc

CLIENT = TestClient(app)
YAML_PATH = Path(__file__).resolve().parent.parent / "docs" / "openapi.yaml"


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(YAML_PATH.read_text(encoding="utf-8"))


def test_openapi_yaml_validates(spec):
    validate_spec(spec)   # 验收标准：docs/openapi.yaml 通过校验


def test_yaml_paths_match_app_routes(spec):
    yaml_paths = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}
    app_paths = {(sorted(r.methods - {"HEAD"})[0], r.path)
                 for r in app.routes if hasattr(r, "methods") and r.path.startswith("/api/")}
    assert yaml_paths == app_paths, f"契约与应用路由不同步：{yaml_paths ^ app_paths}"


def test_yaml_describes_sse_and_trajectory(spec):
    paths = spec["paths"]
    assert "text/event-stream" in paths["/api/agent/sessions/stream"]["post"]["responses"]["200"]["description"]
    assert "/api/agent/sessions/{sid}/trajectory" in paths
    assert "503" in paths["/api/agent/sessions"]["post"]["responses"]        # 未配置态


# ---- 配置 / 来源 / 健康 ----

def test_config_endpoint():
    r = CLIENT.get("/api/config")
    assert r.status_code == 200
    cfg = r.json()
    assert cfg["weights"]["major_factor"] == 0.8
    assert cfg["rubric"]["R-CRE-01"]["max"] == 20
    assert len(cfg["tiers"]["coarse"]) == 5
    assert cfg["pack_info"]["pack_version"]


def test_sources_endpoint():
    tables = CLIENT.get("/api/sources").json()["tables"]
    codes = {t["table_code"] for t in tables}
    assert {"WC_XQ", "PRESALE", "AIR", "MED"} <= codes
    air = next(t for t in tables if t["table_code"] == "AIR")
    assert air["in_pack"] is True and air["cls"] == "A"            # T-D3：监测聚合已入包
    fy = next(t for t in tables if t["table_code"] == "FY_SCORE")
    assert fy["in_pack"] is False                                  # 缺口如实标注（富阳评分只覆盖富阳）


def test_health():
    assert CLIENT.get("/api/health").json()["ok"] is True


def test_404_and_409(monkeypatch):
    assert CLIENT.get("/api/agent/sessions/nope/trajectory").status_code == 404
    monkeypatch.setattr(llm, "AGENT_LLM", FakeAgentLLM([
        call("收口。", tc("c1", "finish", summary="先到这里")),
    ]))
    sid = CLIENT.post("/api/agent/sessions", json={"message": "就聊聊"}).json()["session_id"]
    assert CLIENT.get(f"/api/agent/sessions/{sid}/report").status_code == 409   # 未生成
