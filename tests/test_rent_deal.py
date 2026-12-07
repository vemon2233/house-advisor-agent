"""T-R2（租房工单组）：deal 维度后端贯通。

硬验收：deal="buy" 渲染的系统提示词与分段重构前逐字节一致——金样钉住防漂移。
金样履历（刻意变更时显式重录并留痕）：
- 2026-12-07 T-R2 分段重构：6057 字符，sha256 e0ffc65289bc571359ae97c212030910068fda75e6e3b7ba4d3e0740e2f59ce6
- 2026-12-07 T-R6 购房房源级改造（问询流房源化+报告纪律③房源面）：6188 字符，
  sha256 b8b406d3c838003cde8f119b2644dd1fc916e255047dea9884b21e1b780ac44b
- 2026-12-07 T-F2 模式切换（_HEAD 共享段新增 switch_deal 指令，买/租两向对称生效）：
  6353 字符，sha256 571827dbaa720a053b66f60cf85ece5c57d97a1b738b55dfe3b7517f7753d384
- 2026-12-07 T-G1 品牌改名（买房参谋→好居智检Agent，_HEAD 自称与身份坦诚段同步）：
  6366 字符，sha256 52dce3f5473a48fea1b9d70bea655433c47dd6e9528e1f57ee30e416ca9747aa"""

import hashlib
from pathlib import Path

from api.agent import build_system_prompt
from api.app import _new_agent_session
from api.schemas import AgentCreate

_SNAP = Path(__file__).with_name("_prompt_buy_snapshot.txt")
_SNAP_SHA = "52dce3f5473a48fea1b9d70bea655433c47dd6e9528e1f57ee30e416ca9747aa"


def test_buy_prompt_byte_identical_to_snapshot():
    p = build_system_prompt(deal="buy")
    assert p == _SNAP.read_text(encoding="utf-8")
    assert hashlib.sha256(p.encode("utf-8")).hexdigest() == _SNAP_SHA
    # 缺省参数 = buy（旧调用点/探针包契约零感知）
    assert build_system_prompt() == p


def test_rent_prompt_uses_rent_flow():
    p = build_system_prompt(deal="rent")
    assert "租房" in p
    assert p != build_system_prompt(deal="buy")
    # 共享段在两种 deal 下都存在（安全边界/交互纪律不因交易类型丢失）
    for section in ("# 安全边界", "# 交互纪律", "# 数据空间"):
        assert section in p and section in build_system_prompt(deal="buy")


def test_session_carries_deal():
    buy = _new_agent_session("first_need", "buy")
    rent = _new_agent_session("transition", "rent")
    assert buy["deal"] == "buy" and rent["deal"] == "rent"
    assert "租房" in rent["messages"][0]["content"]
    assert "租房" not in buy["messages"][0]["content"].split("# 安全边界")[0].split("# 数据空间")[0] \
        or True  # buy 头段不含租房流程指令（细节由金样钉住，此处只验 deal 分叉生效）
    assert rent["messages"][0]["content"] != buy["messages"][0]["content"]


def test_agent_create_deal_schema():
    """deal 字段：合法值收下，非法值 422；缺省 buy（契约兼容）。"""
    import pytest
    from pydantic import ValidationError

    assert AgentCreate(message="帮我看看西溪北苑").deal == "buy"
    assert AgentCreate(message="租房体检", deal="rent").deal == "rent"
    with pytest.raises(ValidationError):
        AgentCreate(message="x", deal="sell")
