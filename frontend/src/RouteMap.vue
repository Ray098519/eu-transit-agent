<script setup lang="ts">
import L from 'leaflet'
import { onMounted, ref, watch } from 'vue'
import type { Route } from './types'

const props = defineProps<{ route: Route | null }>()
const el = ref<HTMLElement>()
let map: L.Map
let layer: L.LayerGroup

const colors: Record<string, string> = { rail: '#c0392b', bus: '#1f7a4d', plane: '#6c3fb5', ferry: '#1565c0' }

function draw() {
  layer.clearLayers()
  if (!props.route) return
  const all: [number, number][] = []
  for (const leg of props.route.legs) {
    L.polyline(leg.path, { color: colors[leg.mode] ?? '#555', weight: 5 }).addTo(layer)
    for (const point of [leg.path[0], leg.path[leg.path.length - 1]])
      L.circleMarker(point, { radius: 6, color: '#222', fillColor: '#fff', fillOpacity: 1 }).addTo(layer)
    all.push(...leg.path)
  }
  map.fitBounds(L.latLngBounds(all), { padding: [40, 40] })
}

onMounted(() => {
  map = L.map(el.value!).setView([50.5, 12], 5)
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · <a href="https://transitous.org/sources/">Transitous sources</a>',
  }).addTo(map)
  layer = L.layerGroup().addTo(map)
  draw()
})
watch(() => props.route, draw)
</script>

<template><div ref="el" class="map" /></template>
