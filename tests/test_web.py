"""前端测试（V2-T03 重写）：Vue 产物同源挂载 / 无 emoji 扫描（源码+产物）/ 契约覆盖。

dist 为构建产物（npm run build）；未构建时跳过挂载类断言——pytest 不依赖 Node。
"""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import app

CLIENT = TestClient(app)
FRONT = Path(__file__).resolve().parent.parent / "frontend"
DIST = FRONT / "dist"
SKETCH = Path(__file__).resolve().parent.parent.parent / "02_sketch"
BUILT = DIST.is_dir() and (DIST / "index.html").exists()

# emoji 码位段（杂项符号/表情/补充符号/旗帜/变体选择符）。
# 文本箭头 → (U+2192) 是草图定稿惯例，不属于 emoji，不扫描。
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF\U0000FE0F]")

pytestmark = pytest.mark.skipif(not BUILT, reason="前端未构建（cd frontend && npm run build）")


def test_static_frontend_served():
    r = CLIENT.get("/")
    assert r.status_code == 200 and "好居智检Agent" in r.text
    # API 与静态同源共存
    assert CLIENT.get("/api/health").json()["ok"] is True


def test_entry_documents_no_cache():
    """真机反馈根治（2026-12-07）：APK 升级保留数据时 WebView 启发式缓存旧 index.html——
    入口文档（html/manifest）必须 no-cache 回源验证；哈希资产不受影响。"""
    for path in ("/", "/index.html", "/manifest.webmanifest"):
        r = CLIENT.get(path)
        assert r.headers.get("cache-control") == "no-cache", path


def test_frontend_source_no_emoji():
    for f in FRONT.glob("src/**/*.*"):
        if f.suffix in (".vue", ".js", ".css", ".html"):
            m = EMOJI_RE.search(f.read_text(encoding="utf-8"))
            assert not m, f"{f} 含 emoji：U+{ord(m.group()):04X}"


def test_dist_no_emoji():
    for f in DIST.rglob("*"):
        if f.suffix in (".html", ".js", ".css"):
            m = EMOJI_RE.search(f.read_text(encoding="utf-8"))
            assert not m, f"{f.name} 含 emoji：U+{ord(m.group()):04X}"


def test_sketch_no_emoji():
    for f in SKETCH.glob("*.html"):
        m = EMOJI_RE.search(f.read_text(encoding="utf-8"))
        assert not m, f"{f.name} 含 emoji：U+{ord(m.group()):04X}"


def test_vue_source_covers_sse_contract():
    """前端消费 SSE 7 型 + turn.end + agent.error（api.js 契约面；option.request 经
    store 激活 ask 面板渲染）。"""
    api_js = (FRONT / "src" / "api.js").read_text(encoding="utf-8")
    assert "turn.end" in api_js and "agent.error" in api_js
    store_js = (FRONT / "src" / "stores" / "session.js").read_text(encoding="utf-8")
    assert "option.request" in store_js
    src_all = "".join(f.read_text(encoding="utf-8") for f in FRONT.glob("src/**/*.vue"))
    # supplement.received 不再前端渲染（2026-12-07 用户裁定：补充值走 user.echo 用户气泡）
    for t in ("agent.thought", "agent.final", "agent.observation",
              "ring.progress", "report.ready", "funnel.reject", "guard"):
        assert t in src_all, t
    si = (FRONT / "src" / "components" / "StepItem.vue").read_text(encoding="utf-8")
    assert "supplement.received" not in si and "用户补充" not in si
    # 打字机组件存在（渲染职责）
    assert (FRONT / "src" / "components" / "TypewriterText.vue").exists()


def test_design_tokens_match_sketch():
    """tokens 与草图 :root 一致（手写移植的视觉契约锚点）。"""
    css = (FRONT / "src" / "tokens.css").read_text(encoding="utf-8")
    for token in ("--ink:#1B2430", "--blue:#2E5AAC", "--teal:#0E8A6D", "--red:#E5484D",
                  "--paper:#F4F6F8", "--amber:#F5A524", "--green:#30A46C"):
        assert token.replace(" ", "") in css.replace(" ", ""), token
    # 无红黄绿灯措辞（全站口径：指标出带符号分值）
    all_src = css + "".join(f.read_text(encoding="utf-8") for f in FRONT.glob("src/**/*.vue"))
    assert "红绿灯" not in all_src and "traffic" not in all_src.lower()


def test_unconfigured_state_presented():
    home = (FRONT / "src" / "views" / "HomeView.vue").read_text(encoding="utf-8")
    assert "LLM_API_KEY" in home and "未配置" in home     # ADR-0002 未配置态 UI


def test_topbar_and_deal_switch_sources():
    """T-F1：全站顶部栏——四主路由（含租兄弟路由）meta.topbar、TopBar 组件挂 App、
    设置页「当前模式」行、首页大 segmented 移除（顶部栏为唯一开关入口）。"""
    router_js = (FRONT / "src" / "router.js").read_text(encoding="utf-8")
    for seg in ("path: '/', component: HomeView, meta: { topbar: true }",
                "path: '/checkup', component: ChatView, meta: { topbar: true }",
                "path: '/rent/checkup', component: ChatView, meta: { topbar: true }",
                "path: '/hunt', component: HuntView, meta: { topbar: true }",
                "path: '/rent/hunt', component: HuntView, meta: { topbar: true }",
                "path: '/report', component: ReportView, meta: { topbar: true }",
                "path: '/settings', component: SettingsView, meta: { topbar: true }",
                "path: '/logs', component: LogsView }"):
        assert seg in router_js, seg
    assert (FRONT / "src" / "components" / "TopBar.vue").exists()
    app_vue = (FRONT / "src" / "App.vue").read_text(encoding="utf-8")
    assert "top-bar" in app_vue and "route.meta.topbar" in app_vue
    top = (FRONT / "src" / "components" / "TopBar.vue").read_text(encoding="utf-8")
    assert "好居智检Agent" in top and "setDeal" in top   # 品牌名固定不随 deal 变（质询裁量）
    assert 'src="/icon-192.png"' in top                  # 顶栏 logo 换用户图（与安装 logo 同源）
    settings = (FRONT / "src" / "views" / "SettingsView.vue").read_text(encoding="utf-8")
    assert "当前模式" not in settings                   # 设置页切换统一走顶部栏（用户裁定）
    home = (FRONT / "src" / "views" / "HomeView.vue").read_text(encoding="utf-8")
    assert "deal-switch" not in home                     # 大 segmented 移除
    # 会话视图 deal 跟随路由（兄弟路由组件复用导航的安全网，T-F2 无感切换依赖）
    for v in ("ChatView.vue", "HuntView.vue"):
        src = (FRONT / "src" / "views" / v).read_text(encoding="utf-8")
        assert "immediate: true" in src and "setDeal" in src, v


def test_page_stay_alive_sources():
    """T-G2 切页停留：会话/报告页 keep-alive 保活 + onActivated 重同步（mode 复位、
    报告重取）+ 打字机历史即完（挂载时已存在的步骤不做逐字动画）。"""
    app_vue = (FRONT / "src" / "App.vue").read_text(encoding="utf-8")
    assert "keep-alive" in app_vue and 'include="ChatView,HuntView,ReportView"' in app_vue
    for v, mode in (("ChatView.vue", "checkup"), ("HuntView.vue", "hunt")):
        src = (FRONT / "src" / "views" / v).read_text(encoding="utf-8")
        assert "onActivated" in src and f"setMode('{mode}')" in src, v
    assert "onActivated(load)" in (FRONT / "src" / "views" / "ReportView.vue").read_text(encoding="utf-8")
    tw = (FRONT / "src" / "components" / "TypewriterText.vue").read_text(encoding="utf-8")
    assert "animate" in tw and "!props.animate" in tw      # 历史即完开关
    tl = (FRONT / "src" / "components" / "TurnList.vue").read_text(encoding="utf-8")
    assert ':animate="live"' in tl                      # 步骤挂载瞬间本槽在流才播动画
    si = (FRONT / "src" / "components" / "StepItem.vue").read_text(encoding="utf-8")
    assert ':animate="animate"' in si


def test_report_page_rework_sources():
    """T-G3 报告页重构：就绪头卡→重大置顶→四环得分（RingBar 带覆盖）→参谋点评→
    分值明细默认折叠（记法图例）→尾部合规落款；?sid= 直达；空态居中引导。"""
    rv = (FRONT / "src" / "views" / "ReportView.vue").read_text(encoding="utf-8")
    assert "体检报告已就绪" in rv and "score-hero" in rv
    assert "重大失分项" in rv
    assert "四环得分" in rv and "参谋点评" in rv
    assert "openedRings" in rv and "ring-fold" in rv            # 明细默认折叠
    assert "+4/6.4" in rv                                       # 记法图例（花盆反馈⑨）
    assert "还没有体检报告" in rv and "report-empty" in rv      # 空态居中
    assert "去体检" in rv and "去找房" in rv
    assert "route.query.sid" in rv and "onActivated(load)" in rv  # sid 直达 + 回归重取
    assert "数据来源：浙江省数据开放平台（下载日期 2026-12-04）" in rv  # 合规落款
    rb = (FRONT / "src" / "components" / "RingBar.vue").read_text(encoding="utf-8")
    assert "覆盖" in rb and "r.coverage != null" in rb          # 净分链标签带覆盖（⑧）
    si = (FRONT / "src" / "components" / "StepItem.vue").read_text(encoding="utf-8")
    assert "查看本会话报告" in si and "`/report?sid=${sid}`" in si
    tl = (FRONT / "src" / "components" / "TurnList.vue").read_text(encoding="utf-8")
    assert ":sid=\"sid\"" in tl
    store = (FRONT / "src" / "stores" / "session.js").read_text(encoding="utf-8")
    assert "exportUrl" not in store and "reportUrl" not in store  # 旧 getter 清理


def test_settings_slim_sources():
    """T-G5 设置页收口：画像权重卡隐藏（不做自定义，用户裁定）+ 来源清单头部合规落款。"""
    settings = (FRONT / "src" / "views" / "SettingsView.vue").read_text(encoding="utf-8")
    assert "画像权重" not in settings and "weights" not in settings
    assert "/api/config" not in settings                     # 权重取数一并撤下
    assert "数据来源：浙江省数据开放平台（下载日期 2026-12-04）" in settings
    assert "交互日志" not in settings and "to=\"/logs\"" not in settings  # 入口撤下（用户裁定）
    # Agent 合规卡（2026-12-07 用户裁定二修）：logo + 三行三列（无编号无等级）全亮「通过」
    assert "Agent 合规" in settings and "9/9 通过" in settings
    assert "comp-grid" in settings and "compliance.png" in settings
    assert "P01" not in settings and "等级" not in settings      # 编号与等级撤下
    for topic in ("App 调用需同意", "按最新授权行动"):
        assert topic in settings, topic
    css = (FRONT / "src" / "tokens.css").read_text(encoding="utf-8")
    assert ".wbar" not in css and ".wdot" not in css         # 死样式清理


def test_scrollbars_hidden_globally():
    """手机 App 范式（2026-12-07 用户裁定）：全站隐藏滚动条，手势直接滑动。"""
    css = (FRONT / "src" / "tokens.css").read_text(encoding="utf-8")
    assert "scrollbar-width: none" in css          # Firefox
    assert "*::-webkit-scrollbar { display: none; }" in css   # Chromium / WebView


def test_composer_input_always_typeable():
    """T-G6 花盆反馈「追加 3 次后无法输入」的前端锚：输入框**永不禁用**——思考中可输入
    （T-F4）、完成态可复活续聊（T-F5）。禁用只允许出现在发送按钮上。"""
    for v in ("ChatView.vue", "HuntView.vue"):
        src = (FRONT / "src" / "views" / v).read_text(encoding="utf-8")
        m = re.search(r"<input\b[^>]*>", src, re.S)
        assert m, v
        assert "disabled" not in m.group(), (v, m.group())


def test_webview_layout_and_privacy_gate_fixes():
    """真机反馈修复（2026-12-07 APK v3→v4）：① composer input 的 min-width:auto 在
    WebView 垫在 min-content 上不收缩、发送钮被挤出屏——min-width:0 + 按钮 flex:none；
    ② 隐私门遮罩在 /agreement 让位（fixed z-50 + 模糊曾把协议页盖住看不了）。"""
    css = (FRONT / "src" / "tokens.css").read_text(encoding="utf-8")
    assert "min-width: 0;" in css and ".composer .btn { flex: none; }" in css
    assert ".chat-page .composer { margin: 0 -14px; }" in css   # 输入条两侧贴屏边（用户裁定）
    app_vue = (FRONT / "src" / "App.vue").read_text(encoding="utf-8")
    assert "!privacyOk && !onAgreement" in app_vue
    assert "route.path === '/agreement'" in app_vue
