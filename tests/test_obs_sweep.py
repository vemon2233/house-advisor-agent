"""安全工单 T-S3：obs 日志滚动清理——过期文件删除、保留期内不动、失败静默。"""

from datetime import datetime, timedelta
from pathlib import Path

from api.obs import _sweep_old_logs


def _mk(d: Path, offset_days: int, name: str | None = None) -> Path:
    day = (datetime.now() + timedelta(days=offset_days)).strftime("%Y-%m-%d")
    p = d / (name or f"agent_{day}.jsonl")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}\n", encoding="utf-8")
    return p


def test_sweep_removes_expired_keeps_recent(tmp_path):
    old = _mk(tmp_path, -10)                 # 10 天前：过期
    edge = _mk(tmp_path, -6)                 # 6 天前：默认保留 7 天内
    today = _mk(tmp_path, 0)
    removed = _sweep_old_logs(tmp_path, keep_days=7)
    assert removed == 1
    assert not old.exists()
    assert edge.exists() and today.exists()


def test_sweep_ignores_malformed_names(tmp_path):
    keep = _mk(tmp_path, -30, name="agent_notes.jsonl")   # 非 agent_YYYY-MM-DD.jsonl
    weird = _mk(tmp_path, -30, name="agent_2026-13-99.jsonl")  # 非法日期：串比较偏大→保守保留
    removed = _sweep_old_logs(tmp_path, keep_days=7)
    assert keep.exists() and weird.exists()  # 命名不符/日期非法一律不删（保守）
    assert removed == 0


def test_sweep_missing_dir_silent(tmp_path):
    assert _sweep_old_logs(tmp_path / "nope", keep_days=7) == 0   # 不存在不炸
