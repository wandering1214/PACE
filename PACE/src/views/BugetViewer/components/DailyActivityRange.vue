<script setup>
import { ref, computed, inject, watch, onMounted, nextTick } from 'vue'
import { POI_TYPE_GROUPS, getDefaultPoiActivityTime } from '../composables/poiTypeOptions.js'
import DailyActivitySchedulePanel from './DailyActivitySchedulePanel.vue'

/** 想去的 POI 类型最多可选数量 */
const MAX_POI_TYPE_PREFERENCES = 3

const t = inject('t', (key) => key)
const selectedCity = inject('selectedCity', ref('南京'))
const schedule = inject('dailyActivitySchedule', null)

if (!schedule) {
  throw new Error('DailyActivityRange requires dailyActivitySchedule')
}

const {
  activities,
  activitiesConfirmed,
  commuteLegs,
  timeStringToMinutes,
  getActivityName,
  buildSortedCommuteModes,
  cancelMapPick
} = schedule

const emit = defineEmits([
  'update-activity-range-markers',
  'update-activity-range-polygons',
  'update-activity-range-pois',
  'update-text-summary',
  'accessibility-result-ready',
  'toggle-accessible-pois',
  'pan-to-location',
  'enable-daily-range-pick',
  'disable-daily-range-pick'
])

const schedulePanelRef = ref(null)

const poiTypeGroups = POI_TYPE_GROUPS
const selectedPoiTypes = ref([])
/** 各 POI 子类用户设定的活动时间（分钟） */
const poiActivityTimes = ref({})
const poiVisitWindows = ref({})
const allowTransitTransfers = ref(false)
/** 选择 POI 子类时的活动时间输入弹窗 */
const pendingPoiTimePrompt = ref(null)
const poiTypeGroupExpanded = ref(
  Object.fromEntries(poiTypeGroups.map((g) => [g.key, true]))
)

function togglePoiTypeGroup(groupKey) {
  poiTypeGroupExpanded.value[groupKey] = !poiTypeGroupExpanded.value[groupKey]
}

function selectedCountInGroup(group) {
  return group.options.filter((opt) => selectedPoiTypes.value.includes(opt.id)).length
}

function getPoiActivityTime(typeId) {
  return poiActivityTimes.value[typeId] ?? getDefaultPoiActivityTime(typeId)
}

function openPoiTimePrompt(typeId, labelKey, { editing = false } = {}) {
  pendingPoiTimePrompt.value = {
    typeId,
    labelKey,
    editing,
    opening: poiVisitWindows.value[typeId]?.[0] ?? '',
    closing: poiVisitWindows.value[typeId]?.[1] ?? '',
    inputMinutes: getPoiActivityTime(typeId)
  }
}

function isPoiTypeAtLimit() {
  return selectedPoiTypes.value.length >= MAX_POI_TYPE_PREFERENCES
}

function onPoiTypeCheckboxChange(typeId, labelKey, checked, event) {
  if (checked) {
    event.target.checked = false
    if (
      !selectedPoiTypes.value.includes(typeId) &&
      selectedPoiTypes.value.length >= MAX_POI_TYPE_PREFERENCES
    ) {
      alert(t('maxPoiTypePreferencesReached', { max: MAX_POI_TYPE_PREFERENCES }))
      return
    }
    openPoiTimePrompt(typeId, labelKey)
    return
  }
  selectedPoiTypes.value = selectedPoiTypes.value.filter((id) => id !== typeId)
  const next = { ...poiActivityTimes.value }
  delete next[typeId]
  poiActivityTimes.value = next
  delete poiVisitWindows.value[typeId]
}

function confirmPoiTimePrompt() {
  const prompt = pendingPoiTimePrompt.value
  if (!prompt) return
  const minutes = Number(prompt.inputMinutes)
  if (prompt.inputMinutes === '' || !Number.isFinite(minutes) || minutes < 0) {
    alert(t('invalidPoiActivityTime'))
    return
  }
  if (!!prompt.opening !== !!prompt.closing || (prompt.opening && prompt.opening === prompt.closing)) {
    alert(t('invalidVisitWindow'))
    return
  }
  if (!selectedPoiTypes.value.includes(prompt.typeId)) {
    if (selectedPoiTypes.value.length >= MAX_POI_TYPE_PREFERENCES) {
      alert(t('maxPoiTypePreferencesReached', { max: MAX_POI_TYPE_PREFERENCES }))
      return
    }
    selectedPoiTypes.value = [...selectedPoiTypes.value, prompt.typeId]
  }
  poiActivityTimes.value = {
    ...poiActivityTimes.value,
    [prompt.typeId]: minutes
  }
  if (prompt.opening) poiVisitWindows.value[prompt.typeId] = [prompt.opening, prompt.closing]
  else delete poiVisitWindows.value[prompt.typeId]
  pendingPoiTimePrompt.value = null
}

function cancelPoiTimePrompt() {
  pendingPoiTimePrompt.value = null
}

const loading = ref(false)
const error = ref('')
const results = ref(null)
const typeLabels = Object.fromEntries(poiTypeGroups.flatMap(group =>
  group.options.map(option => [option.id, option.labelKey])
))
const routeSources = {
  ppa_supernetwork: 'ppaNetworkRoute',
  tianditu: 'tdtRoute', amap: 'amapRoute', local_network: 'localTransit',
  tianditu_walk_fallback: 'tdtWalk', amap_walk_fallback: 'amapWalk',
  travel_recommendation: 'networkRoute', travel_recommendation_walk_fallback: 'walkFallback'
}

const textSummary = computed(() => {
  const data = results.value
  if (!data) return ''
  if (!data.success) return t.text(data.message)
  if (data.route_only) return t('routeOnly')
  const markers = data.activity_markers || []
  const lines = [t('scheduleIntro')]
  markers.forEach((marker, i) => {
    const time = schedule.minutesToTimeString
    lines.push(`${time(marker.start_time)}–${time(marker.end_time)} ${t.place(marker.name)}`)
    if (i + 1 < markers.length) {
      lines.push(`→ ${t.mode(data.commute_modes[i] || 'walk')} → ${t.place(markers[i + 1].name)}`)
    }
  })
  const counts = Object.entries(data.total_by_category || {}).filter(([, count]) => count > 0)
  lines.push(t(counts.length ? 'scheduleReach' : 'scheduleNoPois'))
  for (const [type, count] of counts) {
    lines.push(t('countPlaces', { count, type: t(typeLabels[type] || type) }))
  }
  return lines.join('\n')
})
watch(textSummary, value => emit('update-text-summary', value))

function gapTimes(g) {
  if (g.commute_time_min == null) return t('gapNoRouteTime', {
    gap: Math.round(g.gap_minutes || 0), stay: Math.round(g.stay_time_min ?? 5)
  })
  return t('gapBreakdown', {
    gap: Math.round(g.gap_minutes || 0), commute: Math.round(g.commute_time_min || 0),
    stay: Math.round(g.stay_time_min ?? 5), slack: Math.round(g.elastic_time_min || 0)
  })
}
/** 各活动空间图层可见性：{ [activity_space_index]: { space, pois } } */
const spaceVisibility = ref({})

function initSpaceVisibility(data) {
  const vis = {}
  for (const g of data?.gap_details || []) {
    if (g.has_activity_space && g.activity_space_index != null) {
      vis[g.activity_space_index] = { space: true, pois: false }
    }
  }
  spaceVisibility.value = vis
}

function isGapSpaceVisible(index) {
  return !!spaceVisibility.value[index]?.space
}

function isGapPoisVisible(index) {
  return !!spaceVisibility.value[index]?.pois
}

function getGapPoiCount(index) {
  const data = results.value
  if (!data || index == null) return 0
  return (data.poi_markers || []).filter(p => p.activity_space_index === index).length
}

function buildFilteredActivitySpace(data, indices) {
  if (!data?.activity_space) return null
  const full = data.activity_space
  const allSpaces = full.spaces || []
  const idxSet = new Set(indices)
  const spaces = allSpaces.filter((s) => {
    if (s.route_only) return true
    return idxSet.has(s.activity_space_index)
  })
  if (!spaces.length) {
    // 仅有路线、无可切换活动空间时，仍返回全部 route_only
    const routeOnly = allSpaces.filter((s) => s.route_only)
    if (!routeOnly.length) return null
    return {
      method: full.method,
      cluster_count: 0,
      spaces: routeOnly,
      input_points: full.input_points || [],
      input_points_with_type: full.input_points_with_type || [],
    }
  }

  const inputPoints = []
  const inputPointsWithType = []
  spaces.forEach((space) => {
    ;(space.input_points || []).forEach((pt, i) => {
      inputPoints.push(pt)
      const typed = space.input_points_with_type?.[i]
      if (typed) inputPointsWithType.push(typed)
    })
  })

  const realSpaces = spaces.filter((s) => !s.route_only)
  return {
    method: full.method,
    cluster_count: realSpaces.length,
    spaces,
    input_points: inputPoints.length ? inputPoints : (full.input_points || []),
    input_points_with_type: inputPointsWithType.length
      ? inputPointsWithType
      : (full.input_points_with_type || []),
    polygon: realSpaces.length === 1 ? realSpaces[0].polygon : undefined,
    geometry: realSpaces.length === 1 ? realSpaces[0].geometry : undefined,
    commute_route: spaces.length === 1 ? spaces[0].commute_route : undefined,
  }
}

function syncMapLayers() {
  const data = results.value
  if (!data?.success) return

  const spaceIndices = Object.entries(spaceVisibility.value)
    .filter(([, v]) => v.space)
    .map(([idx]) => Number(idx))
  const poiIndices = Object.entries(spaceVisibility.value)
    .filter(([, v]) => v.pois)
    .map(([idx]) => Number(idx))


  emit('accessibility-result-ready', {
    activity_space: buildFilteredActivitySpace(data, spaceIndices),
    accessible_pois: [],
    show_accessible_pois: false,
  })
  emit('toggle-accessible-pois', false)

  // 可达 POI 仅展示「想去的 POI 类型」勾选的子类（poi_markers），不使用大类图层
  const visiblePoiMarkers = (data.poi_markers || []).filter(
    p => poiIndices.includes(p.activity_space_index)
  )
  emit('update-activity-range-pois', visiblePoiMarkers)
}

function toggleGapSpace(index) {
  if (!spaceVisibility.value[index]) return
  spaceVisibility.value[index].space = !spaceVisibility.value[index].space
  syncMapLayers()
}

function toggleGapPois(index) {
  if (!spaceVisibility.value[index]) return
  spaceVisibility.value[index].pois = !spaceVisibility.value[index].pois
  syncMapLayers()
}

const canCalculate = computed(() => {
  if (activities.value.length < 2) return false
  if (selectedPoiTypes.value.length === 0) return false
  return activities.value.every((a) => a.lat != null && a.lng != null)
})

/** TEMP demo: 信令用户 0032，截图后删除 */
function applySignalingDemo0032() {
  const home = { lat: 32.05023, lng: 118.81451, display_name: '用户0032 居住地' }
  const work = { lat: 31.994232, lng: 118.715482, display_name: '用户0032 工作地' }
  schedule.selectHomeLocation(home)
  activities.value = [
    {
      id: 1,
      name: '家',
      demoName: true,
      selectedPlace: home,
      activityType: '',
      searchQuery: home.display_name,
      searchResults: [],
      searching: false,
      searchError: '',
      lat: home.lat,
      lng: home.lng,
      locationMethod: 'search',
      startTime: '08:00',
      endTime: '08:30'
    },
    {
      id: 2,
      name: '工作',
      demoName: true,
      selectedPlace: work,
      activityType: '',
      searchQuery: work.display_name,
      searchResults: [],
      searching: false,
      searchError: '',
      lat: work.lat,
      lng: work.lng,
      locationMethod: 'search',
      startTime: '13:20',
      endTime: '20:30'
    }
  ]
  commuteLegs.value = [{ fromId: 1, toId: 2, mode: 'metro' }]
  activitiesConfirmed.value = true
  selectedPoiTypes.value = ['shopping_mall', 'supermarket', 'park']
  poiActivityTimes.value = { shopping_mall: 30, supermarket: 20, park: 30 }
  emit('update-activity-range-markers', [
    { lat: home.lat, lng: home.lng, label: '家', kind: 'activity' },
    { lat: work.lat, lng: work.lng, label: '工作', kind: 'activity' }
  ])
  emit('pan-to-location', { lat: (home.lat + work.lat) / 2, lng: (home.lng + work.lng) / 2, zoom: 12 })
  nextTick(() => {
    if (canCalculate.value) calculateRange()
  })
}

onMounted(() => {
  try {
    if (new URLSearchParams(window.location.search).get('demo') === '0032') {
      applySignalingDemo0032()
    }
  } catch (_) {}
})

function onScheduleConfirmed({ markers }) {
  emit('update-activity-range-markers', markers)
  emit('update-activity-range-polygons', [])
  emit('update-activity-range-pois', [])
}

function applyMapPick({ lat, lng }) {
  const result = schedule.applyMapPick({ lat, lng })
  if (result) {
    emit('pan-to-location', { lat: result.lat, lng: result.lng, zoom: 14 })
    emit('disable-daily-range-pick')
    return true
  }
  return false
}

function isGapCommuteInsufficient(data) {
  if (!data || data.success) return false
  const gaps = data.gap_details
  if (Array.isArray(gaps) && gaps.some(g => ['no_elastic_time', 'empty_network_ppa'].includes(g.method))) return true
  const msg = String(data.message || '')
  return msg.includes('空档时间不足以完成通勤') || msg.includes('无剩余弹性时间')
}

function buildGapInsufficientAlertMessage(data) {
  const lines = [t.text(data.message) || t('gapCommuteInsufficientTitle')]
  const gaps = data.gap_details || []
  if (gaps.length) {
    lines.push('')
    gaps.forEach(g => {
      if (g.message) {
        lines.push(`• ${t.place(g.from)} → ${t.place(g.to)}: ${t.text(g.message)}`)
        return
      }
      lines.push(`• ${t.place(g.from)} → ${t.place(g.to)}: ${t('gapCommuteInsufficientLine', {
        gap: Math.round(g.gap_minutes || 0),
        commute: Math.round(g.commute_time_min || 0),
        stay: Math.round(g.stay_time_min ?? 5)
      })}`)
    })
  }
  lines.push('')
  lines.push(t('gapCommuteInsufficientHint'))
  return lines.join('\n')
}

async function calculateRange() {
  if (!canCalculate.value) return
  loading.value = true
  error.value = ''
  try {
    const payload = {
      activities: activities.value.map((a, index) => ({
        name: getActivityName(a, index),
        lat: a.lat,
        lng: a.lng,
        start_time: timeStringToMinutes(a.startTime),
        end_time: timeStringToMinutes(a.endTime)
      })),
      commute_modes: buildSortedCommuteModes(),
      allow_transit_transfers: allowTransitTransfers.value,
      poi_visit_windows: Object.fromEntries(Object.entries(poiVisitWindows.value)
        .map(([id, times]) => [id, times.map(time => timeStringToMinutes(time))])),
      selected_poi_types: [...selectedPoiTypes.value],
      poi_activity_times: Object.fromEntries(
        selectedPoiTypes.value.map((id) => [id, getPoiActivityTime(id)])
      ),
      city: selectedCity.value || '南京'
    }
    const res = await fetch('http://127.0.0.1:5000/api/daily_activity_range', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
    const data = await res.json()
    data.commute_modes ??= payload.commute_modes
    if (!data.success) {
      error.value = data.message || t('calcFailed')
      clearAccessibilityLayers()
      if (isGapCommuteInsufficient(data)) {
        results.value = data
        alert(buildGapInsufficientAlertMessage(data))
      } else {
        results.value = null
        alert(t.text(error.value))
      }
      return
    }
    results.value = data
    initSpaceVisibility(data)

    emit('update-activity-range-markers', data.activity_markers || [])
    emit('update-activity-range-polygons', [])

    syncMapLayers()

    // 定位到第一个活动
    const first = data.activity_markers?.[0]
    if (first) {
      emit('pan-to-location', { lat: first.lat, lng: first.lng, zoom: 13 })
    }
  } catch (e) {
    error.value = '网络请求失败: ' + (e.message || '')
  } finally {
    loading.value = false
  }
}

function clearAccessibilityLayers() {
  spaceVisibility.value = {}
  emit('accessibility-result-ready', {
    activity_space: null,
    accessible_pois: [],
    show_accessible_pois: false,
  })
  emit('toggle-accessible-pois', false)
}

function clearResults() {
  results.value = null
  spaceVisibility.value = {}
  emit('update-activity-range-polygons', [])
  emit('update-activity-range-pois', [])
  emit('update-text-summary', '')
  clearAccessibilityLayers()
  if (!activitiesConfirmed.value) {
    emit('update-activity-range-markers', [])
  }
}

watch(activities, () => {
  if (results.value) clearResults()
}, { deep: true })
watch(commuteLegs, () => { if (results.value) clearResults() }, { deep: true })
watch(selectedPoiTypes, () => { if (results.value) clearResults() }, { deep: true })
watch(poiActivityTimes, () => { if (results.value) clearResults() }, { deep: true })
watch([poiVisitWindows, allowTransitTransfers], () => { if (results.value) clearResults() }, { deep: true })
watch(activitiesConfirmed, (confirmed) => {
  if (!confirmed && !results.value) {
    emit('update-activity-range-markers', [])
    emit('update-activity-range-polygons', [])
    emit('update-activity-range-pois', [])
  }
})

function resetOnMapRefresh() {
  loading.value = false
  error.value = ''
  clearResults()
  selectedPoiTypes.value = []
  poiActivityTimes.value = {}
  poiVisitWindows.value = {}
  allowTransitTransfers.value = false
  pendingPoiTimePrompt.value = null
  poiTypeGroupExpanded.value = Object.fromEntries(poiTypeGroups.map((g) => [g.key, true]))
  emit('update-activity-range-markers', [])
  emit('update-activity-range-polygons', [])
  emit('update-activity-range-pois', [])
  emit('update-text-summary', '')
  schedulePanelRef.value?.cancelMapPick?.()
}

defineExpose({
  applyMapPick,
  resetOnMapRefresh,
  cancelMapPick: () => {
    cancelMapPick()
    emit('disable-daily-range-pick')
  }
})
</script>

<template>
  <div class="daily-activity-range">
    <p class="input-hint">{{ t('todayWhereCanGo') }}</p>

    <!-- 活动列表（与活动出行方案同步） -->
    <div class="section">
      <DailyActivitySchedulePanel
        ref="schedulePanelRef"
        @pan-to-location="emit('pan-to-location', $event)"
        @enable-map-pick="emit('enable-daily-range-pick', $event)"
        @disable-map-pick="emit('disable-daily-range-pick')"
        @confirmed="onScheduleConfirmed"
      />
    </div>

    <!-- 想去的 POI 类型 -->
    <div class="section">
      <div class="sub-section">
        <h3>{{ t('poiTypePreferences') }}</h3>
        <p class="input-hint">{{ t('poiTypePreferencesHint') }}</p>
        <label v-if="commuteLegs.some(leg => ['bus', 'metro', 'subway', 'car', 'drive'].includes(leg.mode))">
          <input type="checkbox" v-model="allowTransitTransfers" /> {{ t('ppaTransfers') }}
        </label>
        <p class="input-hint">{{ t('maxPoiTypePreferencesHint', { max: MAX_POI_TYPE_PREFERENCES }) }}</p>
        <p v-if="selectedPoiTypes.length > 1" class="input-hint dar-poi-stay-hint">
          {{ t('poiActivityTimeMinHint') }}
        </p>
        <div class="dar-poi-type-groups">
          <div
            v-for="group in poiTypeGroups"
            :key="group.key"
            class="collapsible-section dar-poi-type-group"
          >
            <div class="collapsible-header" @click="togglePoiTypeGroup(group.key)">
              <span class="dar-poi-type-group-label">
                {{ t(group.labelKey) }}
                <span
                  v-if="selectedCountInGroup(group) > 0"
                  class="dar-poi-type-selected-count"
                >
                  {{ selectedCountInGroup(group) }}
                </span>
              </span>
              <span class="collapse-icon">{{ poiTypeGroupExpanded[group.key] ? '▼' : '▶' }}</span>
            </div>
            <div v-show="poiTypeGroupExpanded[group.key]" class="collapsible-content">
              <div class="dar-poi-type-checkboxes">
                <label
                  v-for="opt in group.options"
                  :key="opt.id"
                  class="dar-poi-type-option"
                  :class="{ disabled: isPoiTypeAtLimit() && !selectedPoiTypes.includes(opt.id) }"
                  @click.stop
                >
                  <input
                    type="checkbox"
                    :checked="selectedPoiTypes.includes(opt.id)"
                    :disabled="isPoiTypeAtLimit() && !selectedPoiTypes.includes(opt.id)"
                    @change="onPoiTypeCheckboxChange(opt.id, opt.labelKey, $event.target.checked, $event)"
                  />
                  <span>{{ t(opt.labelKey) }}</span>
                  <button
                    v-if="selectedPoiTypes.includes(opt.id)"
                    type="button"
                    class="dar-poi-time-badge"
                    @click.stop="openPoiTimePrompt(opt.id, opt.labelKey, { editing: true })"
                  >
                    {{ t('poiActivityTimeBadge', { minutes: getPoiActivityTime(opt.id) }) }}
                    <span v-if="poiVisitWindows[opt.id]"> · {{ poiVisitWindows[opt.id].join('–') }}</span>
                  </button>
                </label>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <button
      type="button"
      class="calculate-btn"
      :disabled="!canCalculate || loading"
      @click="calculateRange"
    >
      {{ loading ? t('calculatingDailyRange') : t('calculateDailyRange') }}
    </button>

    <p v-if="error" class="pa-form-error">{{ t.text(error) }}</p>

    <!-- POI 子类活动时间输入 -->
    <div
      v-if="pendingPoiTimePrompt"
      class="commute-dialog-overlay"
      @click.self="cancelPoiTimePrompt"
    >
      <div class="commute-dialog">
        <h3>{{ t('poiActivityTimePromptTitle', { name: t(pendingPoiTimePrompt.labelKey) }) }}</h3>
        <p class="input-hint">{{ t('poiActivityTimePromptHint') }}</p>
        <div class="dar-poi-time-input-row">
          <input
            v-model.number="pendingPoiTimePrompt.inputMinutes"
            type="number"
            min="0"
            step="1"
            class="dar-poi-time-input"
          />
          <span>{{ t('minutesUnit') }}</span>
        </div>
        <p class="input-hint">{{ t('visitWindowHint') }}</p>
        <label>{{ t('visitFrom') }} <input type="time" v-model="pendingPoiTimePrompt.opening" /></label>
        <label>{{ t('visitUntil') }} <input type="time" v-model="pendingPoiTimePrompt.closing" /></label>
        <div class="dialog-buttons">
          <button type="button" class="dialog-btn cancel" @click="cancelPoiTimePrompt">
            {{ t('cancel') }}
          </button>
          <button type="button" class="dialog-btn confirm" @click="confirmPoiTimePrompt">
            {{ t('confirm') }}
          </button>
        </div>
      </div>
    </div>

    <!-- 空档不足失败详情 -->
    <div v-if="results && !results.success && results.gap_details?.length" class="section">
      <div class="sub-section">
        <h3>{{ t('dailyRangeResults') }}</h3>
        <div class="message-box error dar-summary">{{ textSummary }}</div>
        <div class="dar-gap-list">
          <div
            v-for="(g, i) in results.gap_details"
            :key="i"
            class="dar-gap-item dar-gap-item--invalid"
          >
            <span class="dar-gap-label">{{ t.place(g.from) }} → {{ t.place(g.to) }}</span>
            <span>
              {{ gapTimes(g) }}
              <template v-if="g.commute_dist_km != null && g.commute_dist_km > 0">
                | {{ Number(g.commute_dist_km).toFixed(1) }} km
              </template>
            </span>
            <span v-if="g.message" class="dar-gap-note">{{ t.text(g.message) }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 结果 -->
    <div v-if="results && results.success" class="section">
      <div class="sub-section">
        <h3>{{ t('dailyRangeResults') }}</h3>

        <div class="message-box success dar-summary">{{ textSummary }}</div>

        <div v-if="results.overall_score != null" class="dar-overall-score">
          {{ t('overallAccessScore') }}: <strong>{{ Number(results.overall_score).toFixed(2) }}</strong>
        </div>

        <div v-if="results.activity_space_count > 0" class="dar-space-count">
          {{ t('spaceCount', { n: results.activity_space_count }) }}
        </div>

        <div class="dar-gap-list">
          <div
            v-for="(g, i) in results.gap_details"
            :key="i"
            class="dar-gap-item"
            :class="{
              'dar-gap-item--active': g.has_activity_space,
              'dar-gap-item--route-only': !g.has_activity_space && g.has_commute_route
            }"
          >
            <span class="dar-gap-label">
              <template v-if="g.has_activity_space">
                {{ t('spaceNumber', { n: g.activity_space_index }) }}:
              </template>
              <template v-else-if="g.has_commute_route">
                {{ t('commuteRoute') }}:
              </template>
              {{ t.place(g.from) }} → {{ t.place(g.to) }}
              <template v-if="g.travel_mode_label">({{ t.mode(g.travel_mode || g.travel_mode_label) }})</template>
            </span>
            <span>
              {{ gapTimes(g) }}
              <template v-if="g.commute_dist_km != null && g.commute_dist_km > 0">
                | {{ Number(g.commute_dist_km).toFixed(1) }} km
              </template>
              <template v-if="routeSources[g.route_source]"> | {{ t(routeSources[g.route_source]) }}</template>
              <template v-if="g.gap_score != null">
                | {{ t('scoreLabel') }} {{ Number(g.gap_score).toFixed(2) }}
              </template>
            </span>
            <span v-if="g.message" class="dar-gap-note">{{ t.text(g.message) }}</span>
            <div
              v-if="g.has_activity_space && g.activity_space_index != null"
              class="dar-gap-controls"
            >
              <button
                type="button"
                class="dar-layer-btn"
                :class="{ 'dar-layer-btn--active': isGapSpaceVisible(g.activity_space_index) }"
                @click="toggleGapSpace(g.activity_space_index)"
              >
                {{ isGapSpaceVisible(g.activity_space_index) ? t('hideActivitySpace') : t('showActivitySpace') }}
              </button>
              <button
                type="button"
                class="dar-layer-btn dar-layer-btn--poi"
                :class="{ 'dar-layer-btn--active': isGapPoisVisible(g.activity_space_index) }"
                @click="toggleGapPois(g.activity_space_index)"
              >
                {{ isGapPoisVisible(g.activity_space_index) ? t('hideAccessiblePois') : t('showAccessiblePois') }}
                <span v-if="getGapPoiCount(g.activity_space_index) > 0" class="dar-poi-count">
                  ({{ getGapPoiCount(g.activity_space_index) }})
                </span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="less" src="@/assets/css/AccessibilityAnalysis.less"></style>
