<script setup>
import { ref, computed, onMounted, onUnmounted, watch, provide, nextTick } from 'vue'
import IndividualAccessibility from './components/IndividualAccessibility.vue'
import Equity from './components/Equity.vue'
import CarbonBudget from './components/CarbonBudget.vue'
import MapVisualization from './components/MapVisualization.vue'
import ActivityTravelSimulation from './components/ActivityTravelSimulation.vue'
import DailyActivityRange from './components/DailyActivityRange.vue'
import Buttons from './components/Buttons.vue'
import { createTranslator } from './i18n.js'
import { createDailyActivitySchedule } from './composables/dailyActivitySchedule.js'
import {
  ensureCarbonBudgetForTravel as ensureCarbonBudgetCache,
  invalidateCarbonBudgetCache,
  markCarbonBudgetCache
} from './composables/carbonBudgetCache.js'
import '@/assets/css/budget-viewer.less'

const appLocale = ref('zh')
const t = createTranslator(appLocale)
watch(appLocale, (lang) => {
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en'
  document.title = t('appTitle')
}, { immediate: true })
provide('locale', appLocale)
provide('t', t)
const sidebarCollapsed = ref(false)

function onLocaleChange(next) {
  if (next !== 'zh' && next !== 'en') return
  appLocale.value = next
  try {
    localStorage.setItem('iatp-locale', next)
  } catch (_) {}
}

const accessibilityImage = ref('')
const accessibilityBounds = ref(null)
const accessibilityData = ref(null)
const accessibilityActivityData = ref(null)
const accessibilityThresholdConfig = ref(null)
const activitySpaceData = ref(null)  // 活动空间椭圆数据
const overlayOpacity = ref(0.9)

const carbonBudgetDisplayMode = ref('icb')

watch(carbonBudgetDisplayMode, (mode) => {
  if (mode === 'acc') carbonBudgetDisplayMode.value = 'icb'
})
const carbonBudgetResults = ref(null)
const carbonBudgetDistrict = ref(null)
const hasAccessibility = computed(() => !!accessibilityImage.value)
const hasICB = computed(() => {
  return (carbonBudgetDisplayMode.value === 'icb') ||
    (!!carbonBudgetResults.value && !!carbonBudgetResults.value.icb_raster)
})
const mapVisualizationRef = ref(null)
const equityRef = ref(null)
const carbonBudgetRef = ref(null)

const governmentAccessibilityRef = ref(null)

const personalSelectedLocations = ref([])
const personalIsSelectingLocations = ref(false)
const personalSelectionConfirmed = ref(false)
const personalCurrentSelectionType = ref('home')
const personalLocationHint = ref('')
const personalLocationLastClickTime = ref(0)

const homeSelectionMethod = ref(null)
const workSelectionMethod = ref(null)

function updatePersonalLocationHint() {
  const homeCount = personalSelectedLocations.value.filter(loc => loc.type === 'home').length
  const workCount = personalSelectedLocations.value.filter(loc => loc.type === 'work').length
  const hintParts = []
  if (homeCount > 0) hintParts.push(t('locationHintHomeCount', { n: homeCount }))
  if (workCount > 0) hintParts.push(t('locationHintWorkCount', { n: workCount }))
  personalLocationHint.value = hintParts.length
    ? `${hintParts.join(t('locationHintSeparator'))}${t('locationHintContinue')}`
    : ''
}

function startPersonalLocationSelection() {
  personalSelectedLocations.value = []
  personalCurrentSelectionType.value = 'home'
  personalLocationHint.value = ''
  personalIsSelectingLocations.value = true
  personalSelectionConfirmed.value = false
  homeSelectionMethod.value = null
  workSelectionMethod.value = null
  activityTravelPickMode.value = false
}

function confirmPersonalLocationSelection() {
  if (personalSelectedLocations.value.length === 0) {
    alert(t('selectAtLeastOne'))
    return
  }
  const hasHome = personalSelectedLocations.value.some(loc => loc.type === 'home')
  if (!hasHome) {
    alert(t('selectHomeAtLeast'))
    return
  }
  personalIsSelectingLocations.value = false
  personalSelectionConfirmed.value = true
  personalLocationHint.value = ''
}

function setPersonalCurrentSelectionType(type) {
  personalCurrentSelectionType.value = type
  updatePersonalLocationHint()
}

function removePersonalLocation(id) {
  const loc = personalSelectedLocations.value.find(l => l.id === id)
  if (loc) {

    if (loc.type === 'home') homeSelectionMethod.value = null
    if (loc.type === 'work') workSelectionMethod.value = null
  }
  personalSelectedLocations.value = personalSelectedLocations.value.filter(loc => loc.id !== id)
  updatePersonalLocationHint()
}

function clearPersonalLocationSelection() {
  personalSelectedLocations.value = []
  personalCurrentSelectionType.value = 'home'
  personalIsSelectingLocations.value = false
  personalSelectionConfirmed.value = false
  personalLocationHint.value = ''
  homeSelectionMethod.value = null
  workSelectionMethod.value = null
}

function addPersonalLocation(lat, lng, type, method) {
  const methodRef = type === 'home' ? homeSelectionMethod : workSelectionMethod

  if (methodRef.value && methodRef.value !== method) return false

  personalSelectedLocations.value = personalSelectedLocations.value.filter(loc => loc.type !== type)
  personalSelectedLocations.value.push({ lat, lng, type, id: Date.now() })

  methodRef.value = method
  updatePersonalLocationHint()
  return true
}

function onPersonalLocationMapClick({ lat, lng }) {
  if (!personalIsSelectingLocations.value || personalSelectionConfirmed.value) return
  const type = personalCurrentSelectionType.value
  const methodRef = type === 'home' ? homeSelectionMethod : workSelectionMethod

  if (methodRef.value === 'search') return
  const now = Date.now()
  if (now - personalLocationLastClickTime.value < 500) return
  personalLocationLastClickTime.value = now
  addPersonalLocation(lat, lng, type, 'map')
}

provide('personalLocationSelection', {
  selectedLocations: personalSelectedLocations,
  isSelectingLocations: personalIsSelectingLocations,
  selectionConfirmed: personalSelectionConfirmed,
  currentSelectionType: personalCurrentSelectionType,
  locationHint: personalLocationHint,
  homeSelectionMethod: homeSelectionMethod,
  workSelectionMethod: workSelectionMethod,
  startLocationSelection: startPersonalLocationSelection,
  confirmLocationSelection: confirmPersonalLocationSelection,
  setCurrentSelectionType: setPersonalCurrentSelectionType,
  removeLocation: removePersonalLocation,
  clearPersonalLocations: clearPersonalLocationSelection,
  addLocation: addPersonalLocation
})

const fairnessResults = ref(null)
const equityImage = ref('')
const odiImage = ref('')
const equityBounds = ref(null)
const equityData = ref(null)
const equityViewMode = ref('cluster')
const gdpViewAvailable = ref(false)
const populationViewAvailable = ref(false)
const mapLayerMode = ref('accessibility')
const spatialCorrelationLoading = ref(false)

provide('carbonBudgetResults', carbonBudgetResults)
provide('carbonBudgetDisplayMode', carbonBudgetDisplayMode)
provide('carbonBudgetDistrict', carbonBudgetDistrict)
provide('prepareMapForFeature', prepareMapForFeature)

async function ensureCarbonBudgetForTravel() {
  return ensureCarbonBudgetCache({
    city: selectedCity.value,
    carbonBudgetResults
  })
}
provide('ensureCarbonBudgetForTravel', ensureCarbonBudgetForTravel)

const activeKeys = ref([])
const isActive = (k) => activeKeys.value.includes(k)
function toggleFeature(k) {
  if (isActive(k)) {
    activeKeys.value = activeKeys.value.filter(x => x !== k)
  } else {
    activeKeys.value = [...activeKeys.value, k]
    if (k === 'trajectory') {
      ensureCarbonBudgetForTravel()
    }
  }
}

const selectedCity = ref('南京')
provide('selectedCity', selectedCity)

/** 刷新/程序改城市时跳过 watch 内的二次 handleMapRefresh */
const suppressCityChangeRefresh = ref(false)

const dailyActivitySchedule = createDailyActivitySchedule(t)
provide('dailyActivitySchedule', dailyActivitySchedule)

/** 平台主导航：我的活动-出行规划 | 城市低碳出行分析 */
const platformNavMode = ref('personal')
const PERSONAL_FEATURE_KEYS = ['dailyRange', 'trajectory']
const GOVERNMENT_FEATURE_KEYS = ['accessibility', 'carbon', 'fairness']

function setPlatformNavMode(mode) {
  if (mode !== 'personal' && mode !== 'government') return
  platformNavMode.value = mode
  const defaults = mode === 'personal' ? PERSONAL_FEATURE_KEYS : GOVERNMENT_FEATURE_KEYS
  activeKeys.value = defaults.filter((k) => activeKeys.value.includes(k)).length
    ? activeKeys.value.filter((k) => defaults.includes(k))
    : [...defaults]
}

const mapReady = ref(true)

const activityTravelSimulationRef = ref(null)
const activityTravelPickMode = ref(false)
const activityTravelPickHint = ref('')
const activityTravelMarkers = ref([])
const activityTravelRecommendRoutes = ref([])

function onEnableActivityTravelPick(payload) {
  dailyRangePickMode.value = false
  activityTravelPickMode.value = true
  activityTravelPickHint.value = payload?.hint || t('mapPickActivityLocation')
}

function onDisableActivityTravelPick() {
  activityTravelPickMode.value = false
}

function onActivityTravelMapPick({ lat, lng }) {
  const result = dailyActivitySchedule.applyMapPick({ lat, lng })
  if (result) {
    onPanToLocation({ lat, lng, zoom: 14 })
    activityTravelPickMode.value = false
    if (result.kind === 'home') {
      activityTravelSimulationRef.value?.onHomeMapPicked?.()
    }
  }
}

function onUpdateActivityTravelMarkers(points) {
  activityTravelMarkers.value = Array.isArray(points) ? points : []
}

function onUpdateRecommendRoutes(routes) {
  activityTravelRecommendRoutes.value = Array.isArray(routes) ? routes : []
}

const dailyActivityRangeRef = ref(null)
const dailyRangePickMode = ref(false)
const dailyRangePickHint = ref('')
const activityRangeMarkers = ref([])
const activityRangePolygons = ref([])
const activityRangePois = ref([])
const activityRangeTextSummary = ref('')

function onUpdateActivityRangeMarkers(markers) {
  activityRangeMarkers.value = Array.isArray(markers) ? markers : []
}
function onUpdateActivityRangePolygons(polygons) {
  activityRangePolygons.value = Array.isArray(polygons) ? polygons : []
}
function onUpdateActivityRangePois(pois) {
  activityRangePois.value = Array.isArray(pois) ? pois : []
}
function onUpdateActivityRangeTextSummary(summary) {
  activityRangeTextSummary.value = summary || ''
}

function onEnableDailyRangePick(payload) {
  activityTravelPickMode.value = false
  dailyRangePickMode.value = true
  dailyRangePickHint.value = payload?.hint || t('mapPickActivityLocation')
}

function onDisableDailyRangePick() {
  dailyRangePickMode.value = false
}

function onDailyRangeMapPick({ lat, lng }) {
  dailyActivityRangeRef.value?.applyMapPick?.({ lat, lng })
}

function onPanToLocation({ lat, lng, zoom }) {
  if (mapVisualizationRef.value?.panTo) {
    mapVisualizationRef.value.panTo(lat, lng, zoom)
  }
}

const cityCoordinates = {
  '南京': {
    center: [32.06, 118.79],
    zoom: 12,
    bounds: { south: 31.14, north: 32.61, west: 118.22, east: 119.33 }
  },
  '武汉': {
    center: [30.59, 114.31],
    zoom: 11,
    bounds: { south: 29.97, north: 31.37, west: 113.69, east: 115.07 }
  },
  '北京': {
    center: [39.90, 116.41],
    zoom: 11,
    bounds: { south: 39.44, north: 41.05, west: 115.42, east: 117.50 }
  },
  '上海': {
    center: [31.23, 121.47],
    zoom: 11,
    bounds: { south: 30.68, north: 31.88, west: 120.85, east: 122.00 }
  }
}

watch(selectedCity, (newCity) => {
  if (suppressCityChangeRefresh.value) return
  invalidateCarbonBudgetCache()
  if (cityCoordinates[newCity]) {
    const coords = cityCoordinates[newCity]

    handleMapRefresh({ resetParamsToInitial: false })

    setTimeout(() => {
      onPanToLocation({
        lat: coords.center[0],
        lng: coords.center[1],
        zoom: coords.zoom
      })
    }, 100)
  }
})

onMounted(() => {
  try {
    const savedLocale = localStorage.getItem('iatp-locale')
    if (savedLocale === 'zh' || savedLocale === 'en') {
      appLocale.value = savedLocale
    }
    const savedNav = localStorage.getItem('platform-nav-mode')
    if (savedNav === 'personal' || savedNav === 'government') {
      platformNavMode.value = savedNav
    }
    const saved = localStorage.getItem('feature-active-keys')
    const parsed = saved ? JSON.parse(saved) : null
    const defaults =
      platformNavMode.value === 'personal' ? PERSONAL_FEATURE_KEYS : GOVERNMENT_FEATURE_KEYS
    activeKeys.value = Array.isArray(parsed)
      ? parsed.filter((k) => k !== 'accessibilityParams' && defaults.includes(k))
      : [...defaults]
    if (!activeKeys.value.length) activeKeys.value = [...defaults]
    // TEMP demo: 信令用户 0032，截图后删除
    if (new URLSearchParams(window.location.search).get('demo') === '0032') {
      platformNavMode.value = 'personal'
      activeKeys.value = ['dailyRange']
    }
  } catch (_) {
    activeKeys.value = [...PERSONAL_FEATURE_KEYS]
  }
  document.addEventListener('click', onDocumentClickCloseExportMenu)
})

watch(platformNavMode, (val) => {
  try {
    localStorage.setItem('platform-nav-mode', val)
  } catch (_) {}
})

watch(activeKeys, (keys) => {
  try {
    localStorage.setItem('feature-active-keys', JSON.stringify(keys))
  } catch (_) {}
  if (!keys.includes('dailyRange') && dailyRangePickMode.value) {
    dailyRangePickMode.value = false
    if (!activityTravelPickMode.value) {
      dailyActivityRangeRef.value?.cancelMapPick?.()
    }
  }
  if (!keys.includes('trajectory') && activityTravelPickMode.value) {
    activityTravelPickMode.value = false
    if (!dailyRangePickMode.value) {
      activityTravelSimulationRef.value?.cancelMapPick?.()
    }
  }
}, { deep: true })

watch(appLocale, () => {
  updatePersonalLocationHint()
  if (activityTravelPickMode.value) {
    const pickingHome = dailyActivitySchedule?.isHomeMapPickActive?.value
    activityTravelPickHint.value = pickingHome
      ? t('mapPickResidenceLocation')
      : t('mapPickActivityLocation')
  }
  if (dailyRangePickMode.value) {
    dailyRangePickHint.value = t('mapPickActivityLocation')
  }
})

function clearAccessibilityLayer() {
  accessibilityImage.value = ''
  accessibilityBounds.value = null
  accessibilityData.value = null
  accessibilityActivityData.value = null
  accessibilityThresholdConfig.value = null
  activitySpaceData.value = null
  accessiblePois.value = []
  showAccessiblePois.value = false
}

// 计算结果联动：首次获得 ICB 或重新跑完「个人碳预算」时默认显示 ICB；
// 勿在仅刷新结果时覆盖用户已选的 acc 图层。
watch(() => carbonBudgetResults.value, (val, oldVal) => {
  if (!val?.icb_raster) return
  markCarbonBudgetCache(val, selectedCity.value)
  const mode = carbonBudgetDisplayMode.value
  const icbRerun =
    val.last_calculated &&
    val.last_calculated !== oldVal?.last_calculated
  if (mode === 'min_cb') {
    if (!icbRerun) return
  }
  if (!oldVal?.icb_raster || icbRerun) {
    carbonBudgetDisplayMode.value = 'icb'
    carbonBudgetDistrict.value = '全部区域'
  }
}, { immediate: true })

function prepareMapForFeature(feature, options = {}) {
  const resetView = options.resetView !== false
  const keepAccessibility = options.keepAccessibility === true

  if (!keepAccessibility) {
    accessibilityImage.value = ''
    accessibilityBounds.value = null
    accessibilityData.value = null
    accessibilityActivityData.value = null
    accessibilityThresholdConfig.value = null
  }

  carbonBudgetResults.value = null
  carbonBudgetDistrict.value = null

  fairnessResults.value = null
  equityImage.value = ''
  odiImage.value = ''
  equityBounds.value = null
  equityData.value = null
  equityViewMode.value = 'cluster'
  mapLayerMode.value = 'accessibility'

  if (mapVisualizationRef.value?.resetToInitialState) {
    mapVisualizationRef.value.resetToInitialState({
      resetView
    })
  }
}

function prepareMapForPersonalSelection() {
  // 选点状态由 startPersonalLocationSelection 统一管理
}

function onPersonalMapClick({ lat, lng }) {
  if (personalIsSelectingLocations.value) {
    onPersonalLocationMapClick({ lat, lng })
    return
  }
  if (platformNavMode.value === 'government' && governmentAccessibilityRef.value?.onPersonalMapClick) {
    governmentAccessibilityRef.value.onPersonalMapClick({ lat, lng })
  }
}

// 刷新地图 - 重置到初始状态（地图 + 各模块参数）
function handleMapRefresh(options = {}) {
  const resetParamsToInitial = options.resetParamsToInitial !== false


  mapReady.value = false


  accessibilityImage.value = ''
  accessibilityBounds.value = null
  accessibilityData.value = null
  accessibilityActivityData.value = null
  accessibilityThresholdConfig.value = null

  // 清除碳预算数据（后端仍保留缓存，出行推荐可自动恢复）
  carbonBudgetResults.value = null
  carbonBudgetDistrict.value = null
  carbonBudgetDisplayMode.value = 'icb'
  invalidateCarbonBudgetCache()


  equityImage.value = ''
  odiImage.value = ''
  equityBounds.value = null
  equityData.value = null
  equityViewMode.value = 'cluster'
  fairnessResults.value = null
  spatialCorrelationLoading.value = false
  gdpViewAvailable.value = false
  populationViewAvailable.value = false


  mapLayerMode.value = 'accessibility'
  overlayOpacity.value = 0.9

  if (resetParamsToInitial) {
    platformNavMode.value = 'personal'
    activeKeys.value = [...PERSONAL_FEATURE_KEYS]
    dailyActivitySchedule.resetToInitialState?.()

    suppressCityChangeRefresh.value = true
    selectedCity.value = '南京'
    suppressCityChangeRefresh.value = false
  }

  activityTravelPickMode.value = false
  dailyRangePickMode.value = false
  dailyActivityRangeRef.value?.cancelMapPick?.()
  if (resetParamsToInitial) {
    dailyActivityRangeRef.value?.resetOnMapRefresh?.()
  }

  activityTravelSimulationRef.value?.resetOnMapRefresh?.()
  activityTravelMarkers.value = []
  activityTravelRecommendRoutes.value = []
  activityTravelSimulationRef.value?.cancelMapPick?.()

  clearPersonalLocationSelection()
  if (resetParamsToInitial) {
    governmentAccessibilityRef.value?.resetOnMapRefresh?.()
    carbonBudgetRef.value?.resetOnMapRefresh?.()
    equityRef.value?.resetOnMapRefresh?.()
  } else {
    governmentAccessibilityRef.value?.clearAnalysisResults?.()
  }

  activitySpaceData.value = null
  accessiblePois.value = []
  showAccessiblePois.value = false
  activityRangeMarkers.value = []
  activityRangePolygons.value = []
  activityRangePois.value = []
  activityRangeTextSummary.value = ''

  nextTick(() => {
    if (mapVisualizationRef.value?.resetToInitialState) {
      mapVisualizationRef.value.resetToInitialState({
        resetView: true
      })
    }
    mapReady.value = true
  })
}

// 公平性组件更新处理
function onEquityUpdate({ key, value }) {
  switch (key) {
    case 'equityImage':
      equityImage.value = value
      break
    case 'equityBounds':
      equityBounds.value = value
      break
    case 'mapLayerMode':
      mapLayerMode.value = value
      break
  }
}

// 位置可达性计算开始处理
function onCalculateLocationStart() {
  prepareMapForFeature('accessibility')
  carbonBudgetDisplayMode.value = 'accessibility'
}

// 可达性计算结果准备好后更新状态
function onAccessibilityResultReady(result) {
  if (result.image) {
    accessibilityImage.value = result.image
  }
  if (result.bounds) {
    accessibilityBounds.value = result.bounds
  }
  if (result.threshold_config) {
    accessibilityThresholdConfig.value = result.threshold_config
  }
  if (result.transform) {
    accessibilityData.value = result.transform  // raster_data
  }
  if (result.activity_raster_data) {
    accessibilityActivityData.value = result.activity_raster_data
  }
  if (result.activity_space !== undefined) {
    activitySpaceData.value = result.activity_space
  }
  if (result.accessible_pois !== undefined) {
    accessiblePois.value = result.accessible_pois
  }
  if (result.show_accessible_pois !== undefined) {
    showAccessiblePois.value = result.show_accessible_pois
  } else if (result.accessible_pois !== undefined) {
    showAccessiblePois.value = false
  }
}

const personalSelectionMode = computed(() => {
  if (!personalIsSelectingLocations.value) return false
  const type = personalCurrentSelectionType.value
  const mRef = type === 'home' ? homeSelectionMethod : workSelectionMethod
  // 当前选点类型未被搜索锁定 → 允许地图选点
  return mRef.value !== 'search'
})
const personalSelectionHint = computed(() => {
  if (!personalIsSelectingLocations.value) return ''
  const type = personalCurrentSelectionType.value
  const mRef = type === 'home' ? homeSelectionMethod : workSelectionMethod
  const typeLabel = type === 'home' ? t('homeLocation') : t('workLocation')
  if (mRef.value === 'search') return t('mapHintSearchLocked', { type: typeLabel })
  if (mRef.value === 'map') return t('mapHintMapSelected', { type: typeLabel })
  return t('mapHintClickSelect', { type: typeLabel })
})
const personalHomeLocation = computed(() => null)
const personalWorkLocation = computed(() => null)
const personalRouteCoords = computed(() => [])
const personalResults = computed(() => null)
const showAccessiblePois = ref(false)
const accessiblePois = ref([])

function onToggleAccessiblePois(show) {
  showAccessiblePois.value = show
}

/** 当前是否有热力图图层可显示 */
const hasActiveHeatmap = computed(() =>
  !!accessibilityImage.value ||
  !!equityImage.value ||
  !!odiImage.value ||
  (!!carbonBudgetResults.value?.icb_raster &&
    ['icb', 'min_cb'].includes(carbonBudgetDisplayMode.value))
)

/** 浮层控制面板标题 */
const heatmapPanelTitle = computed(() => {
  if (mapLayerMode.value === 'equity') return t('equityView')
  if (mapLayerMode.value === 'odi') return t('spatialCorrView')
  if (carbonBudgetResults.value?.icb_raster &&
    ['icb', 'min_cb'].includes(carbonBudgetDisplayMode.value)) {
    return t('carbonBudgetView')
  }
  if (equityViewMode.value === 'gdp') return t('gwrGdpView')
  if (equityViewMode.value === 'population') return t('gwrPopView')
  if (accessibilityImage.value) return t('accessibilityView')
  return t('heatmapView')
})

const showCarbonBudgetModeButtons = computed(() =>
  mapLayerMode.value === 'accessibility' &&
  !!carbonBudgetResults.value?.icb_raster &&
  ['icb', 'min_cb'].includes(carbonBudgetDisplayMode.value)
)

const exportMenuOpen = ref(false)
const exportingHeatmap = ref(false)

function resolveHeatmapExportTarget() {
  if (mapLayerMode.value === 'equity' && equityImage.value) {
    return { layer: 'equity', mode: equityViewMode.value || 'cluster' }
  }
  if (
    carbonBudgetResults.value?.icb_raster &&
    ['icb', 'min_cb'].includes(carbonBudgetDisplayMode.value)
  ) {
    return { layer: 'carbon', mode: carbonBudgetDisplayMode.value }
  }
  if (accessibilityImage.value) {
    return { layer: 'accessibility', mode: 'default' }
  }
  return null
}

function toggleHeatmapExportMenu() {
  if (exportingHeatmap.value) return
  exportMenuOpen.value = !exportMenuOpen.value
}

async function exportHeatmap(format) {
  exportMenuOpen.value = false
  const target = resolveHeatmapExportTarget()
  if (!target) {
    alert(t('exportNoHeatmap'))
    return
  }
  exportingHeatmap.value = true
  try {
    const qs = new URLSearchParams({
      layer: target.layer,
      mode: target.mode || '',
      format,
      lang: appLocale.value || 'zh',
    })
    const res = await fetch(`http://127.0.0.1:5000/api/export_heatmap?${qs}`)
    const contentType = res.headers.get('Content-Type') || ''
    if (!res.ok) {
      let message = `HTTP ${res.status}`
      if (contentType.includes('application/json')) {
        const err = await res.json().catch(() => ({}))
        message = err.message || err.error || message
      }
      throw new Error(message)
    }
    if (contentType.includes('application/json')) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.message || err.error || t('exportFailed'))
    }
    const blob = await res.blob()
    const cd = res.headers.get('Content-Disposition') || ''
    let filename = format === 'shp' ? 'heatmap.zip' : 'heatmap.png'
    const m =
      /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(cd)
    if (m) {
      filename = decodeURIComponent((m[1] || m[2] || filename).trim())
    }
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e) {
    alert(`${t('exportFailed')}: ${t.text(e.message || e)}`)
  } finally {
    exportingHeatmap.value = false
  }
}

/** 热力图/碳预算视图浮层：可拖动 */
const heatmapOverlayRef = ref(null)
const heatmapPanelPos = ref({ left: null, top: null })
const heatmapPanelDragging = ref(false)
const heatmapPanelMoved = ref(false)
let heatmapPanelDragOffset = { x: 0, y: 0 }

const heatmapPanelStyle = computed(() => {
  if (heatmapPanelPos.value.left == null || heatmapPanelPos.value.top == null) {
    return undefined
  }
  return {
    left: `${heatmapPanelPos.value.left}px`,
    top: `${heatmapPanelPos.value.top}px`,
    right: 'auto',
    bottom: 'auto',
    transform: 'none',
  }
})

function onHeatmapPanelDragStart(e) {
  if (e.pointerType === 'mouse' && e.button !== 0) return
  const el = heatmapOverlayRef.value
  if (!el) return
  const parent = el.offsetParent || el.parentElement
  if (!parent) return
  const rect = el.getBoundingClientRect()
  const parentRect = parent.getBoundingClientRect()
  heatmapPanelDragOffset = {
    x: e.clientX - rect.left,
    y: e.clientY - rect.top,
  }
  heatmapPanelPos.value = {
    left: rect.left - parentRect.left,
    top: rect.top - parentRect.top,
  }
  heatmapPanelMoved.value = true
  heatmapPanelDragging.value = true
  try {
    e.currentTarget?.setPointerCapture?.(e.pointerId)
  } catch (_) { /* ignore */ }
  window.addEventListener('pointermove', onHeatmapPanelDragMove)
  window.addEventListener('pointerup', onHeatmapPanelDragEnd)
  window.addEventListener('pointercancel', onHeatmapPanelDragEnd)
  e.preventDefault()
}

function onHeatmapPanelDragMove(e) {
  if (!heatmapPanelDragging.value) return
  const el = heatmapOverlayRef.value
  if (!el) return
  const parent = el.offsetParent || el.parentElement
  if (!parent) return
  const parentRect = parent.getBoundingClientRect()
  const maxL = Math.max(0, parent.clientWidth - el.offsetWidth)
  const maxT = Math.max(0, parent.clientHeight - el.offsetHeight)
  let left = e.clientX - parentRect.left - heatmapPanelDragOffset.x
  let top = e.clientY - parentRect.top - heatmapPanelDragOffset.y
  left = Math.min(Math.max(0, left), maxL)
  top = Math.min(Math.max(0, top), maxT)
  heatmapPanelPos.value = { left, top }
}

function onHeatmapPanelDragEnd() {
  heatmapPanelDragging.value = false
  window.removeEventListener('pointermove', onHeatmapPanelDragMove)
  window.removeEventListener('pointerup', onHeatmapPanelDragEnd)
  window.removeEventListener('pointercancel', onHeatmapPanelDragEnd)
}

function onDocumentClickCloseExportMenu() {
  if (exportMenuOpen.value) exportMenuOpen.value = false
}

onUnmounted(() => {
  onHeatmapPanelDragEnd()
  document.removeEventListener('click', onDocumentClickCloseExportMenu)
})

const showEquityViewModeButtons = computed(() =>
  mapLayerMode.value === 'equity' && !!equityImage.value
)

function onNavbarSetPlatformMode(mode) {
  if (mode === 'personal' || mode === 'government') {
    setPlatformNavMode(mode)
  }
}

function onNavbarToggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
}
</script>

<template>
  <div class="app-shell">
    <Buttons
      :locale="appLocale"
      @update:locale="onLocaleChange"
      @set-platform-mode="onNavbarSetPlatformMode"
      @refresh-map="handleMapRefresh"
      @toggle-sidebar="onNavbarToggleSidebar"
    />

    <div class="app-container" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <div class="control-panel">
      <nav class="platform-nav" :aria-label="t('platformNav')">
        <button
          type="button"
          class="platform-nav-item"
          :class="{ active: platformNavMode === 'personal' }"
          @click="setPlatformNavMode('personal')"
        >
          {{ t('personalService') }}
        </button>
        <button
          type="button"
          class="platform-nav-item"
          :class="{ active: platformNavMode === 'government' }"
          @click="setPlatformNavMode('government')"
        >
          {{ t('governmentPlanning') }}
        </button>
      </nav>

      <div class="feature-list">
        <!-- 个人服务出行（v-show 保持挂载，切换模块时不中断进行中的任务） -->
        <div v-show="platformNavMode === 'personal'" class="platform-feature-group">
          <div class="feature-item daily-range-module" :class="{ active: isActive('dailyRange') }">
            <div class="feature-header" @click="toggleFeature('dailyRange')">
              {{ t('dailyActivityRange') }}
            </div>
            <div v-show="isActive('dailyRange')" class="feature-body">
              <DailyActivityRange
                ref="dailyActivityRangeRef"
                @update-activity-range-markers="onUpdateActivityRangeMarkers"
                @update-activity-range-polygons="onUpdateActivityRangePolygons"
                @update-activity-range-pois="onUpdateActivityRangePois"
                @update-text-summary="onUpdateActivityRangeTextSummary"
                @accessibility-result-ready="onAccessibilityResultReady"
                @toggle-accessible-pois="onToggleAccessiblePois"
                @enable-daily-range-pick="onEnableDailyRangePick"
                @disable-daily-range-pick="onDisableDailyRangePick"
                @pan-to-location="onPanToLocation"
              />
            </div>
          </div>

          <div class="feature-item trajectory-module" :class="{ active: isActive('trajectory') }">
            <div class="feature-header" @click="toggleFeature('trajectory')">
              {{ t('activityTravelSimulation') }}
            </div>
            <div v-show="isActive('trajectory')" class="feature-body">
              <ActivityTravelSimulation
                ref="activityTravelSimulationRef"
                @enable-map-pick="onEnableActivityTravelPick"
                @disable-map-pick="onDisableActivityTravelPick"
                @update-activity-travel-markers="onUpdateActivityTravelMarkers"
                @update-recommend-routes="onUpdateRecommendRoutes"
                @pan-to-location="onPanToLocation"
              />
            </div>
          </div>

        </div>

        <!-- 城市低碳出行分析（v-show 保持挂载，切换模块时不中断进行中的任务） -->
        <div v-show="platformNavMode === 'government'" class="platform-feature-group">
          <div class="feature-item accessibility-module" :class="{ active: isActive('accessibility') }">
            <div class="feature-header" @click="toggleFeature('accessibility')">
              {{ t('accessibilityAnalysis') }}
            </div>
            <div v-show="isActive('accessibility')" class="feature-body">
              <div class="section">
                <h2>{{ t('selectCity') }}</h2>
                <select v-model="selectedCity">
                  <option value="南京">{{ t.place('南京') }}</option>
                  <option value="武汉">{{ t.place('武汉') }}</option>
                  <option value="北京">{{ t.place('北京') }}</option>
                  <option value="上海">{{ t.place('上海') }}</option>
                </select>
              </div>

              <IndividualAccessibility
                ref="governmentAccessibilityRef"
                panel-mode="government"
                :selectedCity="selectedCity"
                @prepare-map-for-personal-selection="prepareMapForPersonalSelection"
                @personal-map-click="onPersonalMapClick"
                @pan-to-location="onPanToLocation"
                @calculate-location-start="onCalculateLocationStart"
                @accessibility-result-ready="onAccessibilityResultReady"
                @clear-accessibility-layer="clearAccessibilityLayer"
                @toggle-accessible-pois="onToggleAccessiblePois"
              />
            </div>
          </div>

          <div class="feature-item" :class="{ active: isActive('carbon') }">
            <div class="feature-header" @click="toggleFeature('carbon')">
              {{ t('carbonBudgetAnalysis') }}
            </div>
            <div v-show="isActive('carbon')" class="feature-body">
              <div class="section">
                <CarbonBudget ref="carbonBudgetRef" />
              </div>
            </div>
          </div>

          <div class="feature-item fairness-module" :class="{ active: isActive('fairness') }">
            <div class="feature-header" @click="toggleFeature('fairness')">
              {{ t('fairnessAnalysis') }}
            </div>
            <div v-show="isActive('fairness')" class="feature-body">
              <Equity
                ref="equityRef"
                :selectedCity="selectedCity"
                @update:spatialCorrelationResults="fairnessResults = $event"
                @update:equityImage="equityImage = $event"
                @update:equityBounds="equityBounds = $event"
                @update:equityData="equityData = $event"
                @update:equityViewMode="equityViewMode = $event"
                @update:mapLayerMode="mapLayerMode = $event"
                @update:spatialCorrelationLoading="spatialCorrelationLoading = $event"
                @update:gdpViewAvailable="gdpViewAvailable = $event"
                @update:populationViewAvailable="populationViewAvailable = $event"
              />
            </div>
          </div>

        </div>
      </div>
    </div>

    <div class="map-view">
      <!-- 地图可视化组件 -->
      <MapVisualization
        ref="mapVisualizationRef"
        :mapReady="mapReady"
        :accessibilityImage="accessibilityImage"
        :accessibilityBounds="accessibilityBounds"
        :accessibilityData="accessibilityData"
        :accessibilityActivityData="accessibilityActivityData"
        :accessibilityThresholdConfig="accessibilityThresholdConfig"
        :heatmapOpacity="overlayOpacity"
        :equityImage="equityImage"
        :odiImage="odiImage"
        :equityBounds="equityBounds"
        :equityData="equityData"
        :equityViewMode="equityViewMode"
        :mapLayerMode="mapLayerMode"
        :carbonBudgetResults="carbonBudgetResults"
        :carbonBudgetDisplayMode="carbonBudgetDisplayMode"
        :carbonBudgetDistrict="carbonBudgetDistrict"
        :personal-selection-mode="personalSelectionMode"
        :personal-selection-hint="personalSelectionHint"
        :activity-travel-pick-mode="activityTravelPickMode"
        :activity-travel-pick-hint="activityTravelPickHint"
        :daily-range-pick-mode="dailyRangePickMode"
        :daily-range-pick-hint="dailyRangePickHint"
        :activity-travel-markers="activityTravelMarkers"
        :recommend-routes="activityTravelRecommendRoutes"
        :personal-home-location="personalHomeLocation"
        :personal-work-location="personalWorkLocation"
        :personal-route-coords="personalRouteCoords"
        :personal-heatmap-data="personalResults"
        :show-accessible-pois="showAccessiblePois"
        :accessible-pois="accessiblePois"
        :activity-space-data="activitySpaceData"
        :activity-range-markers="activityRangeMarkers"
        :activity-range-polygons="activityRangePolygons"
        :activity-range-pois="activityRangePois"
        @personal-position-selected="onPersonalMapClick"
        @activity-travel-position-selected="onActivityTravelMapPick"
        @daily-range-position-selected="onDailyRangeMapPick"
      />

      <!-- 热力图浮层控制（可达性 / 公平性 / 碳预算等统一风格；标题可拖动） -->
      <div
        v-if="hasActiveHeatmap"
        ref="heatmapOverlayRef"
        class="heatmap-overlay-controls"
        :class="{
          'is-dragging': heatmapPanelDragging,
          'is-repositioned': heatmapPanelMoved,
        }"
        :style="heatmapPanelStyle"
      >
        <h4
          class="heatmap-overlay-drag-handle"
          @pointerdown="onHeatmapPanelDragStart"
        >{{ heatmapPanelTitle }}</h4>
        <div v-if="showCarbonBudgetModeButtons" class="map-mode-selector">
          <label>{{ t('display') }}</label>
          <div class="mode-buttons">
            <button
              :class="['mode-btn', { active: carbonBudgetDisplayMode === 'icb' }]"
              @click="carbonBudgetDisplayMode = 'icb'"
            >
              {{ t('icbLayer') }}
            </button>
            <button
              :class="['mode-btn', { active: carbonBudgetDisplayMode === 'min_cb' }]"
              @click="carbonBudgetDisplayMode = 'min_cb'"
            >
              {{ t('minCbLayer') }}
            </button>
          </div>
        </div>
        <div v-if="showEquityViewModeButtons" class="map-mode-selector">
          <label>{{ t('display') }}</label>
          <div class="mode-buttons">
            <button
              :class="['mode-btn', { active: equityViewMode === 'significance' }]"
              @click="equityRef?.switchToSignificance?.()"
            >
              {{ t('significanceMap') }}
            </button>
            <button
              :class="['mode-btn', { active: equityViewMode === 'cluster' }]"
              @click="equityRef?.switchToCluster?.()"
            >
              {{ t('lisaCluster') }}
            </button>
            <button
              v-if="gdpViewAvailable"
              :class="['mode-btn', { active: equityViewMode === 'gdp' }]"
              @click="equityRef?.switchToGdp?.()"
            >
              GDP
            </button>
            <button
              v-if="populationViewAvailable"
              :class="['mode-btn', { active: equityViewMode === 'population' }]"
              @click="equityRef?.switchToPopulation?.()"
            >
              {{ t('populationDensity') }}
            </button>
          </div>
          <div v-if="!gdpViewAvailable || !populationViewAvailable" class="view-availability-note">
            <span v-if="!gdpViewAvailable">⚠ GDP {{ t('viewUnavailable') }}</span>
            <span v-if="!gdpViewAvailable && !populationViewAvailable"> · </span>
            <span v-if="!populationViewAvailable">⚠ {{ t('populationDensity') }}{{ t('viewUnavailable') }}</span>
          </div>
        </div>
        <div class="opacity-control">
          <label>{{ t('layerOpacity') }}</label>
          <input type="range" min="0" max="1" step="0.05" v-model.number="overlayOpacity" />
          <span class="opacity-value">{{ overlayOpacity.toFixed(2) }}</span>
        </div>
        <div class="heatmap-export-row">
          <button
            type="button"
            class="heatmap-export-btn"
            :disabled="exportingHeatmap"
            @click.stop="toggleHeatmapExportMenu"
          >
            {{ exportingHeatmap ? t('exporting') : t('export') }}
          </button>
          <div v-if="exportMenuOpen" class="heatmap-export-menu" @click.stop>
            <button type="button" @click="exportHeatmap('png')">{{ t('exportPng') }}</button>
            <button type="button" @click="exportHeatmap('shp')">{{ t('exportShp') }}</button>
          </div>
        </div>
      </div>
    </div>
    </div>
  </div>
</template>

<style>
.group-type-row {
  display: flex;
  align-items: center;
  gap: 12px;
}
.group-type-select {
  flex: 1;
}
.group-type-select h2 {
  margin: 0 0 8px 0;
  font-size: 15px;
}
.confirm-group-btn {
  padding: 6px 16px;
  background: #409eff;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
  margin-top: 20px;
}
.confirm-group-btn:hover {
  background: #66b1ff;
}

/* 个人可达性结果样式 */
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
  font-size: 15px;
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

/* 通勤方式对话框样式 */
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

/* 选择状态提示样式 */
.selection-hint {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px;
  margin: 8px 0;
  background: linear-gradient(135deg, #e8f4fd, #f0f7ff);
  border: 1px solid #409eff;
  border-radius: 8px;
  animation: pulse-border 2s infinite;
}
@keyframes pulse-border {
  0%, 100% { border-color: #409eff; }
  50% { border-color: #66b1ff; }
}
.hint-icon {
  font-size: 24px;
}
.hint-text {
  flex: 1;
}
.hint-text p {
  margin: 0;
  font-size: 15px;
  color: #303133;
}
.hint-text .highlight {
  color: #409eff;
  font-weight: bold;
}

/* 可达POI显示按钮样式 */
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
  transition: all 0.3s ease;
}
.toggle-poi-btn:hover {
  background: linear-gradient(135deg, #5daf34, #749d5a);
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(103, 194, 58, 0.3);
}
.toggle-poi-btn:active {
  transform: translateY(0);
}
.poi-count {
  background: rgba(255, 255, 255, 0.25);
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 15px;
}

/* POI列表样式 */
.poi-list-section {
  margin-top: 12px;
  padding: 12px;
  background: #f5f7fa;
  border-radius: 8px;
  max-height: 300px;
  overflow-y: auto;
}
.poi-list-section h5 {
  margin: 0 0 8px 0;
  font-size: 15px;
  color: #606266;
}
.poi-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  margin: 4px 0;
  background: white;
  border-radius: 4px;
  font-size: 15px;
}
.poi-color-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}
.poi-info {
  flex: 1;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.poi-activity {
  font-weight: 500;
  color: #303133;
}
.poi-distance {
  color: #909399;
  font-size: 15px;
}
</style>
