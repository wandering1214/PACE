<script setup>
import { ref, computed, inject, watch, onMounted } from 'vue'

const emit = defineEmits([
  'update-recommend-routes',
  'pan-to-location',
  'request-marker-sync',
  'request-cancel-pick'
])

const selectedCity = inject('selectedCity', null)
const dailyActivitySchedule = inject('dailyActivitySchedule', null)
const carbonBudgetResults = inject('carbonBudgetResults', null)
const ensureCarbonBudgetForTravel = inject('ensureCarbonBudgetForTravel', null)
const t = inject('t', (key) => key)

function requestMarkerSync() {
  emit('request-marker-sync')
}

const recommendItineraries = ref([])
const selectedItineraryIndex = ref(0)
const recommendMultiActivity = ref(false)
const recommendActivityError = ref('')
const recommendLoading = ref(false)
const recommendSummary = ref(null)
const activeDetailRowId = ref(null)
const activeDetailPlaceIndex = ref(-1)
const recommendActiveSchemeId = ref('')
const routePreviewStops = ref([])
/** 各方案预览快照（站点顺序与路线预览一致，仅活动坐标因 POI 不同而异） */
const routePreviewOrderByIndex = ref({})
const routeDisplayMode = ref('chain')
const routePreviewManualReorder = ref(false)
const recommendBatchRunning = ref(false)
let chainRouteRequestSeq = 0
let schemeRouteRequestSeq = 0
let syncRoutePreviewTimer = null
let refreshItineraryRoutesTimer = null

const OPTIMIZED_SCHEME_IDS = new Set(['model_low_carbon', 'model_time_shortest'])
const ALL_ITINERARY_SCHEME_IDS = [
  'model_low_carbon',
  'model_time_shortest'
]
const DEFAULT_SCHEME_ID = 'model_low_carbon'

const RECOMMEND_FETCH_TIMEOUT_MS = 480000
const RECOMMEND_SCHEME_TIMEOUT_MS = 180000
const RECOMMEND_TRANSIT_SCHEME_TIMEOUT_MS = 360000
const recommendSchemeLoadingKey = ref('')

const RECOMMEND_CHAIN_LEG_COLORS = ['#409eff', '#67c23a', '#e6a23c', '#f56c6c', '#7533d9', '#909399']
const RECOMMEND_TRANSIT_ACCESS_COLOR = '#909399'

const RECOMMEND_SCHEME_COLORS = {
  model_low_carbon: '#2f9e44',
  model_time_shortest: '#f59f00'
}

const RECOMMEND_TRANSIT_SCHEMES = new Set(['transit_metro', 'transit_bus'])

function itineraryDisplayRoutes(item) {
  return (item?.routes || []).filter((route) => OPTIMIZED_SCHEME_IDS.has(route.scheme_id))
}

let recommendActivityRowId = 0
function createRecommendActivityRow() {
  return {
    id: ++recommendActivityRowId,
    query: '',
    searching: false,
    searchError: '',
    candidates: [],
    selected: null
  }
}

/** 出行推荐内独立的活动类型输入（与初始界面一致） */
const recommendActivityRows = ref([createRecommendActivityRow()])

/** 居住地点：出行推荐出发地，并作为初始碳预算依据 */
const recommendHomeOrigin = computed(() => {
  const home = dailyActivitySchedule?.homeLocation?.value
  if (!home || home.lat == null || home.lng == null) return null
  return {
    lat: home.lat,
    lng: home.lng,
    label: home.searchQuery || t('selectResidenceLocation')
  }
})

const recommendOrigin = computed(() => recommendHomeOrigin.value)

const recommendOriginReady = computed(() => !!recommendHomeOrigin.value)

function activityRowNeedsPlace(row) {
  return !!String(row?.query || '').trim()
}

function activityRowHasSelectedPlace(row) {
  return row?.selected?.lat != null && row?.selected?.lng != null
}

const canRunRecommend = computed(() => {
  if (!recommendOriginReady.value) return false
  const typedRows = recommendActivityRows.value.filter(activityRowNeedsPlace)
  if (typedRows.length > 0 && !typedRows.every(activityRowHasSelectedPlace)) {
    return false
  }

  let locatedCount = typedRows.filter(activityRowHasSelectedPlace).length
  if (dailyActivitySchedule?.scheduleReady?.value) {
    const scheduleLocated = (dailyActivitySchedule.sortedActivities?.value ?? []).filter(
      ({ row }) => row.lat != null && row.lng != null
    ).length
    locatedCount += scheduleLocated
  }
  return locatedCount >= 2
})

const hasRecommendActivityResults = computed(() => recommendItineraries.value.length > 0)

const selectedItinerary = computed(() => {
  const list = recommendItineraries.value
  const idx = selectedItineraryIndex.value
  if (!list.length || idx < 0 || idx >= list.length) return null
  return list[idx]
})

function timeStringToMinutes(value) {
  const [hour, minute] = String(value || '').split(':').map((item) => Number(item))
  if (!Number.isFinite(hour) || !Number.isFinite(minute)) return null
  return hour * 60 + minute
}

function minutesToTimeString(value) {
  const minutes = Math.max(0, Math.round(Number(value) || 0)) % (24 * 60)
  const hour = Math.floor(minutes / 60)
  return `${String(hour).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
}

const recommendSelectedRouteTimeline = computed(() => {
  const route = recommendSelectedRoute.value
  const stops = routePreviewStops.value
  if (!route?.legs?.length || stops.length < 2) return []

  return route.legs.map((leg, index) => {
    const from = stops[index]
    const to = stops[index + 1]
    const departure = timeStringToMinutes(from?.endTime)
    const deadline = timeStringToMinutes(to?.startTime)
    const travelMinutes = Number(leg.time_min)
    if (departure == null || deadline == null || !Number.isFinite(travelMinutes)) {
      return {
        index,
        fromLabel: from?.name || from?.label || leg.from_label,
        toLabel: to?.name || to?.label || leg.to_label,
        travelMinutes: Number.isFinite(travelMinutes) ? travelMinutes : null,
        status: 'unknown'
      }
    }
    const arrival = departure + travelMinutes
    const slack = deadline - arrival
    return {
      index,
      fromLabel: from?.name || from?.label || leg.from_label,
      toLabel: to?.name || to?.label || leg.to_label,
      departure: minutesToTimeString(departure),
      arrival: minutesToTimeString(arrival),
      deadline: minutesToTimeString(deadline),
      travelMinutes,
      slack,
      status: slack >= 0 ? 'feasible' : 'late'
    }
  })
})

const recommendRouteTimelineLateCount = computed(
  () => recommendSelectedRouteTimeline.value.filter((item) => item.status === 'late').length
)

const showRoutePreviewPanel = computed(
  () => recommendOriginReady.value && routePreviewStops.value.length > 0
)

const shouldSyncChainRoute = computed(() => {
  const mappable = routePreviewStops.value.filter(
    (stop) => stop.lat != null && stop.lng != null
  )
  const hasActivity = routePreviewStops.value.some(
    (stop) => stop.type === 'activity' && !stop.pending
  )
  return mappable.length >= 2 && hasActivity
})

const recommendInitialBudgetG = ref(null)
const recommendBudgetLoading = ref(false)

const recommendBaseRemainingG = computed(() => {
  const g = recommendSummary.value?.remaining_budget_g ?? recommendInitialBudgetG.value
  const value = Number(g)
  return Number.isFinite(value) ? value : null
})

const recommendSelectedRoute = computed(() => {
  if (routeDisplayMode.value !== 'scheme' || !recommendActiveSchemeId.value) return null
  const route = selectedItinerary.value?.routes?.find(
    (item) => item.scheme_id === recommendActiveSchemeId.value
  )
  if (!route || route.lazy || !Number.isFinite(Number(route.carbon_g))) return null
  return route
})

const recommendSelectedRouteCarbonG = computed(() => {
  const carbonG = Number(recommendSelectedRoute.value?.carbon_g)
  return Number.isFinite(carbonG) && carbonG >= 0 ? carbonG : null
})

const recommendRemainingAfterSelectionG = computed(() => {
  const baseRemaining = recommendBaseRemainingG.value
  if (baseRemaining == null) return null
  const selectedCarbon = recommendSelectedRouteCarbonG.value
  return Math.max(0, baseRemaining - (selectedCarbon ?? 0))
})

const recommendBudgetExceededG = computed(() => {
  const baseRemaining = recommendBaseRemainingG.value
  const selectedCarbon = recommendSelectedRouteCarbonG.value
  if (baseRemaining == null || selectedCarbon == null) return 0
  return Math.max(0, selectedCarbon - baseRemaining)
})

const recommendRemainingG = computed(() => {
  const g = recommendRemainingAfterSelectionG.value
  if (g == null || !Number.isFinite(g)) return null
  return Math.round(g)
})

const recommendBudgetLoaded = computed(() => {
  const initial = recommendInitialBudgetG.value
  return initial != null && Number.isFinite(initial) && initial > 0
})

const recommendRemainingKg = computed(() => {
  const g = recommendRemainingAfterSelectionG.value
  if (g == null || !Number.isFinite(g)) return null
  return (g / 1000).toFixed(2)
})

const recommendInitialBudgetDisplayG = computed(() => {
  const g = recommendInitialBudgetG.value
  if (g == null || !Number.isFinite(g)) return null
  return Math.round(g)
})

const recommendBudgetGaugePct = computed(() => {
  const initial = recommendInitialBudgetG.value
  const remaining = recommendRemainingAfterSelectionG.value
  if (initial == null || initial <= 0 || remaining == null || !Number.isFinite(remaining)) {
    return 0
  }
  return Math.min(100, Math.max(0, (remaining / initial) * 100))
})

const recommendBudgetGaugeColor = computed(() => {
  const pct = recommendBudgetGaugePct.value
  if (pct > 60) return '#67c23a'
  if (pct > 30) return '#e6a23c'
  return '#f56c6c'
})

function addRecommendActivityRow() {
  recommendActivityRows.value.push(createRecommendActivityRow())
  clearRecommendResultsOnly()
  refreshRoutePreviewFromForm()
}

function clearRecommendResultsOnly() {
  if (!recommendItineraries.value.length) return
  recommendItineraries.value = []
  recommendSummary.value = null
  routePreviewOrderByIndex.value = {}
  emit('update-recommend-routes', [])
}

function getAnchorForActivityRow(rowId) {
  const stopId = `recommend-type-${rowId}`

  // 按当前表单重建预览顺序（不受已有推荐结果影响），再取上一个已定位点
  if (!recommendItineraries.value.length) {
    buildRoutePreviewFromForm({ preserveOrder: true })
  }

  const stops = routePreviewStops.value
  const idx = stops.findIndex((s) => s.id === stopId)

  // 若该行尚未进入预览（无关键词），则以上一预览末尾已定位点为准
  const start = idx >= 0 ? idx - 1 : stops.length - 1
  for (let i = start; i >= 0; i -= 1) {
    const s = stops[i]
    if (s?.type === 'home') continue
    if (s?.lat != null && s?.lng != null) {
      return { lat: s.lat, lng: s.lng, label: s.label || s.name || '' }
    }
  }

  // 路线预览中尚无上一点时，仅用居住点作为搜索中心（不纳入路线）
  return recommendHomeOrigin.value
}

async function searchActivityPlaceCandidates(row) {
  const query = String(row.query || '').trim()
  if (!query) {
    row.searchError = t('enterActivityType')
    return
  }
  const anchor = getAnchorForActivityRow(row.id)
  if (!anchor) {
    row.searchError = t('needPreviousPlaceForSearch')
    return
  }

  row.searching = true
  row.searchError = ''
  row.candidates = []
  row.selected = null
  try {
    const res = await fetch('http://127.0.0.1:5000/api/travel_activity_poi_candidates', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        lat: anchor.lat,
        lng: anchor.lng,
        query,
        city: selectedCity?.value || '南京',
        limit: 5
      })
    })
    const json = await res.json().catch(() => ({}))
    if (!json.success) {
      row.searchError = json.message || t('noMatchingPlaces')
      return
    }
    row.candidates = (json.places || []).map((place) => ({
      name: place.name,
      lat: place.lat,
      lng: place.lng,
      distance_m: place.distance_m,
      distance_km: place.distance_km,
      address: place.address || ''
    }))
    if (!row.candidates.length) {
      row.searchError = t('noMatchingPlaces')
    }
  } catch (e) {
    row.searchError = formatRecommendFetchError(e)
  } finally {
    row.searching = false
  }
}

function selectActivityPlaceCandidate(row, place) {
  row.selected = {
    name: place.name,
    lat: place.lat,
    lng: place.lng,
    distance_m: place.distance_m,
    distance_km: place.distance_km
  }
  row.candidates = []
  row.searchError = ''
  clearRecommendResultsOnly()
  refreshRoutePreviewFromForm()
  if (place.lat != null && place.lng != null) {
    emit('pan-to-location', { lat: place.lat, lng: place.lng, zoom: 15 })
  }
  requestMarkerSync()
}

function clearActivityPlaceSelection(row) {
  row.selected = null
  row.candidates = []
  row.searchError = ''
  clearRecommendResultsOnly()
  refreshRoutePreviewFromForm()
  requestMarkerSync()
}

function formatNearbyDistance(place) {
  const km = Number(place?.distance_km)
  if (Number.isFinite(km)) return t('nearbyPlaceDistance', { km: km.toFixed(1) })
  const meters = Number(place?.distance_m)
  if (Number.isFinite(meters)) return t('nearbyPlaceDistance', { km: (meters / 1000).toFixed(1) })
  return ''
}

function refreshRoutePreviewFromForm() {
  if (!recommendOriginReady.value) {
    routePreviewStops.value = []
    emit('update-recommend-routes', [])
    return
  }
  // 已有推荐结果时保留 itinerary 预览，避免被「待推荐」表单状态覆盖
  if (recommendItineraries.value.length > 0) {
    return
  }
  buildRoutePreviewFromForm({ preserveOrder: true })
  // 仅更新路线预览与标记，不在地图上自动绘制串联路线（由用户点击出行方式后加载）
  clearRouteSyncTimers()
  emit('update-recommend-routes', [])
  requestMarkerSync()
}

function formatRecommendFetchError(error) {
  const msg = String(error?.message || '')
  if (error?.name === 'AbortError') {
    return t('recommendTimeout')
  }
  if (
    msg.includes('Failed to fetch') ||
    msg.includes('NetworkError') ||
    msg.includes('Network request failed')
  ) {
    return t('recommendBackendError')
  }
  if (msg.includes('碳预算') || msg.includes('请先运行') || msg.includes('carbon budget')) {
    return msg
  }
  return t('recommendFailed', { msg: msg || t('tryAgainLater') })
}

async function fetchWithTimeout(url, options = {}, timeoutMs = RECOMMEND_FETCH_TIMEOUT_MS) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } finally {
    clearTimeout(timer)
  }
}

function clearRouteSyncTimers() {
  if (syncRoutePreviewTimer) {
    clearTimeout(syncRoutePreviewTimer)
    syncRoutePreviewTimer = null
  }
  if (refreshItineraryRoutesTimer) {
    clearTimeout(refreshItineraryRoutesTimer)
    refreshItineraryRoutesTimer = null
  }
  chainRouteRequestSeq += 1
  schemeRouteRequestSeq += 1
}

function scheduleSyncRoutesFromPreview() {
  if (syncRoutePreviewTimer) {
    clearTimeout(syncRoutePreviewTimer)
  }
  syncRoutePreviewTimer = setTimeout(async () => {
    syncRoutePreviewTimer = null
    if (recommendBatchRunning.value) {
      scheduleSyncRoutesFromPreview()
      return
    }
    const idx = selectedItineraryIndex.value
    if (routeDisplayMode.value === 'scheme' && recommendActiveSchemeId.value) {
      const itinerary = recommendItineraries.value[idx]
      const plan = itinerary?.routes?.find(
        (r) => r.scheme_id === recommendActiveSchemeId.value
      )
      if (
        plan &&
        !plan.lazy &&
        planMatchesPreviewOrder(plan, routePreviewStops.value) &&
        (plan.route_coords?.length >= 2 || plan.route_parts?.length)
      ) {
        drawItinerarySchemeOnMap(plan, idx, recommendActiveSchemeId.value)
        return
      }
    }
    await drawRoutesForItinerary(idx)
  }, 300)
}

function removeRecommendActivityRow(id) {
  if (recommendActivityRows.value.length <= 1) return
  recommendActivityRows.value = recommendActivityRows.value.filter((row) => row.id !== id)
  clearRecommendResultsOnly()
  refreshRoutePreviewFromForm()
}

async function fetchRecommendInitialBudget() {
  const home = recommendHomeOrigin.value
  if (!home) {
    recommendInitialBudgetG.value = null
    return
  }

  recommendBudgetLoading.value = true
  try {
    if (typeof ensureCarbonBudgetForTravel === 'function') {
      await ensureCarbonBudgetForTravel()
    }

    const resp = await fetch(
      `http://127.0.0.1:5000/api/get_icb_at_point?lat=${home.lat}&lng=${home.lng}`
    )
    const json = await resp.json()
    if (json.success && json.icb != null && Number.isFinite(json.icb) && json.icb > 0) {
      recommendInitialBudgetG.value = json.icb
    } else {
      recommendInitialBudgetG.value = null
    }
  } catch {
    recommendInitialBudgetG.value = null
  } finally {
    recommendBudgetLoading.value = false
  }
}

async function fetchTravelRecommendations(origin, previewStops) {
  const payload = {
    lat: origin.lat,
    lng: origin.lng,
    city: selectedCity?.value || '南京',
    preview_stops: previewStops,
    max_itineraries: 1,
    max_places: 1
  }
  const res = await fetchWithTimeout('http://127.0.0.1:5000/api/travel_recommendation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
  const json = await res.json().catch(() => ({}))
  if (!json.success) {
    throw new Error(json.message || json.error || `请求失败 ${res.status}`)
  }
  return json
}

function isFixedPreviewStop(stop) {
  return !!(stop?.isFixed || stop?.activityRowId)
}

function routePreviewStopsToApiForRecommend(stops) {
  return (stops || []).map((stop) => {
    const query =
      stop.query ||
      (stop.type === 'activity' && String(stop.label || '').endsWith(t('pendingRecommend'))
        ? String(stop.label).slice(0, -t('pendingRecommend').length).trim()
        : undefined)
    return {
      type: stop.type === 'home' ? 'origin' : stop.type,
      lat: stop.lat ?? null,
      lng: stop.lng ?? null,
      label: stop.label,
      name: stop.name,
      query,
      start_time: stop.startTime ?? null,
      end_time: stop.endTime ?? null,
      is_fixed: isFixedPreviewStop(stop),
      activity_row_id: stop.activityRowId ?? null
    }
  })
}

async function runTravelRecommend() {
  const origin = recommendOrigin.value
  if (!origin) {
    recommendActivityError.value = t('selectResidenceFirst')
    return
  }
  if (!recommendOriginReady.value) {
    recommendActivityError.value = t('travelRecommendHint')
    return
  }

  const typedRows = recommendActivityRows.value.filter(activityRowNeedsPlace)
  if (typedRows.length > 0 && !typedRows.every(activityRowHasSelectedPlace)) {
    recommendActivityError.value = t('selectActivityPlaceFirst')
    return
  }
  if (!canRunRecommend.value) {
    recommendActivityError.value = t('needTwoPlacesForRoute')
    return
  }

  recommendLoading.value = true
  recommendBatchRunning.value = true
  recommendActivityError.value = ''
  recommendSummary.value = null
  recommendItineraries.value = []
  selectedItineraryIndex.value = 0
  recommendMultiActivity.value = false
  activeDetailRowId.value = null
  activeDetailPlaceIndex.value = -1
  recommendActiveSchemeId.value = ''
  routeDisplayMode.value = 'chain'
  routePreviewOrderByIndex.value = {}
  clearRouteSyncTimers()

  buildRoutePreviewFromForm({
    preserveOrder: routePreviewManualReorder.value
  })

  try {
    await fetchRecommendInitialBudget()

    const json = await fetchTravelRecommendations(
      origin,
      routePreviewStopsToApiForRecommend(routePreviewStops.value)
    )
    recommendItineraries.value = (json.recommendations || []).map((item) => ({
      ...item,
      routes: itineraryDisplayRoutes(item),
      best_route_id: OPTIMIZED_SCHEME_IDS.has(item.best_route_id)
        ? item.best_route_id
        : DEFAULT_SCHEME_ID
    }))
    recommendMultiActivity.value = !!json.multi_activity
    if (json.initial_budget_g != null && Number.isFinite(json.initial_budget_g)) {
      recommendInitialBudgetG.value = json.initial_budget_g
    }
    recommendSummary.value = {
      initial_budget_g: json.initial_budget_g ?? recommendInitialBudgetG.value,
      initial_budget_kg: json.initial_budget_kg,
      remaining_budget_g: json.remaining_budget_g,
      remaining_budget_kg: json.remaining_budget_kg,
      message: json.message
    }

    if (!recommendItineraries.value.length) {
      recommendActivityError.value = json.message || t('noMatchingPlaces')
      emit('update-recommend-routes', [])
      routePreviewStops.value = []
    } else {
      // 仅用户手动调整过预览顺序时保留；勿因居住/工作已有坐标而保留（否则活动点仍为待推荐，地图只剩居住→工作）
      applyItineraryToPreview(recommendItineraries.value[0], 0, {
        preservePreviewOrder: routePreviewManualReorder.value
      })
    }
    requestMarkerSync()
  } catch (e) {
    recommendActivityError.value = formatRecommendFetchError(e)
    emit('update-recommend-routes', [])
    routePreviewStops.value = []
  } finally {
    recommendBatchRunning.value = false
    recommendLoading.value = false
    if (recommendItineraries.value.length && shouldSyncChainRoute.value) {
      clearRouteSyncTimers()
      try {
        await finalizeRecommendRoutesAfterLoad()
      } catch (e) {
        console.warn('[travel] 推荐后绘制路线失败:', e)
        await syncRoutesFromPreviewNow()
      }
    }
  }
}

function clonePreviewStops(stops) {
  return (stops || []).map((s) => ({ ...s }))
}

function snapshotPreviewForIndex(index) {
  if (index == null || index < 0 || !routePreviewStops.value.length) return
  routePreviewOrderByIndex.value = {
    ...routePreviewOrderByIndex.value,
    [index]: clonePreviewStops(routePreviewStops.value)
  }
}

/** 共用路线预览顺序，为各方案写入对应活动坐标 */
function snapshotPreviewOrderForAllItineraries() {
  if (!routePreviewStops.value.length) return
  const list = recommendItineraries.value
  if (!list.length) {
    snapshotPreviewForIndex(selectedItineraryIndex.value)
    return
  }
  const sharedOrder = clonePreviewStops(routePreviewStops.value)
  const snapshots = {}
  for (let i = 0; i < list.length; i += 1) {
    snapshots[i] = mergeItineraryCoordsIntoPreviewList(sharedOrder, list[i])
  }
  routePreviewOrderByIndex.value = snapshots
}

function getSharedPreviewOrderTemplate() {
  if (routePreviewStops.value.length) {
    return clonePreviewStops(routePreviewStops.value)
  }
  const canonical = routePreviewOrderByIndex.value[0]
  if (canonical?.length) {
    return clonePreviewStops(canonical)
  }
  return null
}

function getPreviewStopsForItinerary(index, orderTemplate = null) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return []
  const template = orderTemplate ?? getSharedPreviewOrderTemplate()
  if (template?.length) {
    return mergeItineraryCoordsIntoPreviewList(template, itinerary)
  }
  return (itinerary.stops || []).map(mapBackendStopToPreview)
}

function restorePreviewForItinerary(itinerary, index) {
  const sharedTemplate = getSharedPreviewOrderTemplate()
  if (sharedTemplate?.length) {
    routePreviewStops.value = mergeItineraryCoordsIntoPreviewList(sharedTemplate, itinerary)
    routePreviewManualReorder.value = true
    return
  }
  const saved = routePreviewOrderByIndex.value[index]
  if (saved?.length) {
    routePreviewStops.value = clonePreviewStops(saved)
    routePreviewManualReorder.value = true
    return
  }
  routePreviewManualReorder.value = false
  routePreviewStops.value = (itinerary?.stops || []).map(mapBackendStopToPreview)
}

function mapBackendStopToPreview(stop, index) {
  const typeMap = { origin: 'home', work: 'work', activity: 'activity', stop: 'activity' }
  return {
    id: `itinerary-stop-${index}-${stop.type}-${stop.lat}-${stop.lon}`,
    type: typeMap[stop.type] || stop.type,
    label: stop.label || t('stopN', { n: index + 1 }),
    lat: stop.lat,
    lng: stop.lon,
    pending: false,
    query: stop.query,
    name: stop.name
  }
}

function mapPreviewStopToApi(stop) {
  const typeMap = { home: 'origin', work: 'work', activity: 'activity' }
  return {
    lat: stop.lat,
    lng: stop.lng,
    label: stop.label,
    type: typeMap[stop.type] || stop.type || 'stop',
    name: stop.name,
    query: stop.query,
    start_time: stop.startTime,
    end_time: stop.endTime,
    is_fixed: isFixedPreviewStop(stop),
    activity_row_id: stop.activityRowId ?? null
  }
}

function previewStopsToApiStopsFromList(stops) {
  return (stops || [])
    .filter((stop) => stop.lat != null && stop.lng != null)
    .map(mapPreviewStopToApi)
}

function previewStopsToApiStops() {
  return previewStopsToApiStopsFromList(routePreviewStops.value)
}

function findBackendStopForPreview(apiStop, backendStops) {
  const pool = backendStops || []
  if (apiStop.type === 'origin') {
    return pool.find((s) => s.type === 'origin') || null
  }
  if (apiStop.type === 'work') {
    return pool.find((s) => s.type === 'work') || null
  }
  if (apiStop.type === 'activity') {
    const matched = pool.filter((s) => s.type === 'activity')
    if (!matched.length) return null
    if (apiStop.lat != null && apiStop.lng != null) {
      const hit = matched.find(
        (s) =>
          Math.abs(Number(s.lat) - Number(apiStop.lat)) < 1e-5 &&
          Math.abs(Number(s.lon) - Number(apiStop.lng)) < 1e-5
      )
      if (hit) return hit
      if (matched.length === 1) return matched[0]
      return null
    }
    return matched.length === 1 ? matched[0] : null
  }
  return null
}

function buildOrderedStopsFromPreview(itinerary, previewList) {
  const apiStops = previewStopsToApiStopsFromList(previewList)
  if (apiStops.length < 2) return null

  const newStops = []
  for (const api of apiStops) {
    const base = findBackendStopForPreview(api, itinerary.stops)
    if (base) {
      newStops.push({
        ...base,
        type: base.type || api.type,
        label: base.label || api.label,
        lat: base.lat,
        lon: base.lon,
      name: base.name ?? api.name,
        query: base.query ?? api.query,
        start_time: api.start_time,
        end_time: api.end_time
      })
      continue
    }
    newStops.push({
      type: api.type,
      label: api.label,
      lat: api.lat,
      lon: api.lng,
      name: api.name,
      query: api.query,
      start_time: api.start_time,
      end_time: api.end_time
    })
  }
  return newStops.length >= 2 ? newStops : null
}

function syncPreviewOrderToSelectedItinerary(
  index = selectedItineraryIndex.value,
  previewStopsOverride = null
) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return
  const previewList = previewStopsOverride ?? routePreviewStops.value
  const newStops = buildOrderedStopsFromPreview(itinerary, previewList)
  if (!newStops) return

  const next = [...recommendItineraries.value]
  next[index] = { ...itinerary, stops: newStops }
  recommendItineraries.value = next
}

function mergeItineraryCoordsIntoPreviewList(previewList, itinerary) {
  if (!itinerary?.stops?.length) {
    return clonePreviewStops(previewList)
  }
  const backendActivities = (itinerary.stops || []).filter((s) => s.type === 'activity')
  let activityFallbackIdx = 0

  return (previewList || []).map((preview) => {
    let backend = null
    if (preview.pending || preview.lat == null) {
      if (preview.type === 'activity') {
        const q = String(preview.query || '').trim()
        if (q) {
          backend = backendActivities.find(
            (s) => String(s.query || '').trim() === q
          )
        }
        if (!backend && activityFallbackIdx < backendActivities.length) {
          backend = backendActivities[activityFallbackIdx]
        }
        if (backend) activityFallbackIdx += 1
      }
    } else {
      backend = findBackendStopForPreview(mapPreviewStopToApi(preview), itinerary.stops)
      if (!backend && preview.type === 'activity') {
        const q = String(preview.query || '').trim()
        if (q) {
          backend = backendActivities.find(
            (s) => String(s.query || '').trim() === q
          )
        }
        if (!backend && activityFallbackIdx < backendActivities.length) {
          backend = backendActivities[activityFallbackIdx]
          activityFallbackIdx += 1
        }
      }
    }
    if (!backend) return { ...preview }
    return {
      ...preview,
      label: backend.label || backend.name || preview.label,
      lat: backend.lat,
      lng: backend.lon,
      name: backend.name,
      query: backend.query ?? preview.query,
      pending: false
    }
  })
}

function mergeItineraryCoordsIntoPreview(itinerary) {
  routePreviewStops.value = mergeItineraryCoordsIntoPreviewList(
    routePreviewStops.value,
    itinerary
  )
}

function mapBackendStopToDisplay(stop, index) {
  const typeMap = { origin: 'home', work: 'work', activity: 'activity', stop: 'activity' }
  return {
    id: `display-stop-${index}-${stop.type}-${stop.lat}-${stop.lon}`,
    type: typeMap[stop.type] || stop.type,
    label: stop.label || stop.name,
    name: stop.name || stop.label,
    lat: stop.lat,
    lng: stop.lon ?? stop.lng
  }
}

/** 列表展示用：始终用该方案自身的 stops（含 place 兜底），避免与当前路线预览混用 */
function getItineraryDisplayStops(item) {
  const stops = (item?.stops || []).map(mapBackendStopToDisplay)
  const hasActivity = stops.some((s) => s.type === 'activity')
  const place = item?.place
  if (!hasActivity && place?.lat != null && (place.lon != null || place.lng != null)) {
    stops.push({
      id: `display-place-${place.lat}-${place.lon ?? place.lng}`,
      type: 'activity',
      label: place.name || t('activityPlace'),
      name: place.name || t('activityPlace'),
      lat: place.lat,
      lng: place.lon ?? place.lng
    })
  }
  return stops
}

function getActivityStopsFromItinerary(itinerary) {
  if (!itinerary) return []
  const fromStops = (itinerary.stops || []).filter(
    (s) => s.type === 'activity' && s.lat != null && (s.lon != null || s.lng != null)
  )
  if (fromStops.length) return fromStops

  const fromPlaces = (itinerary.places || []).filter(
    (s) => s?.lat != null && (s.lon != null || s.lng != null)
  )
  if (fromPlaces.length) return fromPlaces

  const place = itinerary.place
  if (place?.lat != null && (place.lon != null || place.lng != null)) {
    return [
      {
        type: 'activity',
        name: place.name,
        label: place.name,
        lat: place.lat,
        lon: place.lon ?? place.lng
      }
    ]
  }
  return []
}

function getActivityStopFromItinerary(itinerary) {
  return getActivityStopsFromItinerary(itinerary)[0] || null
}

function recomputeItinerarySummary(routes, remainingG, activityCount = 1) {
  const eager = routes.filter(
    (r) => !r.lazy && r.carbon_g != null && OPTIMIZED_SCHEME_IDS.has(r.scheme_id)
  )
  if (!eager.length) return null
  const drivePlan = eager.reduce((a, b) => (a.carbon_g >= b.carbon_g ? a : b))
  const bestPlan = eager.reduce((a, b) => (a.carbon_g <= b.carbon_g ? a : b))
  const savedG = Math.max(0, drivePlan.carbon_g - bestPlan.carbon_g)
  const driveG = drivePlan.carbon_g
  const savedPct = driveG > 1e-6 ? (savedG / driveG) * 100 : 0
  const remainingKg = Math.max(0, Number(remainingG || 0)) / 1000
  const action = activityCount > 1 ? t('savingsVisits', { n: activityCount }) : t('savingsVisit')
  const message = t('savingsSummary', {
    mode: t.text(bestPlan.mode_label), action, pct: savedPct.toFixed(0), kg: (savedG / 1000).toFixed(2)
  })
  return {
    best_route_id: bestPlan.scheme_id,
    comparison: {
      message,
      saved_g: Math.round(savedG * 10) / 10,
      saved_pct: Math.round(savedPct * 10) / 10,
      saved_kg: Math.round((savedG / 1000) * 1000) / 1000,
      remaining_kg: Math.round(remainingKg * 1000) / 1000,
      remaining_after_kg: Math.round(Math.max(0, remainingKg - bestPlan.carbon_g / 1000) * 1000) / 1000
    },
    highlight: message,
    total_distance_km: bestPlan.distance_km,
    total_time_min: bestPlan.time_min,
    total_carbon_g: bestPlan.carbon_g
  }
}

async function refreshItineraryRoutesForPreviewOrder(
  index = selectedItineraryIndex.value,
  { drawMap = true, previewStopsOverride = null } = {}
) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return

  const previewList = previewStopsOverride ?? routePreviewStops.value
  const stops = previewStopsToApiStopsFromList(previewList)
  if (stops.length < 2) return

  syncPreviewOrderToSelectedItinerary(index, previewList)
  const freshItinerary = recommendItineraries.value[index] || itinerary

  const loadKey = `reorder:${index}`
  recommendSchemeLoadingKey.value = loadKey
  try {
    const routes = (freshItinerary.routes || []).filter((r) =>
      OPTIMIZED_SCHEME_IDS.has(r.scheme_id)
    )
    for (const schemeId of ALL_ITINERARY_SCHEME_IDS) {
      try {
        const loaded = attachPreviewOrderKey(
          await fetchItinerarySchemeRoute(schemeId, stops),
          previewList
        )
        const ri = routes.findIndex((r) => r.scheme_id === schemeId)
        if (ri >= 0) {
          routes[ri] = { ...loaded, lazy: false }
        } else {
          routes.push({ ...loaded, lazy: false })
        }
      } catch (schemeErr) {
        console.warn(`[travel] ${schemeId} 路线刷新失败:`, schemeErr)
        const ri = routes.findIndex((r) => r.scheme_id === schemeId)
        if (ri >= 0) {
          routes.splice(ri, 1)
        }
      }
    }
    const activityCount = stops.filter((s) => s.type === 'activity').length || 1
    const summary = recomputeItinerarySummary(
      routes,
      recommendSummary.value?.remaining_budget_g,
      activityCount
    )
    const orderedStops = buildOrderedStopsFromPreview(freshItinerary, previewList) || freshItinerary.stops
    const act = getActivityStopFromItinerary({ ...freshItinerary, stops: orderedStops })
    const next = [...recommendItineraries.value]
    next[index] = {
      ...freshItinerary,
      stops: orderedStops,
      routes,
      ...(summary || {}),
      ...(act
        ? {
            place: {
              name: act.name || act.label,
              lat: act.lat,
              lon: act.lon ?? act.lng,
              distance_km: act.distance_km,
              distance_m: act.distance_m,
              rating: act.rating,
              poi_category: act.poi_category,
              poi_subtype: act.poi_subtype
            },
            places: orderedStops.filter((s) => s.type === 'activity')
          }
        : {})
    }
    recommendItineraries.value = next
    snapshotPreviewOrderForAllItineraries()
    routePreviewManualReorder.value = true
    const activeScheme =
      recommendActiveSchemeId.value ||
      next[index]?.best_route_id ||
      DEFAULT_SCHEME_ID
    if (drawMap) {
      await drawRoutesForItinerary(index, { previewStopsOverride: previewList, schemeId: activeScheme })
    }
  } catch (e) {
    console.warn('[travel] 按预览顺序刷新方案失败:', e)
    if (drawMap) {
      await drawRoutesForItinerary(index, { previewStopsOverride: previewList })
    }
  } finally {
    if (recommendSchemeLoadingKey.value === loadKey) {
      recommendSchemeLoadingKey.value = ''
    }
  }
}

function itineraryRouteReady(route) {
  return (
    route &&
    !route.lazy &&
    ((route.legs?.length ?? 0) > 0 || (route.route_coords?.length ?? 0) >= 2)
  )
}

function planUsableForPreview(plan, previewList, itinerary) {
  if (!itineraryRouteReady(plan)) return false
  const key = previewOrderKeyFromList(previewList)
  if (plan.preview_order_key && plan.preview_order_key === key) return true
  return itineraryStopsMatchPreview(itinerary, previewList)
}

function attachPreviewOrderKeysToItinerary(index, previewList) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary?.routes?.length) return
  const next = [...recommendItineraries.value]
  next[index] = {
    ...itinerary,
    routes: itinerary.routes.map((route) => attachPreviewOrderKey(route, previewList))
  }
  recommendItineraries.value = next
}

/** 推荐 API 已返回完整路线时：仅附加预览键并绘制，不再重复请求各方案算路。 */
async function finalizeRecommendRoutesAfterLoad() {
  const list = recommendItineraries.value
  if (!list.length) return

  const sharedOrder =
    getSharedPreviewOrderTemplate() ||
    list[0].stops.map((stop, si) => mapBackendStopToPreview(stop, si))

  for (let i = 0; i < list.length; i += 1) {
    const previewForScheme = mergeItineraryCoordsIntoPreviewList(sharedOrder, list[i])
    attachPreviewOrderKeysToItinerary(i, previewForScheme)
  }

  const snapshots = {}
  for (let i = 0; i < list.length; i += 1) {
    snapshots[i] = getPreviewStopsForItinerary(i, sharedOrder)
  }
  routePreviewOrderByIndex.value = snapshots

  selectedItineraryIndex.value = 0
  routePreviewStops.value = clonePreviewStops(snapshots[0] || sharedOrder)
  const defaultScheme =
    list[0]?.best_route_id && OPTIMIZED_SCHEME_IDS.has(list[0].best_route_id)
      ? list[0].best_route_id
      : DEFAULT_SCHEME_ID
  routeDisplayMode.value = 'scheme'
  recommendActiveSchemeId.value = defaultScheme
  requestMarkerSync()
  await drawRoutesForItinerary(0, {
    previewStopsOverride: routePreviewStops.value,
    schemeId: defaultScheme
  })
}

async function refreshAllItineraryRoutesAfterRecommend() {
  await finalizeRecommendRoutesAfterLoad()
}

async function refreshAllItinerariesForCurrentPreviewOrder() {
  const list = recommendItineraries.value
  if (!list.length) return

  const sharedOrder = clonePreviewStops(routePreviewStops.value)
  const currentIdx = selectedItineraryIndex.value

  for (let i = 0; i < list.length; i += 1) {
    const previewForScheme = mergeItineraryCoordsIntoPreviewList(sharedOrder, list[i])
    await refreshItineraryRoutesForPreviewOrder(i, {
      drawMap: false,
      previewStopsOverride: previewForScheme
    })
  }

  snapshotPreviewOrderForAllItineraries()
  routePreviewStops.value = clonePreviewStops(
    routePreviewOrderByIndex.value[currentIdx] ||
      getPreviewStopsForItinerary(currentIdx, sharedOrder)
  )
  await drawRoutesForItinerary(currentIdx, { previewStopsOverride: routePreviewStops.value })
}

function scheduleRefreshItineraryRoutesForPreviewOrder() {
  if (refreshItineraryRoutesTimer) {
    clearTimeout(refreshItineraryRoutesTimer)
  }
  refreshItineraryRoutesTimer = setTimeout(() => {
    refreshItineraryRoutesTimer = null
    refreshAllItinerariesForCurrentPreviewOrder()
  }, 400)
}

function applyItineraryToPreview(
  itinerary,
  index = 0,
  { preservePreviewOrder = false, syncStops = true } = {}
) {
  if (!itinerary?.stops?.length) return
  selectedItineraryIndex.value = index
  const hasSharedOrder =
    preservePreviewOrder ||
    routePreviewManualReorder.value ||
    !!getSharedPreviewOrderTemplate()?.length
  if (hasSharedOrder && routePreviewStops.value.length) {
    mergeItineraryCoordsIntoPreview(itinerary)
  } else if (hasSharedOrder) {
    routePreviewStops.value = getPreviewStopsForItinerary(index)
  } else {
    restorePreviewForItinerary(itinerary, index)
  }
  if (syncStops) {
    syncPreviewOrderToSelectedItinerary(index)
  }
  routeDisplayMode.value = 'chain'
  recommendActiveSchemeId.value = ''
}

function buildRoutePreviewFromForm({ preserveOrder = false, orderIds = null } = {}) {
  const nextById = new Map()
  const items = dailyActivitySchedule?.sortedActivities?.value ?? []
  const typeQueries = recommendActivityRows.value.map((row) => String(row.query || '').trim())
  let typeIdx = 0

  items.forEach(({ row, index }) => {
    const label = dailyActivitySchedule.getActivityName(row, index)
    const timeHint = row.startTime && row.endTime ? `${row.startTime}-${row.endTime} ` : ''
    const stopId = `activity-${row.id}`
    const hasLoc = row.lat != null && row.lng != null

    if (hasLoc) {
      nextById.set(stopId, {
        id: stopId,
        type: 'activity',
        label: `${timeHint}${label}`.trim(),
        name: label,
        query: label,
        lat: row.lat,
        lng: row.lng,
        activityRowId: row.id,
        startTime: row.startTime,
        endTime: row.endTime,
        isFixed: true,
        pending: false
      })
      return
    }

    const typeQuery = typeQueries[typeIdx] || String(row.activityType || '').trim()
    typeIdx += 1
    nextById.set(stopId, {
      id: stopId,
      type: 'activity',
      label: typeQuery ? `${typeQuery}${t('pendingRecommend')}` : `${label}${t('pendingPick')}`,
      name: label,
      query: typeQuery || label,
      lat: null,
      lng: null,
      activityRowId: row.id,
      startTime: row.startTime,
      endTime: row.endTime,
      isFixed: true,
      pending: !hasLoc && !!typeQuery
    })
  })

  while (typeIdx < recommendActivityRows.value.length) {
    const row = recommendActivityRows.value[typeIdx]
    const typeQuery = String(row?.query || '').trim()
    const selected = row?.selected
    if (typeQuery || activityRowHasSelectedPlace(row)) {
      const stopId = `recommend-type-${row.id}`
      if (activityRowHasSelectedPlace(row)) {
        nextById.set(stopId, {
          id: stopId,
          type: 'activity',
          label: selected.name || typeQuery,
          name: selected.name || typeQuery,
          query: typeQuery || selected.name,
          lat: selected.lat,
          lng: selected.lng,
          isFixed: true,
          pending: false
        })
      } else if (typeQuery) {
        nextById.set(stopId, {
          id: stopId,
          type: 'activity',
          label: `${typeQuery}${t('pendingRecommend')}`,
          name: typeQuery,
          query: typeQuery,
          lat: null,
          lng: null,
          isFixed: false,
          pending: true
        })
      }
    }
    typeIdx += 1
  }

  const nextStops = [...nextById.values()]
  const orderSource =
    orderIds?.length
      ? orderIds
      : preserveOrder && routePreviewStops.value.length > 0
        ? routePreviewStops.value.map((stop) => stop.id)
        : null

  if (!orderSource) {
    routePreviewStops.value = nextStops
    return
  }

  const merged = []
  const seen = new Set()
  orderSource.forEach((id) => {
    const updated = nextById.get(id)
    if (updated) {
      merged.push(updated)
      seen.add(id)
    }
  })
  nextStops.forEach((stop) => {
    if (!seen.has(stop.id)) {
      merged.push(stop)
    }
  })
  // 固定活动保持日程相对顺序，仅允许推荐活动在空隙中换位
  routePreviewStops.value = normalizePreviewOrderKeepingFixed(merged, nextStops)
}

/** 保持固定活动相对顺序不变，推荐活动可插在固定活动之间 */
function normalizePreviewOrderKeepingFixed(orderedStops, canonicalStops) {
  const byId = new Map((orderedStops || []).map((stop) => [stop.id, stop]))
  const fixedQueue = (canonicalStops || [])
    .filter(isFixedPreviewStop)
    .map((stop) => byId.get(stop.id) || stop)
    .filter(Boolean)
  if (!fixedQueue.length) return orderedStops || []

  let fi = 0
  const usedFixed = new Set()
  const result = []
  for (const stop of orderedStops || []) {
    if (isFixedPreviewStop(stop)) {
      const nextFixed = fixedQueue[fi]
      fi += 1
      if (nextFixed && !usedFixed.has(nextFixed.id)) {
        result.push(nextFixed)
        usedFixed.add(nextFixed.id)
      }
    } else {
      result.push(stop)
    }
  }
  while (fi < fixedQueue.length) {
    const nextFixed = fixedQueue[fi]
    fi += 1
    if (nextFixed && !usedFixed.has(nextFixed.id)) {
      result.push(nextFixed)
      usedFixed.add(nextFixed.id)
    }
  }
  return result
}

function canMoveRouteStop(index, delta) {
  const arr = routePreviewStops.value
  const next = index + delta
  if (next < 0 || next >= arr.length) return false
  const item = arr[index]
  // 固定活动安排不可换序，仅推荐活动可移动
  if (isFixedPreviewStop(item)) return false
  return true
}

function transportModeDisplayName(mode) {
  return t.mode(mode || '')
}

/** 路线弹窗：出行方式 · 距离，时间 + 起终点时段（换行） */
function formatRouteTravelPopupLabel({ transportLabel, distanceKm, timeMin, legPair }) {
  const metrics = []
  if (distanceKm != null && Number.isFinite(Number(distanceKm))) {
    metrics.push(`${Number(distanceKm)} km`)
  }
  if (timeMin != null && Number.isFinite(Number(timeMin))) {
    metrics.push(`${t('poiActivityTimeBadge', { minutes: Number(timeMin) })}`)
  }
  const head = [transportLabel, metrics.join(', ')].filter(Boolean).join(' · ')
  const parts = [head, legPair].filter(Boolean)
  return parts.join('<br/>') || t('mapTravelRoute')
}

function resolveLegMetrics(plan, legIdx) {
  const legs = plan?.legs || []
  let leg = null
  if (Number.isFinite(Number(legIdx))) {
    leg = legs.find((item) => Number(item.index) === Number(legIdx)) || legs[Number(legIdx)]
  }
  return {
    distanceKm: leg?.distance_km ?? plan?.distance_km,
    timeMin: leg?.time_min ?? plan?.time_min
  }
}

function resolveRoutePartTransportLabel(plan, part) {
  const geometry =
    part?.geometry ||
    (part?.type === 'metro' || part?.type === 'bus' || part?.type === 'subway'
      ? 'transit_ride'
      : 'road')
  if (geometry === 'transit_access') return t('mapAccessWalk')
  if (geometry === 'transit_ride') {
    return transportModeDisplayName(part?.type) || t('mapTransit')
  }

  const legIdx = part?.leg_index
  const legs = plan?.legs || []
  let leg = null
  if (Number.isFinite(Number(legIdx))) {
    leg = legs.find((item) => Number(item.index) === Number(legIdx)) || legs[Number(legIdx)]
  }
  if (leg?.mode_label) return String(leg.mode_label)
  const fromLeg = transportModeDisplayName(leg?.transport_mode || leg?.mode)
  if (fromLeg) return fromLeg
  const fromPart = transportModeDisplayName(part?.type || part?.mode)
  if (fromPart) return fromPart
  if (plan?.mode === 'optimized' && plan?.mode_summary) {
    return String(plan.mode_summary)
  }
  return transportModeDisplayName(plan?.mode) || ''
}

function buildRoutesFromPlan(plan, routeIdPrefix, highlightedSchemeId = '', options = {}) {
  const routes = []
  if (!plan) return routes
  const onlyScheme = highlightedSchemeId
  if (onlyScheme && plan.scheme_id !== onlyScheme) return routes

  const useLegColors = !!options.useLegColors
  const highlighted = !onlyScheme || onlyScheme === plan.scheme_id
  const schemeColor = RECOMMEND_SCHEME_COLORS[plan.scheme_id] || '#909399'
  const schemeName = plan.scheme_label || plan.mode_label || ''
  const parts =
    Array.isArray(plan.route_parts) && plan.route_parts.length > 0
      ? plan.route_parts
      : [{
          type: plan.mode,
          geometry: RECOMMEND_TRANSIT_SCHEMES.has(plan.scheme_id) ? 'transit_ride' : 'road',
          coords: plan.route_coords
        }]

  let partIdx = 0
  for (const part of parts) {
    const coords = part.coords
    if (!coords || coords.length < 2) continue
    const geometry = part.geometry || (part.type === 'metro' || part.type === 'bus' ? 'transit_ride' : 'road')
    const isTransitAccess = geometry === 'transit_access'
    const isTransitRide = geometry === 'transit_ride'
    const isRoadOd = geometry === 'road'
    const legIdx = part.leg_index ?? partIdx
    const legColor = useLegColors
      ? RECOMMEND_CHAIN_LEG_COLORS[legIdx % RECOMMEND_CHAIN_LEG_COLORS.length]
      : (isTransitAccess ? RECOMMEND_TRANSIT_ACCESS_COLOR : schemeColor)
    const transportLabel = resolveRoutePartTransportLabel(plan, part)
    const legLabel = part.from_label && part.to_label
      ? `${part.from_label} → ${part.to_label}`
      : ''
    const { distanceKm, timeMin } = resolveLegMetrics(plan, legIdx)
    routes.push({
      id: `${routeIdPrefix}-${plan.scheme_id}-${legIdx}-${partIdx}`,
      scheme_id: plan.scheme_id,
      leg_index: legIdx,
      part_index: partIdx,
      transport_mode: transportLabel,
      label: formatRouteTravelPopupLabel({
        transportLabel,
        distanceKm,
        timeMin,
        legPair: legLabel
      }),
      color: legColor,
      weight: isTransitRide ? (highlighted ? 6 : 4) : isRoadOd ? (highlighted ? 5 : 3) : highlighted ? 4 : 3,
      opacity: isTransitRide
        ? (highlighted ? 0.95 : 0.55)
        : isRoadOd
          ? (highlighted ? 0.92 : 0.5)
          : highlighted ? 0.7 : 0.45,
      dashArray: isTransitAccess ? '8 6' : null,
      coords,
      stops: isTransitRide && Array.isArray(part.stops) ? part.stops : undefined
    })
    partIdx += 1
  }

  if (partIdx === 0 && plan.route_coords?.length >= 2) {
    const transportLabel = resolveRoutePartTransportLabel(plan, { type: plan.mode, geometry: 'road', leg_index: 0 })
    const { distanceKm, timeMin } = resolveLegMetrics(plan, 0)
    routes.push({
      id: `${routeIdPrefix}-${plan.scheme_id}`,
      scheme_id: plan.scheme_id,
      leg_index: 0,
      part_index: 0,
      transport_mode: transportLabel,
      label: formatRouteTravelPopupLabel({
        transportLabel,
        distanceKm,
        timeMin
      }) || schemeName || t('mapTravelRoute'),
      color: schemeColor,
      weight: highlighted ? 5 : 3,
      opacity: highlighted ? 0.92 : 0.4,
      coords: plan.route_coords
    })
  }
  return routes
}

function previewOrderKeyFromList(previewList) {
  return previewStopsToApiStopsFromList(previewList)
    .map((s) => `${s.type}:${Number(s.lat).toFixed(5)}:${Number(s.lng).toFixed(5)}`)
    .join('>')
}

function planMatchesPreviewOrder(plan, previewList) {
  if (!plan || plan.lazy) return false
  const itinerary = recommendItineraries.value[selectedItineraryIndex.value]
  return planUsableForPreview(plan, previewList, itinerary)
}

function planHasDegenerateDriveRoute(plan) {
  if (!plan || plan.scheme_id !== 'regular') return false
  const totalPts = plan.route_point_count ?? plan.route_coords?.length ?? 0
  if (totalPts <= 2) return true
  const legs = plan.legs || []
  return legs.some((leg) => (leg.route_coords?.length ?? 0) <= 2)
}

function attachPreviewOrderKey(plan, previewList) {
  if (!plan) return plan
  return {
    ...plan,
    preview_order_key: previewOrderKeyFromList(previewList)
  }
}

function drawRoutesFromCachedPlan(index = selectedItineraryIndex.value, schemeId = null) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return false
  const previewList = routePreviewStops.value

  if (routeDisplayMode.value === 'scheme' && recommendActiveSchemeId.value) {
    const plan = itinerary.routes?.find((r) => r.scheme_id === recommendActiveSchemeId.value)
    if (
      plan &&
      planUsableForPreview(plan, previewList, itinerary) &&
      (plan.route_coords?.length >= 2 || plan.route_parts?.length)
    ) {
      drawItinerarySchemeOnMap(plan, index, recommendActiveSchemeId.value)
      return true
    }
  }

  const sid =
    schemeId ||
    recommendActiveSchemeId.value ||
    itinerary.best_route_id ||
    DEFAULT_SCHEME_ID
  const plan = itinerary.routes?.find((r) => r.scheme_id === sid && !r.lazy)
  if (plan && planUsableForPreview(plan, previewList, itinerary) && plan.legs?.length) {
    const routes = []
    for (const leg of plan.legs) {
      routes.push(...buildChainRoutesFromLeg(leg, leg.index ?? routes.length))
    }
    if (routes.length) {
      emit('update-recommend-routes', routes)
      return true
    }
  }
  if (
    plan &&
    planUsableForPreview(plan, previewList, itinerary) &&
    plan.route_coords?.length >= 2
  ) {
    emit('update-recommend-routes', buildRoutesFromPlan(plan, `chain-${index}`, '', { useLegColors: true }))
    return true
  }
  return false
}

async function drawRoutesForItinerary(
  index = selectedItineraryIndex.value,
  { previewStopsOverride = null, schemeId = null } = {}
) {
  const previewList = previewStopsOverride ?? routePreviewStops.value
  if (drawRoutesFromCachedPlan(index, schemeId)) {
    return
  }
  const prev = routePreviewStops.value
  if (previewStopsOverride) {
    routePreviewStops.value = clonePreviewStops(previewStopsOverride)
  }
  try {
    await syncRoutesFromPreviewNow()
  } finally {
    if (previewStopsOverride) {
      routePreviewStops.value = prev
    }
  }
}

function buildChainRoutesFromLeg(leg, legIndex) {
  const routes = []
  const parts =
    Array.isArray(leg.route_parts) && leg.route_parts.length > 0
      ? leg.route_parts
      : [{
          type: leg.transport_mode || leg.mode || 'bike',
          geometry: 'road',
          coords: leg.route_coords
        }]
  let partIdx = 0
  for (const part of parts) {
    const coords = part.coords
    if (!coords || coords.length < 2) continue
    const geometry = part.geometry || 'road'
    const isTransitAccess = geometry === 'transit_access'
    const isTransitRide = geometry === 'transit_ride'
    const isRoadOd = geometry === 'road'
    const transportLabel = isTransitAccess
      ? t('mapAccessWalk')
      : isTransitRide
        ? (transportModeDisplayName(part.type) || t('mapTransit'))
        : (leg.mode_label || transportModeDisplayName(leg.transport_mode || leg.mode || part.type) || '')
    const legPair =
      leg.from_label && leg.to_label ? `${leg.from_label} → ${leg.to_label}` : ''
    routes.push({
      id: `chain-${legIndex}-${partIdx}`,
      leg_index: legIndex,
      part_index: partIdx,
      transport_mode: transportLabel,
      label: formatRouteTravelPopupLabel({
        transportLabel,
        distanceKm: leg.distance_km,
        timeMin: leg.time_min,
        legPair
      }),
      color: RECOMMEND_CHAIN_LEG_COLORS[legIndex % RECOMMEND_CHAIN_LEG_COLORS.length],
      weight: isRoadOd ? 5 : 4,
      opacity: 0.88,
      dashArray: isTransitAccess ? '8 6' : null,
      coords
    })
    partIdx += 1
  }
  if (partIdx === 0 && leg.route_coords?.length >= 2) {
    const transportLabel =
      leg.mode_label || transportModeDisplayName(leg.transport_mode || leg.mode) || ''
    const legPair =
      leg.from_label && leg.to_label ? `${leg.from_label} → ${leg.to_label}` : ''
    routes.push({
      id: `chain-${legIndex}`,
      leg_index: legIndex,
      part_index: 0,
      transport_mode: transportLabel,
      label: formatRouteTravelPopupLabel({
        transportLabel,
        distanceKm: leg.distance_km,
        timeMin: leg.time_min,
        legPair
      }),
      color: RECOMMEND_CHAIN_LEG_COLORS[legIndex % RECOMMEND_CHAIN_LEG_COLORS.length],
      weight: 5,
      opacity: 0.88,
      coords: leg.route_coords
    })
  }
  return routes
}

async function syncRoutesFromPreviewNow() {
  if (!shouldSyncChainRoute.value) {
    emit('update-recommend-routes', [])
    return
  }

  const index = selectedItineraryIndex.value
  if (drawRoutesFromCachedPlan(index)) {
    return
  }

  const stops = previewStopsToApiStops()
  if (stops.length < 2) {
    emit('update-recommend-routes', [])
    return
  }

  const seq = ++chainRouteRequestSeq
  const activeSchemeId =
    recommendActiveSchemeId.value ||
    selectedItinerary.value?.best_route_id ||
    DEFAULT_SCHEME_ID
  if (OPTIMIZED_SCHEME_IDS.has(activeSchemeId)) {
    // 优化方案已在推荐时预计算；无缓存时不回退到单模式链路线
    if (drawRoutesFromCachedPlan(index, activeSchemeId)) return
    emit('update-recommend-routes', [])
    return
  }
  try {
    const res = await fetchWithTimeout('http://127.0.0.1:5000/api/travel_chain_routes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        city: selectedCity?.value || '南京',
        scheme_id: activeSchemeId,
        stops
      })
    })
    const json = await res.json().catch(() => ({}))
    if (seq !== chainRouteRequestSeq) return
    if (!json.success) {
      emit('update-recommend-routes', [])
      return
    }

    const routes = []
    for (const leg of json.legs || []) {
      routes.push(...buildChainRoutesFromLeg(leg, leg.index ?? routes.length))
    }
    emit('update-recommend-routes', routes)
  } catch {
    if (seq !== chainRouteRequestSeq) return
    emit('update-recommend-routes', [])
  }
}

async function syncRoutesFromPreview() {
  return syncRoutesFromPreviewNow()
}

function moveRouteStop(index, delta) {
  if (!canMoveRouteStop(index, delta)) return
  const next = index + delta
  const arr = [...routePreviewStops.value]
  const [item] = arr.splice(index, 1)
  arr.splice(next, 0, item)
  const canonicalFixed = arr.filter(isFixedPreviewStop)
  routePreviewStops.value = normalizePreviewOrderKeepingFixed(arr, canonicalFixed)
  routeDisplayMode.value = 'chain'
  routePreviewManualReorder.value = true
  snapshotPreviewOrderForAllItineraries()
  recommendActiveSchemeId.value = ''
  scheduleRefreshItineraryRoutesForPreviewOrder()
}

function routeStopTypeLabel(type) {
  if (type === 'home') return t('homeShort')
  if (type === 'work') return t('workShort')
  return t('activityShort')
}

async function selectItinerary(index) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return
  if (selectedItineraryIndex.value !== index) {
    snapshotPreviewOrderForAllItineraries()
  }
  applyItineraryToPreview(itinerary, index, {
    preservePreviewOrder: true,
    syncStops: false
  })
  activeDetailRowId.value = null
  activeDetailPlaceIndex.value = -1
  recommendActiveSchemeId.value = ''
  routeDisplayMode.value = 'chain'
  const previewSnapshot =
    routePreviewOrderByIndex.value[index] ||
    getPreviewStopsForItinerary(index)
  const act = getActivityStopFromItinerary(recommendItineraries.value[index] || itinerary)
  if (act?.lat != null && (act.lon != null || act.lng != null)) {
    emit('pan-to-location', {
      lat: act.lat,
      lng: act.lon ?? act.lng,
      zoom: 14
    })
  }
  clearRouteSyncTimers()
  if (shouldSyncChainRoute.value) {
    const fresh = recommendItineraries.value[index] || itinerary
    const routesReady = (fresh.routes || []).some((route) =>
      planUsableForPreview(route, previewSnapshot, fresh)
    )
    if (routesReady) {
      routePreviewStops.value = previewSnapshot
      await drawRoutesForItinerary(index, { previewStopsOverride: previewSnapshot })
    } else {
      await refreshItineraryRoutesForPreviewOrder(index, {
        drawMap: true,
        previewStopsOverride: previewSnapshot
      })
    }
  } else {
    routePreviewStops.value = previewSnapshot
  }
  requestMarkerSync()
}

async function fetchItinerarySchemeRoute(schemeId, stops = null) {
  const apiStops = stops?.length ? stops : previewStopsToApiStops()
  const timeoutMs = OPTIMIZED_SCHEME_IDS.has(schemeId)
    ? RECOMMEND_TRANSIT_SCHEME_TIMEOUT_MS
    : RECOMMEND_SCHEME_TIMEOUT_MS
  const carbonBudgetG =
    recommendSummary.value?.remaining_budget_g ?? recommendInitialBudgetG.value ?? null
  const res = await fetchWithTimeout(
    'http://127.0.0.1:5000/api/travel_itinerary_scheme',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        city: selectedCity?.value || '南京',
        scheme_id: schemeId,
        stops: apiStops,
        carbon_budget_g: carbonBudgetG
      })
    },
    timeoutMs
  )
  const json = await res.json().catch(() => ({}))
  if (!json.success) {
    throw new Error(json.message || json.error || `请求失败 ${res.status}`)
  }
  return json.route
}

function itineraryStopsMatchPreview(itinerary, previewStopsOverride = null) {
  const preview = previewStopsToApiStopsFromList(previewStopsOverride ?? routePreviewStops.value)
  const backend = itinerary?.stops || []
  if (preview.length < 2 || preview.length !== backend.length) return false
  for (let i = 0; i < preview.length; i += 1) {
    const b = backend[i]
    const bLng = b.lon ?? b.lng
    // 只比坐标：后端常把首站标成 origin，预览仍是 activity，类型不一致不能当作未匹配
    if (Math.abs(Number(preview[i].lat) - Number(b.lat)) > 1e-5) return false
    if (Math.abs(Number(preview[i].lng) - Number(bLng)) > 1e-5) return false
  }
  return true
}

async function fetchAndStoreItineraryScheme(index, schemeId, apiStops = null, previewListOverride = null) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return null

  const previewList = previewListOverride ?? routePreviewStops.value
  const stopsForApi = apiStops ?? previewStopsToApiStopsFromList(previewList)
  syncPreviewOrderToSelectedItinerary(index, previewList)
  const loaded = attachPreviewOrderKey(
    await fetchItinerarySchemeRoute(schemeId, stopsForApi),
    previewList
  )
  const routes = (itinerary.routes || []).filter((r) => OPTIMIZED_SCHEME_IDS.has(r.scheme_id))
  const ri = routes.findIndex((r) => r.scheme_id === schemeId)
  if (ri >= 0) {
    routes[ri] = { ...loaded, lazy: false }
  } else {
    routes.push({ ...loaded, lazy: false })
  }
  const activityCount = stopsForApi.filter((s) => s.type === 'activity').length || 1
  const summary = recomputeItinerarySummary(
    routes,
    recommendSummary.value?.remaining_budget_g,
    activityCount
  )
  const orderedStops =
    buildOrderedStopsFromPreview(itinerary, previewList) ||
    itinerary.stops
  const act = getActivityStopFromItinerary({ ...itinerary, stops: orderedStops })
  const next = [...recommendItineraries.value]
  next[index] = {
    ...itinerary,
    stops: orderedStops,
    routes,
    ...(summary || {}),
    ...(act
      ? {
          place: {
            name: act.name || act.label,
            lat: act.lat,
            lon: act.lon ?? act.lng
          },
          places: orderedStops.filter((s) => s.type === 'activity')
        }
      : {})
  }
  recommendItineraries.value = next
  return routes.find((r) => r.scheme_id === schemeId) || loaded
}

function drawItinerarySchemeOnMap(plan, index, schemeId) {
  const routes = buildRoutesFromPlan(
    plan,
    `itinerary-${index}`,
    schemeId,
    { useLegColors: true }
  )
  emit('update-recommend-routes', routes)
}

async function selectItineraryRoute(index, schemeId) {
  const itinerary = recommendItineraries.value[index]
  if (!itinerary) return
  if (selectedItineraryIndex.value !== index) {
    snapshotPreviewOrderForAllItineraries()
    applyItineraryToPreview(itinerary, index, {
      preservePreviewOrder: true,
      syncStops: false
    })
  }
  selectedItineraryIndex.value = index
  routeDisplayMode.value = 'scheme'
  recommendActiveSchemeId.value = schemeId
  const previewSnapshot =
    routePreviewOrderByIndex.value[index] ||
    getPreviewStopsForItinerary(index)
  const freshItinerary = recommendItineraries.value[index] || itinerary
  const existing = freshItinerary.routes?.find((r) => r.scheme_id === schemeId)
  const existingUsable =
    existing && planUsableForPreview(existing, previewSnapshot, freshItinerary)
  const mustRefetch =
    !existingUsable ||
    planHasDegenerateDriveRoute(existing)

  if (!mustRefetch) {
    recommendActivityError.value = ''
    if (existing.route_coords?.length >= 2 || existing.route_parts?.length) {
      drawItinerarySchemeOnMap(existing, index, schemeId)
    }
    return
  }

  const loadKey = `${index}:${schemeId}`
  const loadSeq = ++schemeRouteRequestSeq
  recommendSchemeLoadingKey.value = loadKey
  try {
    const plan = await fetchAndStoreItineraryScheme(
      index,
      schemeId,
      previewStopsToApiStopsFromList(previewSnapshot),
      previewSnapshot
    )
    if (loadSeq !== schemeRouteRequestSeq) return
    recommendActivityError.value = ''
    if (plan?.route_coords?.length >= 2 || plan?.route_parts?.length) {
      drawItinerarySchemeOnMap(plan, index, schemeId)
    } else {
      await drawRoutesForItinerary(index, { previewStopsOverride: previewSnapshot })
    }
  } catch (e) {
    if (loadSeq !== schemeRouteRequestSeq) return
    const msg = String(e?.message || '').trim()
    recommendActivityError.value = msg.includes('暂无法规划')
      ? msg
      : msg || t('routeNotAvailable')
    await drawRoutesForItinerary(index, { previewStopsOverride: previewSnapshot })
  } finally {
    if (loadSeq === schemeRouteRequestSeq && recommendSchemeLoadingKey.value === loadKey) {
      recommendSchemeLoadingKey.value = ''
    }
  }
}

function isSchemeRouteLoading(index, schemeId) {
  return recommendSchemeLoadingKey.value === `${index}:${schemeId}`
}

function isItineraryActive(index) {
  return selectedItineraryIndex.value === index && routeDisplayMode.value !== 'scheme'
}

function isItineraryRouteActive(index, schemeId) {
  return (
    selectedItineraryIndex.value === index &&
    routeDisplayMode.value === 'scheme' &&
    recommendActiveSchemeId.value === schemeId
  )
}

function formatItineraryStops(item) {
  const stops = getItineraryDisplayStops(item)
  return stops.map((s) => s.name || s.label).filter(Boolean).join(' → ')
}

function itineraryCardTitle(item) {
  if (!recommendMultiActivity.value && item?.place?.name) {
    return item.place.name
  }
  return formatItineraryStops(item) || item?.place?.name || t('itineraryPlan')
}

function routeCarbonBaselineG(item) {
  const loaded = itineraryDisplayRoutes(item).filter((r) => !r.lazy && r.carbon_g != null)
  if (!loaded.length) return null
  return Math.max(...loaded.map((r) => Number(r.carbon_g) || 0))
}

function routeCarbonBarClass(route, item) {
  if (route?.lazy || route?.carbon_g == null) return 'carbon-bar--neutral'
  const remaining = recommendBaseRemainingG.value
  if (remaining == null) return 'carbon-bar--neutral'
  const baselineG = routeCarbonBaselineG(item) ?? route.carbon_g
  const saved = Math.max(0, baselineG - route.carbon_g)
  if (route.carbon_g > remaining) return 'carbon-bar--over'
  if (saved > 0) return 'carbon-bar--save'
  return 'carbon-bar--neutral'
}

function routeCarbonBarWidth(route, item) {
  if (route?.lazy || route?.carbon_g == null) return 0
  const baselineG = routeCarbonBaselineG(item) || 1
  const saved = Math.max(0, (baselineG - route.carbon_g) / baselineG)
  return Math.min(100, Math.round(saved * 100))
}

function getRecommendMarkerPoints() {
  const points = []
  const seen = new Set()

  recommendActivityRows.value.forEach((row) => {
    if (!activityRowHasSelectedPlace(row)) return
    const key = `${Number(row.selected.lat).toFixed(5)}-${Number(row.selected.lng).toFixed(5)}`
    if (seen.has(key)) return
    seen.add(key)
    points.push({
      id: `recommend-selected-${row.id}`,
      lat: row.selected.lat,
      lng: row.selected.lng,
      label: row.selected.name || row.query,
      mode: 'bike'
    })
  })

  recommendItineraries.value.forEach((itinerary, idx) => {
    const activities = getActivityStopsFromItinerary(itinerary)
    const isSelected = idx === selectedItineraryIndex.value
    activities.forEach((act, actIdx) => {
      const lng = act.lon ?? act.lng
      const key = `${Number(act.lat).toFixed(5)}-${Number(lng).toFixed(5)}`
      if (seen.has(key)) return
      seen.add(key)
      const activityCount = activities.length
      const defaultLabel =
        activityCount > 1
          ? `方案 ${idx + 1} · 活动 ${actIdx + 1}`
          : `方案 ${idx + 1} 活动`
      points.push({
        id: `recommend-place-${idx}-${actIdx}`,
        lat: act.lat,
        lng,
        label: act.name || act.label || defaultLabel,
        mode: isSelected ? 'bike' : 'foot'
      })
    })
  })
  return points
}

watch(
  () => dailyActivitySchedule?.activitiesConfirmed?.value,
  (confirmed) => {
    if (!confirmed && !recommendHomeOrigin.value) {
      routePreviewStops.value = []
      recommendInitialBudgetG.value = null
      emit('update-recommend-routes', [])
      return
    }
    refreshRoutePreviewFromForm()
    fetchRecommendInitialBudget()
  }
)

watch(
  [
    () => recommendHomeOrigin.value?.lat,
    () => recommendHomeOrigin.value?.lng,
    () => carbonBudgetResults?.value?.icb_raster
  ],
  () => {
    refreshRoutePreviewFromForm()
    fetchRecommendInitialBudget()
  }
)

function onHomeLocationChanged() {
  clearRecommendResultsOnly()
  refreshRoutePreviewFromForm()
  fetchRecommendInitialBudget()
  requestMarkerSync()
}

watch(
  () => dailyActivitySchedule?.sortedActivities?.value,
  () => {
    clearRecommendResultsOnly()
    refreshRoutePreviewFromForm()
  },
  { deep: true }
)

watch(
  recommendActivityRows,
  () => {
    clearRecommendResultsOnly()
    refreshRoutePreviewFromForm()
  },
  { deep: true }
)

watch(selectedItineraryIndex, () => {
  requestMarkerSync()
})

onMounted(() => {
  refreshRoutePreviewFromForm()
  fetchRecommendInitialBudget()
})

/** 地图刷新时清空推荐结果与路线，避免标记被 requestMarkerSync 重新同步到地图 */
function resetRecommendState() {
  clearRouteSyncTimers()
  recommendItineraries.value = []
  selectedItineraryIndex.value = 0
  recommendMultiActivity.value = false
  recommendActivityError.value = ''
  recommendLoading.value = false
  recommendSummary.value = null
  activeDetailRowId.value = null
  activeDetailPlaceIndex.value = -1
  recommendActiveSchemeId.value = ''
  routePreviewStops.value = []
  routePreviewOrderByIndex.value = {}
  routeDisplayMode.value = 'chain'
  routePreviewManualReorder.value = false
  recommendBatchRunning.value = false
  recommendInitialBudgetG.value = null
  recommendSchemeLoadingKey.value = ''
  recommendActivityRowId = 0
  recommendActivityRows.value = [createRecommendActivityRow()]
  emit('update-recommend-routes', [])
}

defineExpose({ getRecommendMarkerPoints, resetRecommendState, onHomeLocationChanged })
</script>

<template>
  <div class="travel-recommendation">
    <div class="travel-recommend-section">
      <h2 class="travel-recommend-title">{{ t('travelRecommend') }}</h2>
      <div class="travel-recommend-form">

          <div
            class="travel-recommend-row travel-recommend-row--activity"
            :class="{ 'travel-recommend-row--disabled': !recommendOriginReady }"
          >
            <label class="travel-recommend-label">{{ t('activityType') }}</label>
            <div class="recommend-activity-rows">
              <div
                v-for="(row, idx) in recommendActivityRows"
                :key="row.id"
                class="recommend-activity-row"
              >
                <div class="recommend-activity-row-head">
                  <span class="recommend-activity-row-label">
                    {{ t('activityN', { n: idx + 1 }) }}
                  </span>
                  <button
                    v-if="recommendActivityRows.length > 1"
                    type="button"
                    class="pa-remove-btn"
                    :disabled="!recommendOriginReady"
                    @click="removeRecommendActivityRow(row.id)"
                  >
                    {{ t('delete') }}
                  </button>
                </div>
                <div class="recommend-activity-search">
                  <div class="pa-search-row recommend-activity-search-row">
                    <input
                      :value="row.selected ? t.place(row.query) : row.query"
                      type="text"
                      class="search-input recommend-activity-input"
                      :disabled="!recommendOriginReady || !!row.selected"
                      :placeholder="t('activityPlaceholder')"
                      @input="row.query = $event.target.value; onActivityQueryInput(row)"
                      @keyup.enter="searchActivityPlaceCandidates(row)"
                    />
                    <button
                      v-if="!row.selected"
                      type="button"
                      class="pa-search-btn"
                      :disabled="!recommendOriginReady || row.searching"
                      @click="searchActivityPlaceCandidates(row)"
                    >
                      {{ row.searching ? '...' : t('searchNearbyPlaces') }}
                    </button>
                    <button
                      v-else
                      type="button"
                      class="pa-remove-btn"
                      @click="clearActivityPlaceSelection(row)"
                    >
                      {{ t('clearSelectedPlace') }}
                    </button>
                  </div>
                  <p v-if="row.searching" class="input-hint">{{ t('searchingNearbyPlaces') }}</p>
                  <p v-else-if="row.searchError" class="search-error">{{ t.text(row.searchError) }}</p>
                  <p
                    v-else-if="row.candidates.length && !row.selected"
                    class="input-hint"
                  >
                    {{ t('selectNearbyPlace') }}
                  </p>
                  <div
                    v-if="row.candidates.length && !row.selected"
                    class="pa-search-results recommend-place-candidates"
                  >
                    <button
                      v-for="(place, placeIdx) in row.candidates"
                      :key="`${row.id}-${placeIdx}-${place.name}`"
                      type="button"
                      class="dar-search-result-item"
                      @click="selectActivityPlaceCandidate(row, place)"
                    >
                      <span class="dar-search-result-text">{{ t.place(place.name, place.name_en) }}</span>
                      <span
                        v-if="formatNearbyDistance(place)"
                        class="dar-search-badge dar-search-badge-tdt"
                      >
                        {{ formatNearbyDistance(place) }}
                      </span>
                    </button>
                  </div>
                  <p v-if="row.selected" class="dar-selected-coords">
                    <span class="dar-search-badge dar-search-badge-tdt">{{ t('locationSelected') }}</span>
                    {{ t.place(row.selected.name) }}
                    <template v-if="formatNearbyDistance(row.selected)">
                      · {{ formatNearbyDistance(row.selected) }}
                    </template>
                  </p>
                </div>
              </div>
            </div>
            <div class="dar-add-btn-row">
              <button
                type="button"
                class="search-btn dar-add-btn"
                :disabled="!recommendOriginReady"
                @click="addRecommendActivityRow"
              >
                {{ t('addActivityType') }}
              </button>
            </div>
            <p v-if="!recommendOriginReady" class="input-hint travel-recommend-hint">
              {{ t('travelRecommendHint') }}
            </p>
          </div>

          <div
            v-if="showRoutePreviewPanel"
            class="travel-recommend-row route-preview-panel"
            :class="{ active: shouldSyncChainRoute && routeDisplayMode === 'chain' }"
          >
            <label class="travel-recommend-label route-preview-title">{{ t('routePreview') }}</label>
            <div class="route-preview-stop-list">
              <div
                v-for="(stop, stopIndex) in routePreviewStops"
                :key="stop.id"
                class="route-preview-stop"
                :class="{ 'route-preview-stop--pending': stop.pending }"
              >
                <span class="route-stop-index">{{ stopIndex + 1 }}</span>
                <span class="route-stop-type">{{ routeStopTypeLabel(stop.type) }}</span>
                <span class="route-stop-label">{{ t.place(stop.label) }}</span>
                <div class="route-stop-actions">
                  <button
                    type="button"
                    class="route-stop-move-btn"
                    :disabled="!canMoveRouteStop(stopIndex, -1)"
                    :title="isFixedPreviewStop(stop) ? t('fixedActivityOrderLocked') : t('moveUp')"
                    @click="moveRouteStop(stopIndex, -1)"
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    class="route-stop-move-btn"
                    :disabled="!canMoveRouteStop(stopIndex, 1)"
                    :title="isFixedPreviewStop(stop) ? t('fixedActivityOrderLocked') : t('moveDown')"
                    @click="moveRouteStop(stopIndex, 1)"
                  >
                    ↓
                  </button>
                </div>
              </div>
            </div>
          </div>

          <button
            type="button"
            class="calculate-btn"
            :disabled="recommendLoading || !canRunRecommend"
            @click="runTravelRecommend"
          >
            {{ recommendLoading ? t('recommending') : t('runRecommend') }}
          </button>
          <p v-if="recommendActivityError" class="search-error">{{ t.text(recommendActivityError) }}</p>

          <div
            v-if="recommendOriginReady"
            class="recommend-results-panel recommend-budget-panel"
          >
              <div class="recommend-budget-dashboard">
                <div class="dashboard-header">
                <span class="dashboard-title">
                  {{ recommendSelectedRoute ? t('remainingAfterSelection') : t('remainingBudgetToday') }}
                </span>
                <span class="dashboard-unit">{{ t('budgetUnit') }}</span>
              </div>

              <div v-if="recommendBudgetLoading" class="recommend-budget-empty">
                {{ t('loadingCarbonBudget') }}
              </div>
              <div v-else-if="recommendBudgetLoaded" class="gauge-container">
                <svg class="gauge-svg" viewBox="0 0 120 120">
                  <circle cx="60" cy="60" r="50" fill="none" stroke="#e4e7ed" stroke-width="10" />
                  <circle
                    cx="60"
                    cy="60"
                    r="50"
                    fill="none"
                    :stroke="recommendBudgetGaugeColor"
                    stroke-width="10"
                    stroke-linecap="round"
                    :stroke-dasharray="`${recommendBudgetGaugePct * 3.14159} 314.159`"
                    transform="rotate(-90 60 60)"
                    class="gauge-progress"
                  />
                  <text x="60" y="54" text-anchor="middle" class="gauge-value">
                    {{ recommendRemainingG }}
                  </text>
                  <text x="60" y="70" text-anchor="middle" class="gauge-label">{{ t('remaining') }}</text>
                </svg>
              </div>
              <div v-else class="recommend-budget-empty">
                {{ t('runCarbonBudgetFirst') }}
              </div>

              <div v-if="recommendBudgetLoaded" class="budget-stats">
                <div class="budget-stat-item">
                  <span class="stat-label">{{ t('remainingQuota') }}</span>
                  <span class="stat-value">{{ recommendRemainingKg }} kg</span>
                </div>
                <div class="budget-stat-item">
                  <span class="stat-label">{{ t('initialCarbonBudget') }}</span>
                  <span class="stat-value">{{ recommendInitialBudgetDisplayG }} g</span>
                </div>
                <div class="budget-stat-item">
                  <span class="stat-label">{{ t('availableRatio') }}</span>
                  <span class="stat-value" :style="{ color: recommendBudgetGaugeColor }">
                    {{ recommendBudgetGaugePct.toFixed(1) }}%
                  </span>
                </div>
              </div>
              <div
                v-if="recommendSelectedRoute"
                class="recommend-budget-impact"
                :class="{ 'recommend-budget-impact--over': recommendBudgetExceededG > 0 }"
              >
                <span>
                  {{ t('selectedRouteEmission', {
                    mode: t.text(recommendSelectedRoute.mode_label || recommendSelectedRoute.scheme_label),
                    carbon: Math.round(recommendSelectedRouteCarbonG)
                  }) }}
                </span>
                <span v-if="recommendBudgetExceededG > 0">
                  {{ t('budgetExceededBy', { carbon: Math.round(recommendBudgetExceededG) }) }}
                </span>
                <span v-else>{{ t('budgetWithinLimit') }}</span>
              </div>
              <p v-if="recommendSelectedRoute" class="recommend-budget-note">
                {{ t('budgetEstimateNote') }}
              </p>
              <div v-if="recommendSelectedRouteTimeline.length" class="recommend-route-timeline">
                <div class="recommend-route-timeline-head">
                  <span>{{ t('routeTimeline') }}</span>
                  <span :class="recommendRouteTimelineLateCount ? 'timeline-status--late' : 'timeline-status--ok'">
                    {{ recommendRouteTimelineLateCount
                      ? t('timelineLateCount', { n: recommendRouteTimelineLateCount })
                      : t('timelineOnTime') }}
                  </span>
                </div>
                <div
                  v-for="item in recommendSelectedRouteTimeline"
                  :key="`timeline-${item.index}`"
                  class="recommend-route-timeline-row"
                  :class="`recommend-route-timeline-row--${item.status}`"
                >
                  <span>{{ t.place(item.fromLabel) }} → {{ t.place(item.toLabel) }}</span>
                  <template v-if="item.status !== 'unknown'">
                    <span>{{ item.departure }} {{ t('depart') }} · {{ item.arrival }} {{ t('arrive') }}</span>
                    <span>{{ item.slack >= 0 ? t('timelineSlack', { n: Math.round(item.slack) }) : t('timelineShort', { n: Math.round(-item.slack) }) }}</span>
                  </template>
                  <span v-else>{{ t('timelineTimeMissing') }}</span>
                </div>
              </div>
              <p v-if="recommendSummary?.message && hasRecommendActivityResults" class="recommend-summary-msg">
                {{ t.text(recommendSummary.message) }}
              </p>
            </div>

            <div v-if="hasRecommendActivityResults" class="recommend-itinerary-list">
              <h3 class="recommend-activity-group-title">
                {{ recommendMultiActivity ? t('chainedItineraries') : t('recommendResults') }}
                <span class="recommend-itinerary-count">{{ t('itineraryCount', { n: recommendItineraries.length }) }}</span>
              </h3>
              <div class="recommend-compare-table-wrap">
                <table class="recommend-compare-table">
                  <thead>
                    <tr>
                      <th>{{ t('compareMode') }}</th>
                      <th>{{ t('compareTime') }}</th>
                      <th>{{ t('compareCarbon') }}</th>
                      <th>{{ t('compareBudget') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <template v-for="(item, idx) in recommendItineraries" :key="`compare-${idx}`">
                      <tr v-for="route in itineraryDisplayRoutes(item)" :key="`compare-${idx}-${route.scheme_id}`" @click="selectItineraryRoute(idx, route.scheme_id)">
                        <td>{{ t('planN', { n: idx + 1 }) }} · {{ t.text(route.mode_label || route.scheme_label) }}</td>
                        <td>{{ route.lazy || route.time_min == null ? t('clickLoadRoute') : `${route.time_min} ${t('minutes')}` }}</td>
                        <td>{{ route.carbon_g == null ? '-' : `${route.carbon_g} g` }}</td>
                        <td>{{ recommendBaseRemainingG == null || route.carbon_g == null ? '-' : `${Math.max(0, Math.round(recommendBaseRemainingG - Number(route.carbon_g)))} g` }}</td>
                      </tr>
                    </template>
                  </tbody>
                </table>
              </div>
              <div
                v-for="(item, idx) in recommendItineraries"
                :key="`itinerary-${idx}`"
                class="recommend-place-card"
                :class="{ active: isItineraryActive(idx) }"
                @click="selectItinerary(idx)"
              >
                <div class="recommend-place-head">
                  <span class="recommend-place-rank">{{ t('planN', { n: idx + 1 }) }}</span>
                  <h3 class="recommend-place-name">{{ t.place(itineraryCardTitle(item)) }}</h3>
                </div>
                <div v-if="getItineraryDisplayStops(item).length" class="recommend-stop-chain">
                  <span
                    v-for="(stop, stopIdx) in getItineraryDisplayStops(item)"
                    :key="`stop-${idx}-${stopIdx}-${stop.id || stopIdx}`"
                    class="recommend-stop-chip"
                  >
                    {{ stopIdx + 1 }}. {{ t.place(stop.name || stop.label) }}
                  </span>
                </div>
                <div class="recommend-routes">
                  <p class="recommend-routes-hint">
                    {{ t('routeModeHint') }}
                  </p>
                  <div
                    v-for="route in itineraryDisplayRoutes(item)"
                    :key="route.scheme_id"
                    class="recommend-route-row"
                    :class="{
                      active: isItineraryRouteActive(idx, route.scheme_id),
                      'recommend-route-row--loading': isSchemeRouteLoading(idx, route.scheme_id)
                    }"
                    @click.stop="selectItineraryRoute(idx, route.scheme_id)"
                  >
                    <div class="recommend-route-body">
                      <div class="recommend-route-title">
                        <span class="recommend-route-label">{{ t.text(route.mode_label || route.scheme_label) }}</span>
                        <span class="recommend-route-meta">
                          <template v-if="isSchemeRouteLoading(idx, route.scheme_id)">{{ t('routeCalculating') }}</template>
                          <template v-else-if="route.lazy">{{ t('clickLoadRoute') }}</template>
                          <template v-else>
                            {{ route.time_min }} {{ t('minutes') }} · {{ route.distance_km }} km
                            <template v-if="route.mode_summary"> · {{ t.text(route.mode_summary) }}</template>
                            <template v-if="route.leg_count"> · {{ route.leg_count }} {{ t('segments') }}</template>
                            <template v-if="route.uses_transit_line"> · {{ t('alongTransitNetwork') }}</template>
                          </template>
                        </span>
                      </div>
                      <div class="recommend-carbon-row">
                        <span class="recommend-carbon-g">{{ route.lazy || route.carbon_g == null ? '—' : `${route.carbon_g} g` }}</span>
                        <div class="recommend-carbon-bar-track">
                          <div
                            class="recommend-carbon-bar-fill"
                            :class="routeCarbonBarClass(route, item)"
                            :style="{ width: routeCarbonBarWidth(route, item) + '%' }"
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="less" src="@/assets/css/AccessibilityAnalysis.less"></style>
