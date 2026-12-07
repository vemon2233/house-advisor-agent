"""护栏层（T04）：查表白名单 + 单会话查表预算（超限熔断）+ 重复查询（循环）检测。

包在 DAL 外面——上层（含未来的 LLM function-calling 工具调用）无论怎么取数都过这三道闸。
GuardError 由 app 层统一转 429（熔断信号），绝不静默吞掉。
每次查表与每次熔断都落观测日志（api/obs.py，T07）。
"""

import time

from api.obs import log
from datapack.dal import _TABLE_META_CODE, DAL

DEFAULT_MAX_QUERIES = 200   # 单会话查表上限：一次寻房批量评分（15 盘 × ~8 查询）也在预算内，只拦失控循环
DEFAULT_MAX_REPEATS = 16    # 同一 (表,SQL,参数) 查询上限（2026-12-06 上调 5→16）：
                            # v1.2 数据形态下批量评分合法同参可达 8 次（15 盘 × 2 个共享开发主体）；
                            # 真正的 LLM 死循环由**工具调用层**重复检测拦（runtime TOOL_REPEAT_MAX）

# 共享证据表（2026-12-06 T-D2/T-D3 引入）：市级/区县级**单行聚合**（所有小区共享同一行）——
# Agent 逐盘做四环取证时天然会重复读同一行，这不是循环失控。只计入总预算，豁免重复检测。
SHARED_EVIDENCE_TABLES = {"env_monitor", "env_facilities"}


class GuardError(Exception):
    """护栏熔断：非法表访问 / 查表超限 / 重复查询循环。"""


class QueryBudget:
    def __init__(self, max_queries: int = DEFAULT_MAX_QUERIES, max_repeats: int = DEFAULT_MAX_REPEATS):
        self.max_queries = max_queries
        self.max_repeats = max_repeats
        self.queries = 0
        self.sid: str | None = None   # 会话归因（由 GuardedDAL 注入，熔断日志可按会话过滤）
        self._seen: dict[tuple, int] = {}

    def charge(self, table: str, sql: str, params: tuple):
        self.queries += 1
        if self.queries > self.max_queries:
            log("guard.trip", level="warn", reason="超限熔断", table=table,
                sid=self.sid, queries=self.queries, max=self.max_queries)
            raise GuardError(f"单会话查表超限（>{self.max_queries} 次），熔断")
        if table in SHARED_EVIDENCE_TABLES:   # 共享证据多盘取证：合法重复，不做循环检测
            return
        key = (table, sql, tuple(params))
        n = self._seen.get(key, 0) + 1
        self._seen[key] = n
        if n > self.max_repeats:
            log("guard.trip", level="warn", reason="重复查询循环", table=table, repeats=n,
                sid=self.sid, max=self.max_repeats)
            raise GuardError(f"检测到重复查询循环：{table} 同一查询已执行 {n} 次（上限 {self.max_repeats}）")


class GuardedDAL(DAL):
    """带护栏的 DAL：白名单外的表直接拒；每次 _fetch 计入会话预算并落日志（带会话归因）。

    bulk_mode（2026-12-06）：批量评分（search_candidates 内部 run_checkup 15 盘 × ~13 查询）
    是工具确定性取数，不是 LLM 失控——走独立计数（上限 500 防工具缺陷），不吃会话预算。"""

    BULK_MAX = 500

    def __init__(self, conn, budget: QueryBudget | None = None, sid: str | None = None):
        super().__init__(conn)
        self.budget = budget or QueryBudget()
        self.sid = sid
        self._bulk_depth = 0
        self.bulk_queries = 0
        if sid and self.budget.sid is None:
            self.budget.sid = sid

    def bulk_mode(self):
        from contextlib import contextmanager

        @contextmanager
        def _cm():
            self._bulk_depth += 1
            try:
                yield
            finally:
                self._bulk_depth -= 1
        return _cm()

    def _fetch(self, table: str, sql: str, params=()):
        if table not in _TABLE_META_CODE:
            log("guard.trip", level="warn", reason="非法表访问", table=table, sid=self.sid,
                whitelist=sorted(_TABLE_META_CODE))
            raise GuardError(f"非法表访问：{table}（不在白名单 {sorted(_TABLE_META_CODE)}）")
        if self._bulk_depth:                   # 批量通道：独立计数，不吃会话预算
            self.bulk_queries += 1
            if self.bulk_queries > self.BULK_MAX:
                log("guard.trip", level="warn", reason="批量取数超限", table=table,
                    sid=self.sid, queries=self.bulk_queries, max=self.BULK_MAX)
                raise GuardError(f"批量评分取数超限（>{self.BULK_MAX} 次），疑似工具缺陷")
            t0 = time.perf_counter()
            rows = super()._fetch(table, sql, params)
            log("db.query", table=table, rows=len(rows), sid=self.sid, bulk=True,
                ms=round((time.perf_counter() - t0) * 1000, 2))
            return rows
        self.budget.charge(table, sql, params)
        t0 = time.perf_counter()
        rows = super()._fetch(table, sql, params)
        log("db.query", table=table, rows=len(rows), sid=self.sid,
            ms=round((time.perf_counter() - t0) * 1000, 2),
            budget_used=self.budget.queries, budget_max=self.budget.max_queries)
        return rows
