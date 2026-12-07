"""pytest 公共夹具：session 级构建 v0 包，函数级 DAL；共享 FakeAgentLLM 剧本引擎。"""

import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 测试永不外呼 LLM：空环境变量优先于 .env（load_env 只注入缺失键），
# .env 里的真实 Key 在测试进程中被屏蔽——不烧用户的钱，也不依赖网络。
os.environ["LLM_API_KEY"] = ""

from datapack import build_pack  # noqa: E402
from datapack.dal import DAL  # noqa: E402


@pytest.fixture(scope="session")
def pack(tmp_path_factory) -> Path:
    dest = tmp_path_factory.mktemp("pack") / "pack_test.sqlite"
    return build_pack.build(dest)


@pytest.fixture()
def dal(pack) -> DAL:
    conn = sqlite3.connect(pack)
    yield DAL(conn)
    conn.close()


# ---- 共享剧本引擎：Agent 行为测试全部经它驱动，永不外呼 ----

class FakeAgentLLM:
    """剧本驱动的思考引擎：script 项为 dict（固定响应）或 callable(messages)->dict
    （按消息记忆动态出招——金剧本/审计用）。接口与 api.llm.AgentLLM.chat 对齐。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.last_messages = None

    @property
    def enabled(self):
        return True

    def chat(self, messages, tools=None, sid=None):
        self.calls += 1
        self.last_messages = [dict(m) for m in messages]
        assert self.script, "剧本耗尽——runtime 多调了一轮 LLM"
        step = self.script.pop(0)
        if callable(step):
            step = step(list(messages))
        return step


def tc(id_, name, **args):
    """一次工具调用（arguments 为 dict）。"""
    return {"id": id_, "name": name, "arguments": args}


# 六锚基线与名单（v1.0，V2-TD1 重录；唯一事实源——engine_baseline/e2e/gold 三处共用）
SIX_ANCHOR_BASELINE = {"wll": 95, "yla": 93, "xwf": 88, "xsa": 62, "asl": 65, "xjb": 58}
SIX_ANCHOR_NAMES = {"wll": "未来里", "yla": "云麓公寓", "xwf": "溪望府",
                    "xsa": "西溪水岸", "asl": "岸上蓝山", "xjb": "西溪北苑"}


def call(content, *tcs):
    """一次思考引擎响应：content 可空，tool_calls 批量。"""
    return {"content": content, "tool_calls": list(tcs)}
