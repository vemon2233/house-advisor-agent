"""LLM 边界模块（V2）：.env 加载 + Agent 思考引擎（function calling）。

- 仅 Agent 模式（ADR-0002）：无 Key / 调用失败 → 明确的配置引导错误
  （LLMNotConfigured / LLMUnavailable），不做规则链降级；
- 配置来源（优先级）：进程环境变量 > 04_program/.env 文件（load_env，密钥不进仓库/不进 APK 源）；
  端点走 OpenAI 兼容协议（DeepSeek 等国产服务均兼容）；
- 观测纪律：llm.call 绝不记 Key 与完整入参，只记结果摘要（正文/所调工具名/耗时）。
"""

import os
from pathlib import Path

import httpx

from api.obs import log
from api.paths import runtime_root


def load_env(path: Path | None = None) -> dict:
    """极简 .env 读取（零依赖）：KEY=VALUE，# 注释，值可带引号。

    已存在的进程环境变量优先（.env 不覆盖真实环境）；返回本次实际注入的键值。
    约定文件位置：04_program/.env（与 uvicorn 启动目录一致）。"""
    p = Path(path) if path is not None else runtime_root() / ".env"
    loaded: dict = {}
    if not p.exists():
        return loaded
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
            loaded[k] = v
    return loaded


load_env()   # 模块导入时注入（改 .env 后重启服务生效）


class LLMNotConfigured(Exception):
    """未配置态（ADR-0002）：无 Key——给出配置引导，不做规则降级。"""


class LLMUnavailable(Exception):
    """LLM 不可用（网络/服务故障/响应不合法）——同样给配置引导错误，不降级。"""


class AgentLLM:
    """Agent 循环的思考引擎：OpenAI 兼容 function calling（非流式；SSE 流式契约在传输层）。

    输入 = 全轨迹消息记忆（system + 历轮）+ 工具 schema；输出归一化为
    {"content": str, "tool_calls": [{"id", "name", "arguments"(dict)}]}。
    绝不记 Key 与完整入参；obs 落 llm.call（带 sid 归因、正文与所调工具名）。
    """

    def __init__(self, timeout: float = 60.0):
        self.api_key = os.environ.get("LLM_API_KEY", "")
        self.base_url = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")
        self.model = os.environ.get("LLM_MODEL", "deepseek-chat")
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             sid: str | None = None) -> dict:
        if not self.enabled:
            raise LLMNotConfigured(
                "未配置 LLM_API_KEY——请在 04_program/.env 写入 LLM_API_KEY（DeepSeek 等 "
                "OpenAI 兼容服务，可配 LLM_BASE_URL/LLM_MODEL）后重启服务")
        import json
        import time
        t0 = time.perf_counter()
        payload = {"model": self.model, "messages": messages, "temperature": 0.3}
        if tools:
            payload["tools"] = tools
        try:
            r = httpx.post(
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload, timeout=self.timeout)
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
        except Exception as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            body = ""
            if code is not None:
                try:      # 错误体摘要（诊断 400/402/429；截断防刷屏，绝不含 Key）
                    body = str(e.response.text)[:200]
                except Exception:
                    body = ""
            log("llm.call", ok=False, model=self.model, sid=sid, level="warn",
                ms=round((time.perf_counter() - t0) * 1000), http_status=code, body=body,
                degrade=f"Agent 思考调用失败：{type(e).__name__}")
            raise LLMUnavailable(
                f"LLM 调用失败（{type(e).__name__}"
                + (f" {code}" if code else "") + f"）：{body or '请检查网络与 04_program/.env 配置'}") from e
        tool_calls = []
        for t in (msg.get("tool_calls") or []):
            try:
                args = json.loads(t["function"]["arguments"] or "{}")
            except json.JSONDecodeError as e:
                log("llm.call", ok=False, model=self.model, sid=sid, level="warn",
                    degrade=f"工具参数非合法 JSON：{t['function'].get('name')}")
                raise LLMUnavailable(
                    f"LLM 返回的工具调用参数不是合法 JSON（{t['function'].get('name')}）：{e}") from e
            tool_calls.append({"id": t["id"], "name": t["function"]["name"], "arguments": args})
        content = (msg.get("content") or "").strip()
        log("llm.call", ok=True, model=self.model, sid=sid,
            ms=round((time.perf_counter() - t0) * 1000), chars=len(content),
            tools=[tc["name"] for tc in tool_calls],
            out=content or None)          # AI 思考正文（观测需要；Key/入参绝不记）
        return {"content": content, "tool_calls": tool_calls}


AGENT_LLM = AgentLLM()   # 模块级单例；测试用 monkeypatch 替换为 FakeAgentLLM
