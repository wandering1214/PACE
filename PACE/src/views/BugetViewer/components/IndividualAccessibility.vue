<script setup>
import { ref, computed, nextTick, watch, onMounted, onUnmounted, inject } from 'vue'
import ActivityPreference from './ActivityPreference.vue'
import PersonalLocationSelection from './PersonalLocationSelection.vue'
import AnalysisProgressBar from './AnalysisProgressBar.vue'
import { useAnalysisProgress } from '../composables/useAnalysisProgress.js'
const personalLocationSelection = inject('personalLocationSelection', null)
const t = inject('t', (key) => key)

const TRAVEL_TIME_MIN = 5
const TRAVEL_TIME_MAX = 180
const TRAVEL_TIME_STEP = 5
const LOCATION_TRAVEL_TIME_DEFAULT = 30

function clampTravelTimeMinutes(value, defaultMinutes = LOCATION_TRAVEL_TIME_DEFAULT) {
  let n = Number(value)
  if (!Number.isFinite(n)) return defaultMinutes
  n = Math.round(n / TRAVEL_TIME_STEP) * TRAVEL_TIME_STEP
  return Math.min(TRAVEL_TIME_MAX, Math.max(TRAVEL_TIME_MIN, n))
}

function onLocationTravelTimeInput() {
  locationTravelTime.value = clampTravelTimeMinutes(
    locationTravelTime.value,
    LOCATION_TRAVEL_TIME_DEFAULT
  )
}

const props = defineProps({
  selectedCity: {
    type: String,
    default: '南京'
  },
  /** personal：搜索位置 + 基于个人；government（城市低碳出行分析）：基于位置可达性 */
  panelMode: {
    type: String,
    default: 'all',
    validator: (v) => ['personal', 'government', 'all'].includes(v)
  }
})

const showPersonalPanel = computed(() => props.panelMode === 'personal' || props.panelMode === 'all')
const showGovernmentPanel = computed(() => props.panelMode === 'government' || props.panelMode === 'all')

const {
  progress: locationProgress,
  status: locationProgressStatus,
  isRunning: isCalculatingLocation,
  begin: beginLocationProgress,
  fail: failLocationProgress,
  startPolling: startLocationProgressPolling,
  reset: resetLocationProgress
} = useAnalysisProgress()

// Emits
const emit = defineEmits([
  'prepare-map-for-personal-selection',
  'personal-map-click',
  'pan-to-location',
  'calculate-location-start',
  'accessibility-result-ready',
  'clear-accessibility-layer',
  'personal-locations-updated',
  'toggle-accessible-pois'
])

async function fetchAccessibilityMap() {
  try {
    const response = await fetch(`http://127.0.0.1:5000/api/get_accessibility_map?t=${Date.now()}`)
    const data = await response.json()
    if (data.success) {
      const imageDataUrl = `data:image/png;base64,${data.image_data}`
      accessibilityStats.value = data.stats || null
      emit('accessibility-result-ready', {
        image: imageDataUrl,
        bounds: data.bounds,
        threshold_config: data.threshold_config,
        transform: data.raster_data,
        activity_raster_data: data.activity_raster_data
      })
    }
  } catch (error) {
    console.error('获取可达性地图失败:', error)
  }
}

function formatLocationStatValue(value) {
  if (value === null || value === undefined) return 'N/A'
  const n = Number(value)
  if (!Number.isFinite(n)) return 'N/A'
  const rounded = Math.round(n * 100) / 100
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2)
}

const ACCESSIBILITY_RESOLUTION_M = 1000
const ACCESSIBILITY_RESOLUTION_DEG = ACCESSIBILITY_RESOLUTION_M / 111000

const selectedPoiCategory = ref('work')
const personalHomeLocation = ref(null)
const personalWorkLocation = ref(null)
const personalSelectionStep = ref('home')
const personalHint = ref('')
const activityPreferenceExpanded = ref(false)
const commuteModeExpanded = ref(false)
const activityPreferenceRef = ref(null)
const personalWeights = ref({
  education: 1 / 5,
  medical: 1 / 5,
  shopping: 1 / 5,
  catering: 1 / 5,
  recreation: 1 / 5
})
const personalResults = ref(null)
const personalLoading = ref(false)
const personalRouteCoords = ref([])
const showAccessiblePois = ref(false)
const accessiblePois = ref([])
const selectedCommuteMode = ref('foot')
const personalStayMinutes = ref(0)
const allowTransitTransfers = ref(false)
const radarChartCanvas = ref(null)
const isCalculating = ref(false)
const calculationMessage = ref('')
const progressPercentage = ref(0)
const progressStatus = ref('')
const accessibilityImage = ref('')
const accessibilityStats = ref(null)
const accessibilityBounds = ref(null)
const accessibilityData = ref(null)
const accessibilityActivityData = ref(null)
const accessibilityThresholdConfig = ref(null)
const personalSelectionMode = ref(false)
const selectedLocations = computed(() => personalLocationSelection?.selectedLocations?.value ?? [])
const hasDestination = computed(() => selectedLocations.value.some(loc => loc.type === 'work'))
const isSelectingLocations = computed(() => personalLocationSelection?.isSelectingLocations?.value ?? false)
const selectionConfirmed = computed(() => personalLocationSelection?.selectionConfirmed?.value ?? false)

const accessiblePoiCount = computed(() => {
  const fromResults = personalResults.value?.accessible_pois
  if (Array.isArray(fromResults) && fromResults.length > 0) {
    return fromResults.length
  }
  return accessiblePois.value?.length || 0
})

const hasAccessiblePoisToShow = computed(() => accessiblePoiCount.value > 0)

// 基于位置的新参数
const poiSubcategories = ref({})
const selectedSubcategory = ref('')
const locationTravelTime = ref(LOCATION_TRAVEL_TIME_DEFAULT)
const selectedLocationTransportMode = ref('bike')
const subcategoryLoaded = ref(false)
const subcategoryLoading = ref(false)

let progressInterval = null

const personalSelectionHint = computed(() => {
  if (!isSelectingLocations.value) return ''
  const type = personalLocationSelection?.currentSelectionType?.value ?? 'home'
  if (type === 'home') {
    return t('selectHomeOnMap')
  }
  if (type === 'work') {
    return t('selectWorkOnMap')
  }
  return ''
})

function syncPersonalLocationsFromSelection() {
  const home = selectedLocations.value.find((loc) => loc.type === 'home')
  const work = selectedLocations.value.find((loc) => loc.type === 'work')
  personalHomeLocation.value = home ? { lat: home.lat, lng: home.lng } : null
  personalWorkLocation.value = work ? { lat: work.lat, lng: work.lng } : null
}

watch(selectedLocations, syncPersonalLocationsFromSelection, { deep: true })
watch(selectionConfirmed, (confirmed) => {
  if (confirmed) syncPersonalLocationsFromSelection()
})

function applyPersonalWeights(weights) {
  personalWeights.value = { ...weights }
}

/** 计算前读取活动设置面板当前权重（由出行次数比例换算，无需先点「应用设置」） */
function resolvePersonalWeightsForCalculate() {
  const pref = activityPreferenceRef.value?.getWeights?.()
  if (pref && typeof pref === 'object') {
    personalWeights.value = { ...pref }
  }
  return personalWeights.value
}

function resolvePersonalTripCountsForCalculate() {
  const counts = activityPreferenceRef.value?.getTripCounts?.()
  if (counts && typeof counts === 'object') {
    return { ...counts }
  }
  return null
}

function getActivityLabel(activity) {
  const labels = {
    work: t('activityWork'),
    education: t('activityEducation'),
    medical: t('activityMedical'),
    shopping: t('activityShopping'),
    catering: t('activityCatering'),
    recreation: t('activityRecreation'),
    transport: t('activityTransport'),
    transportation_station: t('activityTransport')
  }
  return labels[activity] || activity
}

function getPoiColor(activity) {
  const colors = {
    'education': '#3498db',
    'medical': '#2ecc71',
    'shopping': '#e74c3c',
    'catering': '#c0392b',
    'recreation': '#9b59b6',
    'transport': '#f39c12'
  }
  return colors[activity] || '#999'
}

function getDetailScore(detail) {
  // 新格式：直接使用 raw_score
  return detail.raw_score || 0
}

async function fetchPoiSubcategories() {
  if (subcategoryLoading.value) return
  subcategoryLoading.value = true
  try {
    const cityParam = encodeURIComponent(props.selectedCity || '南京')
    const url = `http://127.0.0.1:5000/api/get_poi_subcategories?city=${cityParam}`
    console.log('[子类别] 正在请求:', url)
    const res = await fetch(url)
    console.log('[子类别] 响应状态:', res.status, res.statusText)
    if (!res.ok) {
      const text = await res.text()
      console.error('[子类别] HTTP 错误响应:', text.substring(0, 500))
      poiSubcategories.value = {}
      return
    }
    const json = await res.json()
    console.log('[子类别] 响应数据:', JSON.stringify(json).substring(0, 1000))
    if (json.success && json.subcategories) {
      poiSubcategories.value = json.subcategories
      console.log('[子类别] 加载成功，类别数量:', Object.keys(json.subcategories).length)
      console.log('[子类别] 当前选中类别:', selectedPoiCategory.value, '对应的子类别:', poiSubcategories.value[selectedPoiCategory.value])
    } else {
      console.warn('[子类别] API 返回失败:', json.error || json)
      poiSubcategories.value = {}
    }
  } catch (e) {
    console.error('[子类别] 请求异常:', e.message, e)
    poiSubcategories.value = {}
  } finally {
    subcategoryLoading.value = false
    subcategoryLoaded.value = true
  }
}

watch(() => selectedPoiCategory.value, () => {
  selectedSubcategory.value = ''
  poiSubcategories.value = {}
  subcategoryLoaded.value = false
  subcategoryLoading.value = false
  fetchPoiSubcategories()
})

watch(() => props.selectedCity, () => {
  selectedSubcategory.value = ''
  subcategoryLoaded.value = false
  poiSubcategories.value = {}
  accessibilityStats.value = null
  fetchPoiSubcategories()
})

// 组件挂载时主动加载子类别
onMounted(() => {
  fetchPoiSubcategories()
})

onUnmounted(() => {
  resetLocationProgress()
})

// 初次加载时获取子类别
fetchPoiSubcategories()

// 计算位置可达性
async function calculateLocationAccessibility() {
  beginLocationProgress(t('waitingServer'))
  accessibilityStats.value = null

  try {
    const response = await fetch('http://127.0.0.1:5000/api/calculate_accessibility', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        resolution: ACCESSIBILITY_RESOLUTION_DEG,
        group_config: {
          poi_category: selectedPoiCategory.value,
          subcategory: selectedSubcategory.value,
          transport_mode: selectedLocationTransportMode.value,
          travel_time: locationTravelTime.value
        },
        city: props.selectedCity
      })
    })

    const data = await response.json()
    if (data.success) {
      startLocationProgressPolling('/api/get_progress', {
        initialStatus: t('calcStarted'),
        onComplete: async () => {
          await fetchAccessibilityMap()
        },
        onError: (err) => {
          failLocationProgress(`${t('calcFailed')}: ${err?.message || t('calcFailed')}`)
        }
      })
    } else {
      failLocationProgress(t('calcStartFailed') + ': ' + (data.message || t('calcFailed')))
    }
  } catch (e) {
    failLocationProgress(t('requestFailed'))
  }
}

function startLocationSelection() {
  personalLocationSelection?.startLocationSelection?.()
}

function confirmLocationSelection() {
  personalLocationSelection?.confirmLocationSelection?.()
  emit('personal-locations-updated', selectedLocations.value)
}

function prepareMapForPersonalSelection() {
  personalSelectionMode.value = true
}

function setPersonalSelectionMode(enabled) {
  personalSelectionMode.value = enabled
}

// 辅助函数 - 计算两点之间距离（米）
function getDistanceMeters(lat1, lng1, lat2, lng2) {
  const R = 6371000
  const dLat = (lat2 - lat1) * Math.PI / 180
  const dLng = (lng2 - lng1) * Math.PI / 180
  const a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
            Math.sin(dLng / 2) * Math.sin(dLng / 2)
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a))
  return R * c
}

function clearPersonalSelection() {
  personalHomeLocation.value = null
  personalWorkLocation.value = null
  personalSelectionStep.value = 'home'
  personalSelectionMode.value = false
  personalResults.value = null
  personalRouteCoords.value = []
  accessiblePois.value = []
  showAccessiblePois.value = false
  emit('toggle-accessible-pois', false)
  personalHint.value = ''
  personalLocationSelection?.clearPersonalLocations?.()


  resetLocationProgress()
  accessibilityStats.value = null

  // 通知父组件清除地图图层
  emit('clear-accessibility-layer')
}

/** 地图刷新：恢复参数默认值并清空结果 */
function resetOnMapRefresh() {
  clearPersonalSelection()
  personalLoading.value = false
  resetLocationProgress()
  selectedPoiCategory.value = 'work'
  personalWeights.value = {
    education: 1 / 5,
    medical: 1 / 5,
    shopping: 1 / 5,
    catering: 1 / 5,
    recreation: 1 / 5
  }
  selectedCommuteMode.value = 'foot'
  personalStayMinutes.value = 0
  allowTransitTransfers.value = false
  locationTravelTime.value = LOCATION_TRAVEL_TIME_DEFAULT
  selectedLocationTransportMode.value = 'bike'
  selectedSubcategory.value = ''
  activityPreferenceExpanded.value = false
  commuteModeExpanded.value = false
  activityPreferenceRef.value?.resetToDefault?.()
  emit('clear-accessibility-layer')
  emit('toggle-accessible-pois', false)
}

/** 切换城市等场景：仅清除计算结果，保留参数设置 */
function clearAnalysisResults() {
  personalResults.value = null
  personalRouteCoords.value = []
  accessiblePois.value = []
  showAccessiblePois.value = false
  personalLoading.value = false
  resetLocationProgress()
  accessibilityStats.value = null
  emit('clear-accessibility-layer')
  emit('toggle-accessible-pois', false)
}

// 切换可达POI显示
function toggleAccessiblePois() {
  showAccessiblePois.value = !showAccessiblePois.value
  emit('toggle-accessible-pois', showAccessiblePois.value)
}

function hideAccessiblePoisOnMap() {
  showAccessiblePois.value = false
  emit('toggle-accessible-pois', false)
}

// 计算个人可达性
async function calculatePersonalAccessibility() {

  const homeLocations = selectedLocations.value.filter(loc => loc.type === 'home')
  if (homeLocations.length === 0) {
    alert(t('selectHomeFirst'))
    return
  }

  personalLoading.value = true
  personalResults.value = null
  personalRouteCoords.value = []
  accessiblePois.value = []
  showAccessiblePois.value = false
  emit('clear-accessibility-layer')
  emit('toggle-accessible-pois', false)

  try {
    resolvePersonalWeightsForCalculate()
    const tripCounts = resolvePersonalTripCountsForCalculate()

    console.log('发送请求时的权重:', JSON.stringify(personalWeights.value))
    console.log('发送请求时的出行次数:', JSON.stringify(tripCounts))

    const actualWeights = personalWeights.value

    const payload = {
      locations: selectedLocations.value,
      travel_time: locationTravelTime.value,
      city: props.selectedCity || '南京',
      commute_mode: selectedCommuteMode.value,
      stay_time_min: hasDestination.value ? Number(personalStayMinutes.value) : 0,
      allow_transit_transfers: allowTransitTransfers.value,
      trip_counts: tripCounts,
      weights: {
        education: Number(actualWeights.education),
        medical: Number(actualWeights.medical),
        shopping: Number(actualWeights.shopping),
        catering: Number(actualWeights.catering),
        recreation: Number(actualWeights.recreation)
      }
    }

    const res = await fetch('http://127.0.0.1:5000/api/calculate_personal_accessibility', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })

    const data = await res.json()

    if (data.success) {
      personalResults.value = data
      const routeCoords =
        data.activity_space?.commute_route ||
        data.commute?.route_coords ||
        data.activity_spaces?.[0]?.commute_route
      if (Array.isArray(routeCoords) && routeCoords.length >= 2) {
        personalRouteCoords.value = routeCoords
      } else {
        personalRouteCoords.value = []
      }
      // 发送活动空间数据和可达POI给父组件，用于显示椭圆和POI
      emit('accessibility-result-ready', {
        activity_space: data.activity_space,
        accessible_pois: data.accessible_pois
      })

      accessiblePois.value = data.accessible_pois || []
      hideAccessiblePoisOnMap()

      nextTick(() => {
        drawRadarChart(data.radar_chart)
      })
    } else {
      alert(t.text(data.message) || t('calcFailed'))
    }
  } catch (e) {
    console.error('计算个人可达性失败:', e)
    alert(t('calcNetworkError'))
  } finally {
    personalLoading.value = false
  }
}

watch(inject('locale'), () => drawRadarChart(personalResults.value?.radar_chart), { flush: 'post' })

function drawRadarChart(radarData) {
  if (!radarChartCanvas.value || !radarData) return

  const canvas = radarChartCanvas.value
  const ctx = canvas.getContext('2d')
  const width = canvas.width
  const height = canvas.height
  const centerX = width / 2
  const centerY = height / 2
  const radius = Math.min(width, height) / 2 - 40

  ctx.clearRect(0, 0, width, height)

  const labels = (radarData.labels || []).map(label => t.text(label))
  const values = radarData.datasets?.[0]?.data || []
  const numAxes = labels.length
  if (numAxes === 0) return

  const maxValue = Math.max(...values, 0.01)
  const angleStep = (2 * Math.PI) / numAxes

  ctx.strokeStyle = '#e0e0e0'
  ctx.lineWidth = 1
  for (let level = 0.2; level <= 1; level += 0.2) {
    ctx.beginPath()
    for (let i = 0; i <= numAxes; i++) {
      const angle = i * angleStep - Math.PI / 2
      const r = radius * level
      const x = centerX + r * Math.cos(angle)
      const y = centerY + r * Math.sin(angle)
      if (i === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    }
    ctx.closePath()
    ctx.stroke()
  }

  ctx.strokeStyle = '#ccc'
  for (let i = 0; i < numAxes; i++) {
    const angle = i * angleStep - Math.PI / 2
    ctx.beginPath()
    ctx.moveTo(centerX, centerY)
    ctx.lineTo(centerX + radius * Math.cos(angle), centerY + radius * Math.sin(angle))
    ctx.stroke()
  }

  ctx.beginPath()
  for (let i = 0; i < numAxes; i++) {
    const value = (values[i] || 0) / maxValue
    const angle = i * angleStep - Math.PI / 2
    const x = centerX + radius * value * Math.cos(angle)
    const y = centerY + radius * value * Math.sin(angle)
    if (i === 0) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
  }
  ctx.closePath()
  ctx.fillStyle = 'rgba(64, 158, 255, 0.3)'
  ctx.fill()
  ctx.strokeStyle = '#409eff'
  ctx.lineWidth = 2
  ctx.stroke()

  for (let i = 0; i < numAxes; i++) {
    const value = (values[i] || 0) / maxValue
    const angle = i * angleStep - Math.PI / 2
    const x = centerX + radius * value * Math.cos(angle)
    const y = centerY + radius * value * Math.sin(angle)
    ctx.beginPath()
    ctx.arc(x, y, 4, 0, 2 * Math.PI)
    ctx.fillStyle = '#409eff'
    ctx.fill()
  }

  ctx.fillStyle = '#333'
  ctx.font = '12px sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (let i = 0; i < numAxes; i++) {
    const angle = i * angleStep - Math.PI / 2
    const labelRadius = radius + 25
    const x = centerX + labelRadius * Math.cos(angle)
    const y = centerY + labelRadius * Math.sin(angle)
    const label = labels[i]
    const halfWidth = Math.min(ctx.measureText(label).width / 2, width / 2 - 4)
    ctx.fillText(label, Math.max(halfWidth + 2, Math.min(width - halfWidth - 2, x)), y, width - 4)
  }

  ctx.font = '10px sans-serif'
  ctx.fillStyle = '#999'
  for (let level = 0.2; level <= 1; level += 0.2) {
    const val = (maxValue * level).toFixed(2)
    const angle = -Math.PI / 2
    const r = radius * level
    const x = centerX + r * Math.cos(angle) - 25
    const y = centerY + r * Math.sin(angle)
    ctx.textAlign = 'right'
    ctx.fillText(val, x, y)
  }
}

defineExpose({
  personalSelectionMode,
  personalSelectionStep,
  personalHomeLocation,
  personalWorkLocation,
  personalRouteCoords,
  personalResults,
  showAccessiblePois,
  accessiblePois,
  getPoiColor,
  setPersonalSelectionMode,
  prepareMapForPersonalSelection,
  isSelectingLocations,
  selectedLocations,
  selectionConfirmed,
  startLocationSelection,
  confirmLocationSelection,
  resetOnMapRefresh,
  clearAnalysisResults
})
</script>

<template>
  <div class="individual-accessibility">
    <!-- 基于位置（城市低碳出行分析） -->
    <div v-if="showGovernmentPanel" class="section location-based-section">
          <div class="sub-section location-poi-picker">
            <h3>{{ t('selectPoiType') }}</h3>
            <select v-model="selectedPoiCategory">
              <option value="work">{{ t('activityWork') }}</option>
              <option value="education">{{ t('activityEducation') }}</option>
              <option value="medical">{{ t('activityMedical') }}</option>
              <option value="shopping">{{ t('activityShopping') }}</option>
              <option value="catering">{{ t('activityCatering') }}</option>
              <option value="recreation">{{ t('activityRecreation') }}</option>
              <option value="transportation_station">{{ t('activityTransport') }}</option>
            </select>
          </div>

          <!-- 子类别选择 -->
          <div class="sub-section location-poi-picker">
            <h3>{{ t('selectSubcategory') }}</h3>
            <div v-if="subcategoryLoading" class="subcategory-loading">{{ t('loading') }}</div>
            <div v-else-if="!subcategoryLoaded || Object.keys(poiSubcategories).length === 0" class="subcategory-loading">{{ t('noSubcategories') }}</div>
            <div v-else>
              <select v-model="selectedSubcategory" class="subcategory-select">
                <option value="">{{ t('allPois') }}</option>
                <template v-if="poiSubcategories[selectedPoiCategory] && poiSubcategories[selectedPoiCategory].subcategories">
                  <option
                    v-for="(cnt, sub) in poiSubcategories[selectedPoiCategory].subcategories"
                    :key="sub"
                    :value="sub"
                  >
                    {{ t.text(sub) }}
                  </option>
                </template>
              </select>
            </div>
          </div>

          <!-- 分钟生活圈 -->
          <div class="travel-time-input-horizontal location-slider">
            <input
              type="number"
              v-model.number="locationTravelTime"
              :min="TRAVEL_TIME_MIN"
              :max="TRAVEL_TIME_MAX"
              :step="TRAVEL_TIME_STEP"
              @change="onLocationTravelTimeInput"
              @blur="onLocationTravelTimeInput"
            />
            <span class="travel-time-label">{{ t('minuteLivingCircle') }}</span>
          </div>

          <!-- 交通方式选择 -->
          <div class="commute-mode-section">
            <h3>{{ t('transportMode') }}</h3>
            <div class="commute-mode-options">
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedLocationTransportMode" value="foot" />
                <span>{{ t('foot') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedLocationTransportMode" value="bike" />
                <span>{{ t('bike') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedLocationTransportMode" value="subway" />
                <span>{{ t('subway') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedLocationTransportMode" value="bus" />
                <span>{{ t('bus') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedLocationTransportMode" value="drive" />
                <span>{{ t('drive') }}</span>
              </label>
            </div>
          </div>

          <button
            class="calculate-btn"
            @click="calculateLocationAccessibility"
            :disabled="isCalculatingLocation"
          >
            {{ isCalculatingLocation ? t('calculating') : t('calculateLocationAccessibility') }}
          </button>
          <AnalysisProgressBar
            v-if="isCalculatingLocation"
            :progress="locationProgress"
            :status="locationProgressStatus"
          />

          <div v-if="accessibilityStats" class="location-stats-panel stats-panel">
            <h3>{{ t('accessibilityStats') }}</h3>
            <div class="stats-grid">
              <div class="stat-item">
                <span class="stat-label">{{ t('statMin') }}</span>
                <span class="stat-value">{{ formatLocationStatValue(accessibilityStats.min) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">{{ t('statMax') }}</span>
                <span class="stat-value">{{ formatLocationStatValue(accessibilityStats.max) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">{{ t('statMean') }}</span>
                <span class="stat-value">{{ formatLocationStatValue(accessibilityStats.mean) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">{{ t('statMedian') }}</span>
                <span class="stat-value">{{ formatLocationStatValue(accessibilityStats.median) }}</span>
              </div>
            </div>
          </div>
    </div>

    <!-- 基于个人（个人服务出行） -->
    <div v-if="showPersonalPanel" class="section personal-based-section">
          <!-- 位置选择区域 -->
          <PersonalLocationSelection @pan-to-location="emit('pan-to-location', $event)" />

          <div class="travel-time-input-horizontal">
            <input
              type="number"
              v-model.number="locationTravelTime"
              :min="TRAVEL_TIME_MIN"
              :max="TRAVEL_TIME_MAX"
              :step="TRAVEL_TIME_STEP"
              @change="onLocationTravelTimeInput"
              @blur="onLocationTravelTimeInput"
            />
            <span class="travel-time-label">{{ t(hasDestination ? 'anchorTimeBudget' : 'minuteLivingCircle') }}</span>
          </div>

          <label v-if="hasDestination" class="travel-time-input-horizontal">
            <input v-model.number="personalStayMinutes" type="number" min="0" step="1" />
            <span class="travel-time-label">{{ t('anchorStayMinutes') }}</span>
          </label>
          <!-- 活动设置 -->
          <div class="collapsible-section inner">
            <div class="collapsible-header" @click="activityPreferenceExpanded = !activityPreferenceExpanded">
              <span>{{ t('activityPreference') }}</span>
              <span class="collapse-icon">{{ activityPreferenceExpanded ? '▼' : '▶' }}</span>
            </div>
            <div v-show="activityPreferenceExpanded" class="collapsible-content">
              <ActivityPreference
                ref="activityPreferenceRef"
                @apply="applyPersonalWeights"
              />
            </div>
          </div>

          <!-- 交通方式选择 -->
          <div class="collapsible-section inner">
            <div class="collapsible-header" @click="commuteModeExpanded = !commuteModeExpanded">
              <span>{{ t('transportMode') }}</span>
              <span class="collapse-icon">{{ commuteModeExpanded ? '▼' : '▶' }}</span>
            </div>
            <div v-show="commuteModeExpanded" class="commute-mode-options">
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedCommuteMode" value="foot" />
                <span>{{ t('foot') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedCommuteMode" value="bike" />
                <span>{{ t('bike') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedCommuteMode" value="subway" />
                <span>{{ t('subway') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedCommuteMode" value="bus" />
                <span>{{ t('bus') }}</span>
              </label>
              <label class="commute-mode-option">
                <input type="radio" v-model="selectedCommuteMode" value="drive" />
                <span>{{ t('drive') }}</span>
              </label>
              <label v-if="hasDestination && ['subway', 'bus', 'drive'].includes(selectedCommuteMode)">
                <input type="checkbox" v-model="allowTransitTransfers" /> {{ t('ppaTransfers') }}
              </label>
            </div>
          </div>

          <button
            class="calculate-btn"
            @click="calculatePersonalAccessibility"
            :disabled="personalLoading || !selectionConfirmed || selectedLocations.filter(l => l.type === 'home').length === 0"
          >
            {{ personalLoading ? t('calculating') : t('calculateIndividualAccessibility') }}
          </button>
          <AnalysisProgressBar
            v-if="personalLoading"
            indeterminate
            :status="t('calculatingIndividualAccessibility')"
          />
    </div>

    <!-- 雷达图（个人服务出行结果） -->
    <div v-if="showPersonalPanel && personalResults && personalResults.radar_chart" class="radar-chart-container">
      <h4>{{ t('radarChart') }}</h4>
      <canvas ref="radarChartCanvas" width="280" height="280"></canvas>
    </div>

    <!-- 各维度得分详情（个人服务出行结果） -->
    <div v-if="showPersonalPanel && personalResults && personalResults.accessibility_details" class="accessibility-details">
      <h4>{{ t('dimensionScores') }}</h4>
      <div v-for="(detail, activity) in personalResults.accessibility_details" :key="activity" class="detail-row">
        <span class="detail-label">{{ getActivityLabel(activity) }}</span>
        <div class="detail-bar-container">
          <div class="detail-bar" :style="{ width: Math.min(getDetailScore(detail) / Math.max(...Object.values(personalResults.accessibility_details).map(d => getDetailScore(d)), 0.01) * 100, 100) + '%' }"></div>
        </div>
        <span class="detail-value">{{ formatLocationStatValue(getDetailScore(detail)) }}</span>
      </div>
    </div>

    <!-- 综合得分（个人服务出行结果） -->
    <div v-if="showPersonalPanel && personalResults" class="personal-results">
      <h4>{{ t('accessibilityResults') }}</h4>
      <div class="result-item highlight">
        <span>{{ t('overallScore') }}</span>
        <span class="score-value">{{ formatLocationStatValue(personalResults.overall_score) }}</span>
      </div>
    </div>

    <!-- 可达POI显示控制 -->
    <div v-if="showPersonalPanel && personalResults && hasAccessiblePoisToShow" class="poi-control-section">
      <button
        class="toggle-poi-btn"
        @click="toggleAccessiblePois"
      >
        {{ showAccessiblePois ? t('hideAccessiblePois') : t('showAccessiblePois') }}
        <span class="poi-count">({{ accessiblePoiCount }})</span>
      </button>
    </div>

    <!-- 重置选择 -->
    <button
      v-if="showPersonalPanel && selectionConfirmed"
      class="reset-btn"
      @click="clearPersonalSelection"
    >
      {{ t('clear') }}
    </button>

  </div>
</template>

<style scoped>
.module-section {
  margin: 6px 0;
  padding: 8px;
  background: #fafafa;
  border-radius: 6px;
  border: 1px solid #e8e8e8;
}
.module-section h2 {
  margin: 0;
  font-size: 16px;
  color: #303133;
  font-weight: 600;
}
.module-section h3 {
  margin: 8px 0;
  font-size: 16px;
  color: #606266;
}
.module-section .sub-section {
  margin: 8px 0;
}
.calculation-message {
  margin: 8px 0 0 0;
  font-size: 15px;
  color: #67c23a;
}

.location-stats-panel {
  margin-top: 12px;
}

.location-stats-panel h3 {
  font-size: 15px;
}

/* 位置选择相关样式 */
.location-selection-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.location-selection-section h3 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #606266;
}
.location-selection-buttons {
  display: flex;
  gap: 8px;
}
.start-selection-btn, .confirm-selection-btn {
  flex: 1;
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  font-size: 15px;
  font-weight: 500;
  transition: all 0.2s;
}
.start-selection-btn {
  background: linear-gradient(135deg, #409eff, #66b1ff);
  color: white;
}
.start-selection-btn:hover:not(:disabled) {
  background: linear-gradient(135deg, #66b1ff, #409eff);
  transform: translateY(-1px);
  box-shadow: 0 2px 8px rgba(64, 158, 255, 0.3);
}
.start-selection-btn:disabled {
  background: #c0c4cc;
  cursor: not-allowed;
}
.confirm-selection-btn {
  background: linear-gradient(135deg, #67c23a, #85ce61);
  color: white;
}
.confirm-selection-btn:hover:not(:disabled) {
  background: linear-gradient(135deg, #85ce61, #67c23a);
  transform: translateY(-1px);
  box-shadow: 0 2px 8px rgba(103, 194, 58, 0.3);
}
.confirm-selection-btn:disabled {
  background: #c0c4cc;
  cursor: not-allowed;
}
.location-type-selection {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  background: #f5f7fa;
  border-radius: 6px;
}
.type-label {
  font-size: 15px;
  color: #606266;
}
.type-buttons {
  display: flex;
  flex-wrap: nowrap;
  gap: 6px;
  width: 100%;
}
.type-btn {
  flex: 1;
  min-width: 0;
  padding: 6px 8px;
  background: white;
  color: #606266;
  border: 2px solid #e4e7ed;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: all 0.2s;
}
.type-btn:hover {
  border-color: #409eff;
  color: #409eff;
}
.type-btn.active {
  background: #409eff;
  color: white;
  border-color: #409eff;
}
.selected-locations-list {
  max-height: 200px;
  overflow-y: auto;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  padding: 8px;
  background: #fafafa;
}
.locations-list-title {
  font-size: 15px;
  color: #606266;
  margin-bottom: 8px;
  font-weight: 500;
}
.location-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  background: white;
  border-radius: 4px;
  margin-bottom: 6px;
  border: 1px solid #e4e7ed;
}
.location-item:last-child {
  margin-bottom: 0;
}
.location-type-icon {
  font-size: 16px;
}
.location-type-label {
  font-size: 15px;
  color: #303133;
  min-width: 80px;
}
.location-coords {
  flex: 1;
  font-size: 15px;
  color: #909399;
}
.remove-location-btn {
  width: 20px;
  height: 20px;
  background: #f56c6c;
  color: white;
  border: none;
  border-radius: 50%;
  cursor: pointer;
  font-size: 15px;
  line-height: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
.remove-location-btn:hover {
  background: #e64a4a;
}
.selection-confirmed-info {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  background: linear-gradient(135deg, #e8f8e8, #d4f4d4);
  border: 1px solid #67c23a;
  border-radius: 6px;
}
.confirmed-icon {
  font-size: 18px;
  color: #67c23a;
}
.confirmed-text {
  font-size: 15px;
  color: #303133;
}

/* 已选择群体信息 */
.confirmed-group-info {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: linear-gradient(135deg, #e8f4fd, #f0f7ff);
  border-radius: 6px;
  border: 1px solid #409eff;
}
.confirmed-group-info .group-label {
  font-size: 15px;
  color: #606266;
}
.confirmed-group-info .group-value {
  font-size: 15px;
  font-weight: 600;
  color: #409eff;
}

/* 选点流程步骤 */
.selection-flow {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: #f5f7fa;
  border-radius: 8px;
  margin-top: 8px;
}
.flow-step {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: white;
  border-radius: 6px;
  border: 2px solid #e4e7ed;
  transition: all 0.3s ease;
}
.flow-step.active {
  border-color: #409eff;
  background: #ecf5ff;
  box-shadow: 0 2px 8px rgba(64, 158, 255, 0.2);
}
.flow-step.completed {
  border-color: #67c23a;
  background: #f0f9eb;
}
.flow-step.disabled {
  opacity: 0.5;
  pointer-events: none;
}
.step-icon {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  font-size: 15px;
  font-weight: bold;
  background: #e4e7ed;
  color: #606266;
  flex-shrink: 0;
}
.flow-step.active .step-icon {
  background: #409eff;
  color: white;
}
.flow-step.completed .step-icon {
  background: #67c23a;
  color: white;
}
.step-text {
  flex: 1;
  font-size: 15px;
  color: #303133;
}
.step-status {
  font-size: 15px;
  color: #67c23a;
  font-weight: 500;
}
.step-wait {
  font-size: 15px;
  color: #909399;
  font-style: italic;
}

/* 选点提示 */
.selection-hint {
  margin-top: 8px;
  padding: 10px 14px;
  background: linear-gradient(135deg, #fff8e6, #fff3cc);
  border: 1px solid #ffb300;
  border-radius: 6px;
  font-size: 15px;
  color: #b37400;
  text-align: center;
}

.selection-status {
  margin-top: 8px;
  padding: 8px;
  background: #f0f9ff;
  border-radius: 4px;
  font-size: 15px;
}
.selection-status p {
  margin: 4px 0;
}
.personal-results {
  margin: 12px 0;
  padding: 12px;
  background: #f5f7fa;
  border-radius: 4px;
}
.personal-results h4 {
  margin: 0 0 8px 0;
  font-size: 16px;
}
.result-item {
  display: flex;
  justify-content: space-between;
  padding: 4px 0;
  font-size: 15px;
}
.reset-btn {
  padding: 6px 12px;
  background: #909399;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
  margin-top: 8px;
}
.reset-btn:hover {
  background: #a6a9ad;
}

/* 基于位置：POI 类型 / 子类别（字号与出行时间阈值、交通方式一致） */
.location-poi-picker {
  margin-bottom: 8px;
}
.location-poi-picker h3 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #606266;
}
.location-poi-picker select,
.location-poi-picker .subcategory-select {
  width: 100%;
  padding: 8px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  font-size: 15px;
  background: white;
  color: #606266;
}
.location-poi-picker .subcategory-loading {
  font-size: 15px;
  color: #909399;
  padding: 6px 0;
}

.subcategory-select {
  width: 100%;
  padding: 6px 10px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  font-size: 15px;
  background: white;
  color: #606266;
}
.subcategory-loading {
  font-size: 15px;
  color: #909399;
  padding: 6px 0;
}
.location-slider {
  margin: 12px 0;
}
.commute-mode-section {
  margin: 12px 0;
}
.commute-mode-section h3 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #606266;
}
.travel-time-input {
  margin: 12px 0;
}
.travel-time-input h3 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #606266;
}
.travel-time-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}
.travel-time-input input[type="number"] {
  flex: 1;
  min-width: 180px;
  padding: 6px 10px;
  font-size: 15px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  color: #303133;
}
.travel-time-input input[type="number"]:focus {
  outline: none;
  border-color: #409eff;
}
.travel-time-unit {
  font-size: 15px;
  color: #606266;
  flex-shrink: 0;
}

/* 横向布局的分钟生活圈 */
.travel-time-input-horizontal {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 12px 0;
}
.travel-time-input-horizontal h3 {
  margin: 0;
  font-size: 16px;
  color: #606266;
  flex-shrink: 0;
}
.travel-time-input-horizontal input[type="number"] {
  flex: 1;
  min-width: 80px;
  max-width: 120px;
  padding: 6px 10px;
  font-size: 15px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  color: #303133;
}
.travel-time-input-horizontal input[type="number"]:focus {
  outline: none;
  border-color: #409eff;
}
.travel-time-input-horizontal .travel-time-unit {
  font-size: 15px;
  color: #606266;
  flex-shrink: 0;
}

.collapsible-section {
  margin: 8px 0;
}
.collapsible-section.inner {
  margin: 8px 0;
}
.collapsible-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 10px;
  background: #f5f7fa;
  border-radius: 4px;
  cursor: pointer;
  font-size: 16px;
  color: #606266;
}
.collapsible-header h2 {
  margin: 0;
  font-size: 16px;
  color: #303133;
}
.collapsible-header:hover {
  background: #e4e7ed;
}
.collapse-icon {
  font-size: 15px;
}
.collapsible-content {
  padding: 12px;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-top: none;
  border-radius: 0 0 4px 4px;
}

.commute-mode-section {
  margin: 12px 0;
}
.commute-mode-section h3 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #606266;
}
.commute-mode-options {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
}
.commute-mode-option {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  background: #f5f7fa;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
}
.commute-mode-option:hover {
  background: #e4e7ed;
}
.commute-mode-option input {
  cursor: pointer;
}

.radar-chart-container {
  margin: 16px 0;
  text-align: center;
}
.radar-chart-container h4 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #303133;
}
.radar-chart-container canvas {
  max-width: 100%;
}

.accessibility-details {
  margin: 12px 0;
}
.accessibility-details h4 {
  margin: 0 0 8px 0;
  font-size: 16px;
  color: #303133;
}
.detail-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.detail-label {
  width: 70px;
  font-size: 15px;
  color: #606266;
}
.detail-bar-container {
  flex: 1;
  height: 8px;
  background: #e4e7ed;
  border-radius: 4px;
  overflow: hidden;
}
.detail-bar {
  height: 100%;
  background: linear-gradient(90deg, #409eff, #67c23a);
  border-radius: 4px;
  transition: width 0.3s;
}
.detail-value {
  width: 60px;
  text-align: right;
  font-size: 15px;
  color: #909399;
}

.poi-control-section {
  margin: 12px 0;
}
.toggle-poi-btn {
  width: 100%;
  padding: 10px 16px;
  background: linear-gradient(135deg, #67c23a, #85ce61);
  color: white;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  font-size: 15px;
  font-weight: 500;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
.toggle-poi-btn:hover {
  background: linear-gradient(135deg, #5daf34, #749d5a);
}
.poi-count {
  background: rgba(255, 255, 255, 0.25);
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 15px;
}

/* 交通方式对话框样式 */
.commute-dialog-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2000;
}
.commute-dialog {
  background: white;
  padding: 20px;
  border-radius: 8px;
  min-width: 300px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
}
.commute-dialog h3 {
  margin: 0 0 16px 0;
  font-size: 16px;
}
.commute-options {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.commute-option {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: 15px;
}
.commute-option input {
  cursor: pointer;
}
.dialog-buttons {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
.dialog-btn {
  padding: 8px 16px;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
}
.dialog-btn.confirm {
  background: #409eff;
  color: white;
}
.dialog-btn.confirm:hover {
  background: #66b1ff;
}
.dialog-btn.cancel {
  background: #909399;
  color: white;
}
.dialog-btn.cancel:hover {
  background: #a6a9ad;
}

</style>
