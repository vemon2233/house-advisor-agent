# -*- coding: utf-8 -*-
"""APK 内嵌后端启动器（Kotlin MainActivity 调 start()）。

Chaquopy 把 api/ rules/ datapack/（与桌面版同一份源码）与本文件装进应用私有路径；
Kotlin 侧已把 assets/home/*（pack_v0.sqlite、config/、frontend/dist、env）拷到
filesDir/home。这里先设 HA_HOME 再 import api.app——api/obs、api/llm、api/app、
rules/* 的路径常量都在 import 期求值，HA_HOME 指向 filesDir/home 即完成重定向。
"""
import os
import threading


def start(home_dir: str, port: int = 8080) -> int:
    home = os.path.abspath(home_dir)
    os.environ["HA_HOME"] = home
    os.makedirs(os.path.join(home, "logs"), exist_ok=True)

    import uvicorn
    import api.app as app_mod

    server = uvicorn.Server(uvicorn.Config(
        app_mod.app, host="127.0.0.1", port=int(port), log_level="warning"))
    threading.Thread(target=server.run, name="uvicorn", daemon=True).start()
    return int(port)
