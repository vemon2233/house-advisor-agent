// API 与 SSE 消费层：同步 fetch + 流式 streamPost（fetch POST + ReadableStream 解析 SSE 帧）。
// SSE 契约（V2-T02）：event 名 = 轨迹 type；轮末 turn.end 携带 state/ask/finished。

async function api (path, opts = {}) {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts
  })
  if (!r.ok) {
    let detail = `HTTP ${r.status}`
    try { detail = (await r.json()).detail || detail } catch { /* 非 JSON 错误体 */ }
    const err = new Error(detail)
    err.status = r.status
    throw err
  }
  return r.json()
}

/** 流式执行一轮：逐步回调 onStep(step)，轮末回调 onEnd(payload)。
 *  agent.error 事件回调 onError；网络层失败 reject。signal（T-F4）：AbortController
 *  信号——停止按钮立即断流（fetch 与读取都会以 AbortError 拒绝）。 */
async function streamPost (path, body, { onStep, onEnd, onError, signal } = {}) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal
  })
  if (!r.ok || !r.body) {                       // 非 2xx：读 JSON detail（未配置态 503 等）
    let detail = `HTTP ${r.status}`
    try { detail = (await r.json()).detail || detail } catch { /* ignore */ }
    throw Object.assign(new Error(detail), { status: r.status })
  }
  const reader = r.body.getReader()
  const dec = new TextDecoder('utf-8')
  let buf = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let idx
    while ((idx = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, idx)
      buf = buf.slice(idx + 2)
      let ev = null
      let data = null
      for (const line of block.split('\n')) {
        if (line.startsWith('event: ')) ev = line.slice(7)
        else if (line.startsWith('data: ')) data = line.slice(6)
      }
      if (!ev || data === null) continue
      const payload = JSON.parse(data)
      if (ev === 'turn.end') onEnd && onEnd(payload)
      else if (ev === 'agent.error') onError && onError(payload)
      else onStep && onStep(payload)
    }
  }
}

export { api, streamPost }
