"""集成审计（V2-T02 重写）：seed 复现 / 诚实性审计（DAL 行级标注 × 包 meta 一致）/
总分独立复算 / 性能。V1 流程级端到端随 flows 移除（ADR-0002），Agent 金剧本轨迹
断言在 V2-T04（test_gold_scripts.py）。
"""

import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from api import llm
from api.app import app
from conftest import FakeAgentLLM, call, tc
from datapack import build_pack, meta
from datapack.dal import DAL
from rules.engine import run_checkup

CLIENT = TestClient(app)
DB = Path(__file__).resolve().parent.parent / "datapack" / "pack_v0.sqlite"

ANCHOR_KEYS = ("xjb", "asl", "xsa", "wll", "xwf", "yla", "xwf2", "wkl", "wkyg",
               "xjyx", "xjhj", "wcgx", "jcd", "wcty", "wyf")
from conftest import SIX_ANCHOR_BASELINE as BASELINES  # noqa: E402


def _names() -> dict:
    conn = sqlite3.connect(DB)
    rows = dict(conn.execute("SELECT key, name FROM communities"))
    conn.close()
    return rows


# ---- 1) 一致性：seed 复现 ----

def test_seed_reproducibility_e2e(tmp_path):
    a = build_pack.build(tmp_path / "a.sqlite")
    b = build_pack.build(tmp_path / "b.sqlite")
    assert a.read_bytes() == b.read_bytes()
    assert meta.PACK_VERSION == "v1.3"


# ---- 2) 诚实性审计：DAL 行级来源标注 × 包 meta_tables 逐项一致（15 锚全覆盖）----

def test_honesty_audit_labels_match_pack():
    """每个锚小区逐表取数：行级 cls/is_simulated/pending 与包内 meta_tables 一致。"""
    conn = sqlite3.connect(DB)
    pack_meta = {r[0]: r for r in conn.execute(
        "SELECT code, cls, pending, in_pack FROM meta_tables")}
    conn.close()
    dal = DAL(sqlite3.connect(DB))
    try:
        for key in ANCHOR_KEYS:
            rows = []
            com = dal.get_community(key)
            assert com, key
            rows.append(com)                                  # WC_XQ
            rows += dal.get_buildings(key)                    # WC_LD
            rows.append(dal.get_presale(key))                 # PRESALE（可为 None）
            rows.append(dal.get_property_project(key))        # PROPERTY
            rows.append(dal.get_flood_hit(key))               # FLOOD
            rows += dal.get_penalties(com["dev_key"])         # PENALTY
            rows += dal.get_price_rows(key)                   # PRICE_AGG
            for r in rows:
                if r is None:
                    continue
                m = pack_meta[r["table_code"]]
                assert r["cls"] == m[1], f"{key} {r['table_code']} cls 不一致"
                if m[1] == "B":
                    assert r.get("is_simulated"), f"{key} {r['table_code']} B类未标模拟"
                else:
                    assert bool(r.get("pending_calibration")) == bool(m[2]), \
                        f"{key} {r['table_code']} 待校准标注不一致"
    finally:
        dal.conn.close()


# ---- 3) 总分独立复算：不依赖 engine 内部，仅由报告披露的环明细重构计算链 ----

def test_score_recomputation_audit():
    dal = DAL(sqlite3.connect(DB))
    try:
        for key, want in BASELINES.items():
            rep = run_checkup(dal, key, {"floor": "3/6", "reno": "精装:7"})
            tot_s = sum(r["score"] for r in rep["rings"] if not r["insufficient"])
            tot_m = sum(r["max"] for r in rep["rings"] if not r["insufficient"])
            raw = round(tot_s / tot_m * 100)
            recomputed = round(raw * 0.8 ** rep["major_count"])
            assert abs(tot_s - rep["total_score"]) < 0.05 and abs(tot_m - rep["total_max"]) < 0.05
            assert raw == rep["raw_score"] and recomputed == rep["score"] == want, key
    finally:
        dal.conn.close()


# ---- 4) 性能 ----

def test_perf_single_query_under_100ms():
    conn = sqlite3.connect(DB)
    dal = DAL(conn)
    t0 = time.perf_counter()
    for _ in range(20):
        dal.get_community("xjb")
        dal.get_price_rows("xjb")
    dt = (time.perf_counter() - t0) / 20 * 1000
    conn.close()
    assert dt < 100, f"单组查询 {dt:.1f}ms"


def test_perf_agent_first_response_under_1s(monkeypatch):
    monkeypatch.setattr(llm, "AGENT_LLM", FakeAgentLLM([
        call("查。", tc("c1", "search_communities", query="西溪北苑")),
        call("问。", tc("c2", "ask_human", text="几楼？")),
    ]))
    t0 = time.perf_counter()
    r = CLIENT.post("/api/agent/sessions", json={"message": "体检西溪北苑"})
    dt = time.perf_counter() - t0
    assert r.status_code == 200 and dt < 1.0, f"首响应 {dt:.2f}s"
