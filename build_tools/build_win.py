# -*- coding: utf-8 -*-
"""Windows 分发包构建（分发工单 T-P3）。

流程：staging（源码拷贝 → T-P2 混淆）→ PyInstaller onedir → 数据/文档旁置 exe
→ 打 zip。产物：build_tools/_dist/HouseAdvisor/ 与 HouseAdvisor_win_<日期>.zip。

旁置件（runtime_root 在 frozen 态解析为 exe 目录，T-P1）：
  datapack/pack_v0.sqlite（预构建，版本与代码同源 → ensure_pack 启动秒过不重建）
  config/、frontend/dist/、.env（真 Key，质询定案：账户 ¥10 上界、测完删）、
  RUN.md / PROBE_API.md / start.bat / BUILD_INFO.txt

用法：cd 04_program && python build_tools/build_win.py
前提：pip install pyinstaller（6.x 实测 6.22.3）；.env 已填 Key。
"""

import datetime as dt
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from obfuscate import obfuscate_tree

ROOT = Path(__file__).resolve().parent.parent          # 04_program
HERE = Path(__file__).resolve().parent                 # build_tools
STAGING = HERE / "_staging"
BUILD = HERE / "_build"
DIST = HERE / "_dist"
APP_NAME = "HouseAdvisor"
RUNTIME_DIRS = ("api", "rules", "datapack", "report")

# uvicorn 运行期按字符串动态 import 的实现模块（hooks-contrib 不全包，显式钉上）
HIDDEN_IMPORTS = [
    "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl", "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto", "uvicorn.lifespan", "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
]

MAIN_PY = '''\
# -*- coding: utf-8 -*-
"""分发包入口（构建脚本生成）：起 uvicorn 并延迟打开浏览器。"""
import os
import threading
import time
import webbrowser

import uvicorn

import api.app as app_mod

PORT = int(os.environ.get("HA_PORT", "8000"))


def _open_browser():
    time.sleep(1.5)
    try:
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
    except Exception:
        pass


if __name__ == "__main__":
    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run(app_mod.app, host="127.0.0.1", port=PORT, log_level="info")
'''


def _prepare_staging() -> None:
    if STAGING.exists():
        shutil.rmtree(STAGING)
    for d in RUNTIME_DIRS:
        shutil.copytree(ROOT / d, STAGING / d,
                        ignore=shutil.ignore_patterns("__pycache__", "raw", "*.sqlite"))
    (STAGING / "main.py").write_text(MAIN_PY, encoding="utf-8")
    n = obfuscate_tree(STAGING)
    print(f"[build] staging 混淆 {n} 文件")


def _run_pyinstaller() -> None:
    cmd = [sys.executable, "-m", "PyInstaller",
           "--noconfirm", "--clean", "--onedir", "--name", APP_NAME,
           "--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD),
           "--paths", str(STAGING),
           *[f"--hidden-import={m}" for m in HIDDEN_IMPORTS],
           str(STAGING / "main.py")]
    subprocess.run(cmd, check=True)


def _assemble() -> Path:
    app_dir = DIST / APP_NAME
    (app_dir / "datapack").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "datapack" / "pack_v0.sqlite", app_dir / "datapack" / "pack_v0.sqlite")
    shutil.copytree(ROOT / "config", app_dir / "config", dirs_exist_ok=True)
    shutil.copytree(ROOT / "frontend" / "dist", app_dir / "frontend" / "dist",
                    dirs_exist_ok=True)
    shutil.copy2(ROOT / ".env", app_dir / ".env")
    for f in ("RUN.md", "PROBE_API.md", "start.bat"):
        shutil.copy2(HERE / "assets" / f, app_dir / f)
    info = (f"app=好居智检Agent (HouseAdvisor)\n"
            f"build_date={dt.date.today().isoformat()}\n"
            f"fastapi_version=0.3.0  pack_version=v1.2  pytest=215\n"
            f"python=3.12.6  pyinstaller=onedir\n")
    (app_dir / "BUILD_INFO.txt").write_text(info, encoding="utf-8")
    return app_dir


def _zip(app_dir: Path) -> Path:
    stamp = dt.date.today().isoformat()
    zpath = DIST / f"HouseAdvisor_win_{stamp}.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(app_dir.rglob("*")):
            zf.write(p, p.relative_to(DIST))
    return zpath


def main() -> None:
    if not (ROOT / ".env").exists():
        sys.exit("缺少 04_program/.env（分发包要带 Key，先补 .env 再构建）")
    if not (ROOT / "frontend" / "dist").exists():
        sys.exit("缺少 frontend/dist（先 npm run build）")
    for d in (BUILD, DIST):
        if d.exists():
            shutil.rmtree(d)
    _prepare_staging()
    _run_pyinstaller()
    app_dir = _assemble()
    exe = app_dir / f"{APP_NAME}.exe"
    assert exe.exists() and (app_dir / ".env").exists() \
        and (app_dir / "datapack" / "pack_v0.sqlite").exists()
    zpath = _zip(app_dir)
    print(f"[build] OK: {exe}")
    print(f"[build] zip: {zpath}  ({zpath.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
