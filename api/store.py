"""会话内存存储（T02 mock 形态）。

单进程内存 dict，够联调用；进程重启即失（mock 可接受）。
T04 换持久化存储时此模块是唯一改动点。
"""

import uuid

SESSIONS: dict[str, dict] = {}


def new_session(payload: dict) -> dict:
    sid = uuid.uuid4().hex[:12]
    sess = {"session_id": sid, **payload}
    SESSIONS[sid] = sess
    return sess


def get(sid: str) -> dict | None:
    return SESSIONS.get(sid)
