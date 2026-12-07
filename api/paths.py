# -*- coding: utf-8 -*-
"""运行时根目录解析——全工程唯一事实源（分发工单 T-P1 收拢）。

三层优先：
1. HA_HOME 环境变量 —— APK/Chaquopy 覆盖（apk_backend 在 import api.app 前设定；
   本函数在各模块 import 期求值，语义与旧的散布式常量完全一致）；
2. PyInstaller frozen —— exe 所在目录（分发黑盒包：.env/日志/数据包/前端 dist
   都放 exe 旁，可写、用户可见）；
3. 源码仓布局 —— api/ 的上一级（04_program/，桌面开发态）。

api/app、api/obs、api/llm、rules/indicators、rules/engine 一律从这里取根，
禁止再各自 `Path(__file__)*`（T-P1 前该表达式散布 5 处）。
"""

import os
import sys
from pathlib import Path


def runtime_root() -> Path:
    override = os.environ.get("HA_HOME")
    if override:
        return Path(override).resolve()
    if getattr(sys, "frozen", False):  # PyInstaller onedir/onefile
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent
