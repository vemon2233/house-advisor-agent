#!/usr/bin/env bash
# 同步桌面版产物进 APK assets（数据包/配置/前端/.env）+ 应用图标。
# 升级数据或前端后重跑本脚本再 gradle build 即可。env.txt 落地后由 Kotlin 改名 .env。
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
A="$ROOT/android/app/src/main/assets/home"
mkdir -p "$A/datapack" "$A/config" "$A/frontend"
cp "$ROOT/datapack/pack_v0.sqlite" "$A/datapack/"
cp "$ROOT/config/"*.json "$A/config/"
rm -rf "$A/frontend/dist"
cp -r "$ROOT/frontend/dist" "$A/frontend/dist"
cp "$ROOT/.env" "$A/env.txt"
mkdir -p "$ROOT/android/app/src/main/res/drawable"
cp "$ROOT/frontend/public/icon-192.png" "$ROOT/android/app/src/main/res/drawable/icon.png"
echo "assets synced:"; du -sh "$A"/*
