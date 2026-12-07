<script setup>
// #/logs：观测日志查看（kind 过滤 + 刷新；对应 GET /api/logs）。
import { onMounted, ref } from 'vue'
import SvgIcon from '../components/SvgIcon.vue'
import { api } from '../api'

const KINDS = ['全部', 'session.create', 'msg.in', 'agent.event', 'llm.call', 'db.query',
               'guard.trip', 'report.ready', 'http.request']
const kind = ref('全部')
const records = ref([])

async function load () {
  const q = kind.value === '全部' ? '' : `?kind=${kind.value}&limit=300`
  records.value = (await api(`/api/logs${q}`)).records.slice().reverse()
}
onMounted(load)
</script>

<template>
  <main class="page stack">
    <div class="card stack">
      <div class="spread">
        <b>交互日志</b>
        <button class="btn ghost" style="padding:6px 11px;font-size:13px" @click="load">
          <svg-icon name="refresh" /> 刷新
        </button>
      </div>
      <div class="row" style="flex-wrap:wrap;gap:6px">
        <button v-for="k in KINDS" :key="k" class="chip"
                :class="kind === k ? 'a' : 'gap'" style="border:none;cursor:pointer"
                @click="kind = k; load()">
          {{ k }}
        </button>
      </div>
    </div>

    <div class="card stack" style="font-size:12px">
      <div v-for="(r, i) in records" :key="i" class="kv">
        <span style="display:flex;gap:8px;min-width:0">
          <span class="faint">{{ r.ts.slice(11, 19) }}</span>
          <b :style="{ color: r.level === 'warn' ? 'var(--amber)' : 'var(--sub)' }">{{ r.kind }}</b>
          <span v-if="r.text" class="muted" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:190px">{{ r.text }}</span>
        </span>
        <span class="faint">{{ r.sid ? r.sid.slice(0, 6) : '' }}</span>
      </div>
      <div v-if="!records.length" class="faint">暂无记录。</div>
    </div>
  </main>
</template>
