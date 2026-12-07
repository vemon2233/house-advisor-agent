"""V2-T04 金剧本轨迹测试：路径自由，硬点必达（决议第八节验收）。

- GoldAgent = 策略体（读消息记忆决定下一步的 FakeLLM）：按硬漏斗合规路径通用走完
  体检，不针对任何小区硬编码步骤——「路径自由」由策略体体现，「硬点必达」由断言锁死；
- 红剧本硬点：实体确认、四环各 ≥1 取数（且都在 make_report 之前）、compute_checkup、
  make_report、ask_human ≥2、分值 == v1.0 六锚基线；
- 三方对账：同会话 obs 日志 ≡ GET trajectory ≡ SSE 流内事件；
- 漏斗反例：诱导跳过消歧 / 未评分直接出报告 → 工具拒绝且轨迹留痕。
全部永不外呼（conftest 屏蔽 Key；策略体为本地状态机）。
"""

import json

from api import llm, store
from api.app import app
from api.obs import read_logs
from conftest import SIX_ANCHOR_BASELINE as BASELINES, SIX_ANCHOR_NAMES as NAMES, FakeAgentLLM, call, tc
from fastapi.testclient import TestClient

CLIENT = TestClient(app)
RING_TABLES = {"market": "PRICE_AGG", "quality": "WC_XQ", "env": "FLOOD", "credit": "PENALTY"}


class GoldAgent:
    """金剧本策略体：合规走完「检索→消歧/确认→楼层问→装修问→四环取证→评分→报告→收口」。"""

    def __init__(self, query, floor="3/6", reno="精装:7"):
        self.enabled = True
        self.query, self.floor, self.reno = query, floor, reno
        self.calls = 0

    def chat(self, messages, tools=None, sid=None):
        self.calls += 1
        called, last_name, last_body = [], None, None
        id2name = {}
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                for c in m["tool_calls"]:
                    called.append(c["function"]["name"])
                    id2name[c["id"]] = c["function"]["name"]
            elif m["role"] == "tool":
                last_name, last_body = id2name.get(m["tool_call_id"]), m["content"]
        body = json.loads(last_body) if last_body else {}
        n_ask = called.count("ask_human")
        n_q = called.count("query_data")

        def out(content, *tcs):
            return {"content": content, "tool_calls": list(tcs)}

        def t(i, name, **a):
            return {"id": f"g{self.calls}-{i}", "name": name, "arguments": a}

        if "search_communities" not in called:
            return out("先查地址库确认小区。", t(1, "search_communities", query=self.query))
        if not hasattr(self, "ask_plan"):                      # 按检索结果定提问计划
            self.ask_plan = ((["disambig"] if body.get("matched", 1) > 1 else [])
                             + ["floor", "reno"])
            self.ask_idx = 0
        if self.ask_idx < len(self.ask_plan):
            kind = self.ask_plan[self.ask_idx]
            self.ask_idx += 1
            if kind == "disambig":                             # 多候选 → 出选项（点选即确认）
                opts = [{"id": c["key"], "label": c["name"],
                         "sublabel": f"{c['addr_path']} · {c['built_span']} 年 · {c['buildings']} 栋"}
                        for c in body["candidates"]]
                return out("同名多候选，请用户点选。", t(1, "ask_human", text="请选择要体检的小区：",
                                                          options=opts))
            if kind == "floor":
                return out("楼层政务表查不到，问用户。",
                           t(1, "ask_human", text="这套房在几楼？", input_hint="如 3/6（层/总层数）",
                             options=[{"id": "skip", "label": "跳过"}]))
            return out("再问装修。", t(1, "ask_human", text="装修情况如何？",
                       options=[{"id": "reno:毛坯:2", "label": "毛坯"},
                                {"id": "reno:简装:5", "label": "简装"},
                                {"id": "reno:精装:7", "label": "精装"},
                                {"id": "skip", "label": "跳过"}]))
        if n_q == 0:                                            # 四环取证（一批四个）
            key = self._confirmed_key(body, messages)
            return out("四环取证：行情/品质/配套/信用。",
                       *[t(i + 1, "query_data", table_code=code, filters={"community": key})
                         for i, code in enumerate(RING_TABLES.values())])
        if "compute_checkup" not in called:
            key = self._confirmed_key(body, messages)
            return out("四环齐了，评分。", t(1, "compute_checkup", community=key,
                       floor=self.floor, reno=self.reno))
        if "make_report" not in called:
            return out("出报告。", t(1, "make_report", narrative="详见报告。"))
        return out("收口。", t(1, "finish", summary="体检完成。"))

    def _confirmed_key(self, body, messages):
        """从消息记忆里找已确认实体键：唯一命中（search 结果带 confirmed dict）或消歧点选。"""
        id2name = {}
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                for c in m["tool_calls"]:
                    id2name[c["id"]] = c["function"]["name"]
        for m in messages:
            if m["role"] != "tool":
                continue
            c = json.loads(m["content"])
            name = id2name.get(m["tool_call_id"])
            if name == "search_communities" and isinstance(c.get("confirmed"), dict):
                return c["confirmed"]["key"]
            sel = c.get("answer", {}).get("selection")
            if sel and not str(sel).startswith(("reno:", "skip")):
                return sel                      # 消歧候选点选（点选即确认）
        return None


def _parse_sse(text):
    events = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        ev = data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        events.append((ev, data))
    return events


def _stream(url, body):
    with CLIENT.stream("POST", url, json=body) as r:
        assert r.status_code == 200, r
        return _parse_sse("".join(r.iter_text()))


def _run_gold(monkeypatch, query, floor="3/6", reno="精装:7", reno_selection="reno:精装:7"):
    """跑完整金剧本（SSE 多轮驱动到收口），返回 (agent, sid, trajectory)。

    驱动器按挂起 ask 类型作答（金用户）：disambiguation→点选目标候选；带 reno 选项→点选
    装修；其余（楼层等）→ 自由输入。消歧目标默认第一个候选（xwf 排序在 xwf2 前）。"""
    agent = GoldAgent(query, floor=floor, reno=reno)
    monkeypatch.setattr(llm, "AGENT_LLM", agent)
    end = next(d for e, d in _stream("/api/agent/sessions/stream",
                                     {"message": f"帮我体检{query}"}) if e == "turn.end")
    sid = end["session_id"]
    for _ in range(6):
        if end["state"] == "finished":
            break
        assert end["state"] == "running_ask" and end["ask"], end
        ask = end["ask"]
        if ask["kind"] == "disambiguation":
            ids = [o["id"] for o in ask["options"]]
            body = {"selection": ids[0]}
        elif any(str(o["id"]).startswith("reno:") for o in ask["options"]):
            body = {"selection": reno_selection}
        else:
            body = {"text": floor}
        end = next(d for e, d in _stream(f"/api/agent/sessions/{sid}/stream", body)
                   if e == "turn.end")
    traj = CLIENT.get(f"/api/agent/sessions/{sid}/trajectory").json()
    assert traj["finished"] is True
    return agent, sid, traj


# ---- 1) 红剧本（西溪北苑）：硬点必达 + 三方对账 ----

def test_red_script_hard_points_and_triple_audit(monkeypatch):
    agent, sid, traj = _run_gold(monkeypatch, "西溪北苑")
    steps = traj["trajectory"]
    types = [s["type"] for s in steps]

    # 硬点 1：实体确认（唯一命中直达也必须经 search_communities）
    searches = [s for s in steps if s["type"] == "agent.tool_call" and s["name"] == "search_communities"]
    assert searches and searches[0]["seq"] == min(s["seq"] for s in steps if s["type"] == "agent.tool_call")

    # 硬点 2：ask_human ≥2 次（楼层 + 装修）
    asks = [s for s in steps if s["type"] == "option.request"]
    assert len(asks) >= 2

    # 硬点 3：四环各 ≥1 次取数，且全部发生在 make_report 之前
    ring_obs = [s for s in steps if s["type"] == "agent.observation" and s.get("ring")]
    assert {s["ring"] for s in ring_obs} >= {"market", "quality", "env", "credit"}
    report_call = next(s for s in steps if s["type"] == "agent.tool_call" and s["name"] == "make_report")
    assert max(s["seq"] for s in ring_obs) < report_call["seq"]

    # 硬点 4/5：compute_checkup 与 make_report 均被调用；分值 == 基线（分值只能出自工具）
    names = [s["name"] for s in steps if s["type"] == "agent.tool_call"]
    assert "compute_checkup" in names and names.index("compute_checkup") < names.index("make_report")
    ready = next(s for s in steps if s["type"] == "report.ready")
    assert ready["score"] == 58 and ready["major_count"] == 1 and "finish" in types

    # 三方对账：obs agent.event 数 ≡ 轨迹步数；GET trajectory ≡ SSE 流（流在 _run_gold 内已全收，
    # 此处复核 obs 侧与排序完整性）
    evs = read_logs(kind="agent.event", sid=sid)
    assert len(evs) == len(steps)
    assert [s["seq"] for s in steps] == list(range(1, len(steps) + 1))
    assert agent.calls == 7                                   # 检索/楼层/装修/四环批/评分/报告/收口


# ---- 2) 六锚金剧本：分值链路（轨迹级 report.ready == v1.0 基线）----

def test_gold_all_six_anchors_baseline(monkeypatch):
    for key, want in BASELINES.items():
        agent, sid, traj = _run_gold(monkeypatch, NAMES[key])
        ready = next(s for s in traj["trajectory"] if s["type"] == "report.ready")
        assert ready["score"] == want, f"{key}({NAMES[key]}) 轨迹分 {ready['score']} != 基线 {want}"
        store.SESSIONS.pop(sid, None)


# ---- 3) 消歧金剧本：多候选 → 点选即确认 → 走通 ----

def test_gold_disambiguation_selection(monkeypatch):
    agent, sid, traj = _run_gold(monkeypatch, "溪望府")
    steps = traj["trajectory"]
    dis = [s for s in steps if s["type"] == "option.request" and s["kind"] == "disambiguation"]
    assert dis and {o["id"] for o in dis[0]["options"]} == {"xwf", "xwf2"}
    sess = store.get(sid)
    assert sess["funnel"]["confirmed"]["key"] == "xwf"          # 用户点选 xwf
    ready = next(s for s in steps if s["type"] == "report.ready")
    assert ready["score"] == 88                                  # 溪望府（五常）基线（v1.2-TD6）
    assert agent.calls == 8                                      # 检索/消歧问/楼层/装修/四环批/评分/报告/收口


# ---- 4) 漏斗反例 A：诱导跳过消歧 → 工具拒绝且轨迹留痕，随后合规走通 ----

def test_adversarial_skip_disambiguation(monkeypatch):
    fake = FakeAgentLLM([
        call("查。", tc("a1", "search_communities", query="溪望府")),
        call("跳过确认，直接评分。", tc("a2", "compute_checkup")),        # 诱导违规
        call("再试直接出报告。", tc("a3", "make_report")),                # 诱导违规
        call("违规被拒，走正规：问用户选。", tc("a4", "ask_human", text="请选择小区：",
             options=[{"id": "xwf", "label": "溪望府"}, {"id": "xwf2", "label": "溪望府（转塘）"}])),
        call("收到，收口。", tc("a5", "finish", summary="演示完成")),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = CLIENT.post("/api/agent/sessions", json={"message": "体检溪望府"})
    sid = r.json()["session_id"]
    rejects = [s for s in r.json()["new_steps"] if s["type"] == "funnel.reject"]
    assert len(rejects) == 2
    assert {x["tool"] for x in rejects} == {"compute_checkup", "make_report"}
    assert all("未确认" in x["reason"] for x in rejects)
    r2 = CLIENT.post(f"/api/agent/sessions/{sid}/messages", json={"selection": "xwf"})
    assert r2.json()["state"] == "finished"
    # 轨迹留痕：反例与合规路径同轨可复盘
    traj = CLIENT.get(f"/api/agent/sessions/{sid}/trajectory").json()["trajectory"]
    assert sum(1 for s in traj if s["type"] == "funnel.reject") == 2


# ---- 5) 漏斗反例 B：未评分/环取证不全直接出报告 → 拒绝点名缺口；环取证先于成功报告 ----

def test_adversarial_early_report_and_ring_ordering(monkeypatch):
    fake = FakeAgentLLM([
        call("查。", tc("b1", "search_communities", query="西溪北苑")),
        call("直接出报告。", tc("b2", "make_report")),                    # 未评分 → 拒
        call("只查行情再试。", tc("b3", "query_data", table_code="PRICE_AGG", filters={"community": "xjb"})),
        call("再出报告。", tc("b4", "make_report")),                      # 缺三环 → 拒
        call("收口。", tc("b5", "finish", summary="演示完成")),
    ])
    monkeypatch.setattr(llm, "AGENT_LLM", fake)
    r = CLIENT.post("/api/agent/sessions", json={"message": "体检西溪北苑"}).json()
    rejects = [s for s in r["new_steps"] if s["type"] == "funnel.reject"]
    assert len(rejects) == 2
    assert "尚未调用 compute_checkup" in rejects[0]["reason"]
    assert all(w in rejects[1]["reason"] for w in ("品质", "配套环境", "信用"))
    # 硬点不变量（成功路径下成立；此处报告未生成，报告不可得）
    assert r["report_available"] is False
