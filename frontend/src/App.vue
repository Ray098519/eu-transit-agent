<script setup lang="ts">
import { ref } from 'vue'
import RouteMap from './RouteMap.vue'
import type { ChatResponse, Route } from './types'

const input = ref('明天从柏林到布拉格')
const messages = ref<{ who: 'user' | 'bot'; text: string; steps?: string[] }[]>([])
const routes = ref<Route[]>([])
const selected = ref<Route | null>(null)
const previous = ref<ChatResponse['query'] | null>(null)
const demo = ref(false)
const loading = ref(false)

const names: Record<string, string> = { rail: '火车', bus: '大巴', plane: '飞机', ferry: '轮渡', walk: '步行', subway: '地铁', tram: '电车', funicular: '缆车', aerial_lift: '索道', other: '其他' }
// 接口返回带时区的时间，这里统一按中欧时间显示
const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Berlin' })

async function send() {
  const text = input.value.trim()
  if (!text || loading.value) return
  messages.value.push({ who: 'user', text })
  input.value = ''
  loading.value = true
  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, previous: previous.value }),
    })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data: ChatResponse = await res.json()
    messages.value.push({ who: 'bot', text: data.reply, steps: data.steps })
    previous.value = data.query
    routes.value = data.routes
    selected.value = data.routes[0] ?? null
    demo.value = data.demo_data
  } catch (e) {
    messages.value.push({ who: 'bot', text: `请求失败，请确认后端已启动。（${e}）` })
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main>
    <section class="panel">
      <h1>欧洲跨境公共交通规划</h1>
      <p v-if="demo" class="demo">当前为虚构的示例数据，不是真实班次。</p>
      <div v-for="(m, i) in messages" :key="i" :class="['msg', m.who]">
        <ol v-if="m.steps?.length" class="steps"><li v-for="(s, j) in m.steps" :key="j">{{ s }}</li></ol>
        {{ m.text }}
      </div>
      <button v-for="(r, i) in routes" :key="i" :class="['card', { active: r === selected }]" @click="selected = r">
        <strong>{{ clock(r.departure) }} – {{ clock(r.arrival) }}</strong>
        <span>{{ Math.floor(r.duration_minutes / 60) }} 小时 {{ r.duration_minutes % 60 }} 分 · 换乘 {{ r.transfers }} 次</span>
        <span v-for="(l, j) in r.legs" :key="j" class="leg">
          {{ names[l.mode] ?? l.mode }} {{ l.line }}：{{ l.from_name }} → {{ l.to_name }}
        </span>
      </button>
      <form @submit.prevent="send">
        <input v-model="input" maxlength="500" placeholder="例如：不坐飞机，少换乘" aria-label="出行需求" />
        <button :disabled="loading">{{ loading ? '查询中' : '发送' }}</button>
      </form>
    </section>
    <RouteMap :route="selected" />
  </main>
</template>

<style>
body { margin: 0; font-family: system-ui, "Microsoft YaHei", sans-serif; color: #222; }
main { display: flex; height: 100vh; }
.panel { width: 380px; box-sizing: border-box; padding: 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
.panel h1 { font-size: 18px; margin: 0; }
.panel p { margin: 0; }
.demo { background: #fff3cd; padding: 6px 10px; border-radius: 6px; font-size: 13px; }
.msg { padding: 8px 10px; border-radius: 8px; background: #f1f1f1; }
.steps { margin: 0 0 6px; padding-left: 18px; font-size: 12px; color: #666; }
.msg.user { align-self: flex-end; background: #dceeff; }
.card { display: flex; flex-direction: column; gap: 4px; text-align: left; font: inherit; padding: 10px; border: 1px solid #ccc; border-radius: 8px; background: #fff; cursor: pointer; }
.card.active { border-color: #1565c0; box-shadow: 0 0 0 1px #1565c0; }
.leg { font-size: 13px; color: #555; }
form { display: flex; gap: 8px; margin-top: auto; }
input { flex: 1; font: inherit; padding: 8px; }
.map { flex: 1; min-height: 300px; }
@media (max-width: 700px) { main { flex-direction: column; height: auto; } .panel { width: 100%; } .map { height: 60vh; flex: none; } }
</style>
