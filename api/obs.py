"""观测日志（T07 追加工单）：所有与 Agent 交互产生的日志，统一 JSONL 落盘。

记录面（全链路）：
  http.request   每次 API 调用（方法/路径/状态/耗时）
  session.create 会话建立（模式/输入）
  msg.in         用户上行（text/selection/supplement）
  agent.event    Agent 事件流逐条（type + 规则/表/分值摘要）
  report.ready   报告就绪（总分/重大数）
  db.query       GuardedDAL 每次查表（表/行数/耗时/预算用量）
  guard.trip     护栏熔断（白名单/超限/循环）
  llm.call       LLM 调用结果（成功/降级/耗时/字数——绝不记 Key 与全文）

存储：04_program/logs/agent_YYYY-MM-DD.jsonl（追加写，UTF-8，线程安全锁；
不进 git；不写数据包 SQLite——包保持确定性构建产物）。
滚动清理（T-S3）：保留最近 LOG_KEEP_DAYS 天（默认 7，HA_LOG_KEEP_DAYS 可覆盖），
新一天首写与进程启动时清扫过期文件（手机 filesDir 防膨胀）。
查看：GET /api/logs（过滤 kind/sid/level/limit）或前端 #/logs。
"""

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

from api.paths import runtime_root

# HA_HOME 覆盖运行时根目录（APK/Chaquopy：代码装在私有路径，数据/日志指向 filesDir；
# 桌面版不设该变量，行为不变）——根目录解析统一走 api/paths（T-P1 收拢，exe 分发同源）
LOG_DIR = runtime_root() / "logs"


# 日志滚动清理（安全工单 T-S3）：只保留最近 N 天的 agent_YYYY-MM-DD.jsonl，防手机
# filesDir 无限膨胀；新一天首写时清扫（无每写开销），进程启动时也扫一次
LOG_KEEP_DAYS = int(os.environ.get("HA_LOG_KEEP_DAYS", "7"))
_LOCK = threading.Lock()


def _sweep_old_logs(directory: Path | None = None, keep_days: int = LOG_KEEP_DAYS) -> int:
    """删除超过保留期的日志文件，返回删除数。纯目录操作、失败静默（日志清理
    绝不能反过来打断业务写入）。可传入目录便于测试。"""
    d = directory or LOG_DIR
    cutoff = (datetime.now() - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    removed = 0
    try:
        for p in sorted(d.glob("agent_*.jsonl")):
            date_part = p.stem.split("_", 1)[1]
            if len(date_part) == 10 and date_part < cutoff:
                p.unlink()
                removed += 1
    except OSError:
        pass
    return removed


_sweep_old_logs()                                     # 进程启动即扫一次（长驻进程兜底）


def log(kind: str, level: str = "info", **fields):
    """追加一条结构化日志（同时打到 stderr 便于 uvicorn 控制台查看）。"""
    rec = {"ts": datetime.now().isoformat(timespec="milliseconds"),
           "level": level, "kind": kind, **fields}
    with _LOCK:
        LOG_DIR.mkdir(exist_ok=True)
        path = LOG_DIR / f"agent_{datetime.now():%Y-%m-%d}.jsonl"
        if not path.exists():
            _sweep_old_logs()                         # 新一天首写触发滚动清理
        # SR4-E 回灌：写盘永不抛——序列化失败（深嵌套 RecursionError/怪类型）降级为
        # 最小事件行；编码失败（孤立代理项）errors=replace 兜底。观测日志绝不能
        # 反过来打断业务请求（曾：合法消息含 \ud800 → UnicodeEncodeError → 裸 500）
        try:
            line = json.dumps(rec, ensure_ascii=False)
        except (TypeError, ValueError, RecursionError, OverflowError):
            line = json.dumps({"ts": rec.get("ts"), "level": "warn",
                               "kind": "obs.unserializable"}, ensure_ascii=True)
        try:
            with path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except (UnicodeEncodeError, OSError):
            try:
                with path.open("a", encoding="utf-8", errors="replace") as f:
                    f.write(line.encode("utf-8", errors="replace").decode("utf-8",
                                                                          errors="replace") + "\n")
            except Exception:
                pass
    try:
        import sys
        print(f"[obs] {line}", file=sys.stderr)
    except Exception:
        pass
    return rec


def read_logs(date: str | None = None, kind: str | None = None, sid: str | None = None,
              level: str | None = None, limit: int = 200) -> list[dict]:
    """读日志（默认今天，倒序取最近 limit 条后正序返回）。"""
    d = date or f"{datetime.now():%Y-%m-%d}"
    path = LOG_DIR / f"agent_{d}.jsonl"
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if kind and rec.get("kind") != kind:
                continue
            if sid and rec.get("sid") != sid:
                continue
            if level and rec.get("level") != level:
                continue
            out.append(rec)
    return out[-limit:]
