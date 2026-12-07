// 会话状态（pinia）：四槽隔离（T-R4 买/租 × 体检/找房）——每个槽各自独立会话
// （sid/轨迹/提问/候选/报告），互不串台；sid 经 localStorage 四 key 跨刷新恢复。
// deal（buy/rent）为全局状态：顶栏切换（T-F1）、持久化（ha_deal）、所有页面自跟随。
// SSE 流式期间切 tab / 切 deal 不串台：send 捕获发起时的槽位与 deal，步骤只写该槽。
// T-F2 起摄取以**槽对象**为锚（非槽名）：deal.switched 事件到达时槽对象原地移交到
// 目标 deal 的槽（引用不变，本轮流式继续写同一对象）——无感切换，对话画面零跳动。
import { defineStore } from 'pinia'
import { api, streamPost } from '../api'
import { router } from '../router'

const LS_OLD = 'ha_sid'                       // 单槽时代的 key：一次性迁移到购房体检槽
const LS_DEAL = 'ha_deal'
const LS_KEY = {
  buy_checkup: 'ha_sid_buy_checkup', rent_checkup: 'ha_sid_rent_checkup',
  buy_hunt: 'ha_sid_buy_hunt', rent_hunt: 'ha_sid_rent_hunt'
}
// 双槽时代（买/租拆分前）的 key 迁移到购房侧——既有用户不丢会话
const LS_LEGACY = { ha_sid_checkup: 'buy_checkup', ha_sid_hunt: 'buy_hunt' }
const SLOTS = Object.keys(LS_KEY)

function _blank () {
  return { sid: null, steps: [], ask: null,
           finished: false, reportAvailable: false, candidates: [] }
}

function _state () {
  const s = { streaming: false, streamingSlot: null, abortCtl: null, conn: 'checking', error: '' }
  for (const k of SLOTS) s[k] = _blank()
  s.deal = localStorage.getItem(LS_DEAL) === 'rent' ? 'rent' : 'buy'
  s.mode = 'checkup'
  s.lastReport = { buy: null, rent: null }   // 每 deal 最近出报告的槽名（复合）
  return s
}

export const useSession = defineStore('session', {
  state: _state,

  getters: {
    cur (s) { return s[`${s.deal}_${s.mode}`] },
    reportSlot (s) { return s[s.lastReport[s.deal] || `${s.deal}_checkup`] },
    // T-G3：报告页改带 sid 直达（?sid= 或缺省 reportSlot），原两枚 URL 旧 getter 已移除
    // 槽感知的流式态（T-F4，修 T-F1/T-F3 遗留）：spinner/停止钮只出现在真正在流的槽
    busyHere (s) { return s.streaming && s.streamingSlot === `${s.deal}_${s.mode}` }
  },

  actions: {
    setMode (m) { this.mode = m },
    setDeal (d) {
      if (d !== 'buy' && d !== 'rent') return
      this.deal = d
      localStorage.setItem(LS_DEAL, d)
    },

    async checkHealth () {
      try {
        await api('/api/health')
        this.conn = 'ok'
      } catch (e) {
        this.conn = e.status === 503 ? 'unconfigured' : 'down'
      }
    },

    reset () {
      const slot = `${this.deal}_${this.mode}`     // 只重置当前槽，其余槽的会话不受影响
      this[slot] = _blank()
      localStorage.removeItem(LS_KEY[slot])
      this.error = ''
    },

    _noteReport (m) { this.lastReport[m.split('_')[0]] = m },

    _keyOf (c) { return SLOTS.find((k) => this[k] === c) },

    _ingestEnd (c, end) {
      c.ask = end.ask || null
      c.finished = end.finished
      c.reportAvailable = end.report_available
      if (end.report_available) this._noteReport(this._keyOf(c))
    },

    _ingestStep (c, s) {
      if (s.type === 'session.start') {          // 建会话流首个传输层事件（T-F4）：首轮流
        if (s.session_id && !c.sid) {             // 中途即可拿到 sid——停止钮可取消首轮
          c.sid = s.session_id
          localStorage.setItem(LS_KEY[this._keyOf(c)], c.sid)
        }
        return                                    // 不进 steps（非轨迹步骤）
      }
      c.steps.push(s)
      if (s.type === 'option.request') {       // 挂起提问即时激活（不等 turn.end）
        c.ask = { ask_id: s.ask_id, kind: s.kind, prompt: s.prompt,
                  options: s.options, input_hint: s.input_hint, multi: !!s.multi }
      }
      if (s.type === 'report.ready') {         // 报告归属即时确定（2026-12-06 反馈#3）：
        c.reportAvailable = true               // 「查看报告」在流中即可点击，不等 turn.end
        this._noteReport(this._keyOf(c))
      }
      if (s.type === 'deal.switched') this._switchDeal(c, s.deal)   // T-F2 无感切换
    },

    _switchDeal (c, target) {
      // 槽对象原地移交（Q3-A 定案：线程带走，已答的楼层/装修上下文继续用）。
      // 覆盖规则：目标槽若有旧会话则放弃追踪（用户最新意图优先）。
      const fromKey = this._keyOf(c)
      const mode = fromKey.split('_')[1]
      const toKey = `${target}_${mode}`
      if (fromKey !== toKey) {
        this[toKey] = c
        this[fromKey] = _blank()
        c.candidates = []                       // 旧 deal 候选不带入（后端已清，前端槽同步）
        if (localStorage.getItem(LS_KEY[fromKey])) localStorage.removeItem(LS_KEY[fromKey])
        if (c.sid) localStorage.setItem(LS_KEY[toKey], c.sid)
      }
      // 只在用户正看着这通对话（处于其对应路由）时动全局 deal 与 URL——别处不打扰；
      // router.replace 同组件复用不重挂载，静默换 URL（刷新/恢复进对页面），零闪跳。
      const seg = (d) => (d === 'rent' ? '/rent/' : '/') + (mode === 'checkup' ? 'checkup' : 'hunt')
      if (router.currentRoute.value.path === seg(fromKey.split('_')[0])) {
        this.setDeal(target)
        router.replace(seg(target))
      }
    },

    async send (text, selection = null, supplement = null) {
      const body = selection ? { selection } : (supplement ? { supplement } : { text })
      await this._stream(body)                     // 用户气泡由后端 user.echo 轨迹步骤渲染（T-F3）
    },

    async sendMulti (ids) {                    // 关注主题多选定调（2026-12-06 三件套）
      this.cur.ask = null
      await this._stream({ selections: ids })
    },

    async sendSkip () {                        // 跳过此题（后端计数降频）
      this.cur.ask = null
      await this._stream({ skip: true })
    },

    async sendForce () {                       // 停止询问、立即查询（熔断）
      this.cur.ask = null
      await this._stream({ force_query: true })
    },

    async _stream (body, retried = false) {
      const m = `${this.deal}_${this.mode}`    // 捕获发起槽+deal：流式期间切 tab/deal 也不写错槽
      const d = this.deal
      const c = this[m]                        // 槽对象锚（T-F2）：deal.switched 移交后仍指同一对象
      this.error = ''
      this.streaming = true
      this.streamingSlot = m
      this.abortCtl = new AbortController()    // 停止钮（T-F4）：立即断流
      try {
        if (!c.sid) {
          await streamPost('/api/agent/sessions/stream',
                           { message: body.text || '', deal: d }, {
            signal: this.abortCtl.signal,
            onStep: (s) => this._ingestStep(c, s),
            onEnd: (end) => {
              c.sid = end.session_id
              localStorage.setItem(LS_KEY[this._keyOf(c)], end.session_id)
              this._ingestEnd(c, end)
            },
            onError: (e) => { this.error = e.detail || 'LLM 调用失败' }
          })
        } else {
          await streamPost(`/api/agent/sessions/${c.sid}/stream`, body, {
            signal: this.abortCtl.signal,
            onStep: (s) => this._ingestStep(c, s),
            onEnd: (end) => this._ingestEnd(c, end),
            onError: (e) => { this.error = e.detail || 'LLM 调用失败' }
          })
        }
        if (c.reportAvailable) this.loadCandidates(this._keyOf(c))
      } catch (e) {
        if (e.name === 'AbortError') return     // 手动停止：UI 已恢复，静默收场
        if (e.status === 404 && c.sid && !retried) {
          // 服务端会话已消失（重启/过期）：槽复位；文本消息作为新会话无缝重发一次
          // （点选/跳过等结构化答复换到新会话无意义——清槽 + 友好提示重新开始）
          const key = this._keyOf(c)
          this[key] = _blank()
          localStorage.removeItem(LS_KEY[key])
          if (body.text) return await this._stream(body, true)
          this.error = '会话已在服务端过期（服务重启）——请重新开启对话'
          return
        }
        if (e.status === 503) { this.conn = 'unconfigured'; this.error = e.message }
        else { this.conn = 'down'; this.error = e.message || '网络错误' }
      } finally {
        this.streaming = false
        this.streamingSlot = null
        this.abortCtl = null
      }
    },

    async stop () {                             // 停止按钮（T-F4 定案⑦）：前端立即断流恢复，
      if (!this.streaming) return               // 后端步骤间隙收轮（在飞 LLM 调用返回后生效）
      const sid = this[this.streamingSlot]?.sid // 首轮流经 session.start 已拿到 sid，也可停
      this.streaming = false                    // UI 立即回等待态（输入框草稿保留）
      this.streamingSlot = null
      if (this.abortCtl) { this.abortCtl.abort(); this.abortCtl = null }
      if (sid) {
        try { await api(`/api/agent/sessions/${sid}/cancel`, { method: 'POST' }) } catch { /* 已结束则幂等 */ }
      }
    },

    async restore () {
      const old = localStorage.getItem(LS_OLD)
      if (old && !localStorage.getItem(LS_KEY.buy_checkup)) {
        localStorage.setItem(LS_KEY.buy_checkup, old)   // 单槽会话迁移到购房体检槽，不丢
      }
      localStorage.removeItem(LS_OLD)
      for (const [k, slot] of Object.entries(LS_LEGACY)) {   // 双槽时代 key → 购房侧
        const v = localStorage.getItem(k)
        if (v && !localStorage.getItem(LS_KEY[slot])) localStorage.setItem(LS_KEY[slot], v)
        localStorage.removeItem(k)
      }
      await Promise.all(SLOTS.map((m) => this._restoreOne(m)))
    },

    async _restoreOne (m) {
      const sid = localStorage.getItem(LS_KEY[m])
      if (!sid) return
      try {
        const t = await api(`/api/agent/sessions/${sid}/trajectory`)
        const c = this[m]
        c.sid = sid
        c.steps = t.trajectory
        c.finished = t.finished
        c.reportAvailable = t.report_available
        if (t.report_available) { this._noteReport(m); await this.loadCandidates(m) }
        // 恢复挂起态：挂起中的提问必是轨迹**末步**（ask_human 挂起即收轮，答复轮以
        // user.echo 开头）——历史已答提问不再被误激活成弹窗（T-F5 用户反馈修复）
        const last = t.trajectory[t.trajectory.length - 1]
        c.ask = last && last.type === 'option.request'
          ? { ask_id: last.ask_id, kind: last.kind, prompt: last.prompt,
              options: last.options, input_hint: last.input_hint, multi: !!last.multi }
          : null
      } catch {
        this[m] = _blank()
        localStorage.removeItem(LS_KEY[m])
      }
    },

    async loadReport () {
      const c = this.reportSlot
      return c.sid ? api(`/api/agent/sessions/${c.sid}/report`) : null
    },

    async loadCandidates (m = `${this.deal}_${this.mode}`) {
      const c = this[m]
      if (!c.sid) return
      try {
        const r = await api(`/api/agent/sessions/${c.sid}/candidates`)
        c.candidates = r.candidates || []
      } catch { c.candidates = [] }
    }
  }
})
