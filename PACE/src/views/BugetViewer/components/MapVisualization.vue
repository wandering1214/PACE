<script setup>
import { ref, shallowRef, computed, onMounted, onUnmounted, watch, nextTick, inject } from 'vue'
import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png'
import markerIcon from 'leaflet/dist/images/marker-icon.png'
import markerShadow from 'leaflet/dist/images/marker-shadow.png'
import {
  offsetPolyline,
  sampleDirectionMarkers,
  recommendArrowSpacingM,
  computeRouteSpreadOffsets
} from '@/utils/recommendRouteMap.js'
import {
  fetchGeocodeResults,
  isTiandituSearchSource,
} from '../composables/geocodeSearch.js'

const t = inject('t', (key) => key)
const locale = inject('locale', ref('zh'))

function mapSearchSourceLabel(source) {
  return isTiandituSearchSource(source)
    ? t('geocodeSourceTianditu')
    : t('geocodeSourceLocal')
}

function carbonBudgetModeTitle(mode) {
  void locale.value
  return {
    icb: t('icbLayer'),
    imb: t('individualDailyCarbonBudget'),
    acc: t('multiActivityAccessibility'),
    min_cb: t('minCbLayer')
  }[mode] || t('carbonBudgetDefaultTitle')
}

// 使用本地打包的 Leaflet 图标，避免 cdnjs 在国内不可达导致标记空白
delete L.Icon.Default.prototype._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
})

function basemapUrl(lang) {
  return `https://basemaps.cartocdn.com/${lang === 'en' ? 'light_nolabels' : 'light_all'}/{z}/{x}/{y}.png?key=cb1_4hs8_1_13c2cc4814cdbfe6bb7fa120`
}

let englishLabelsLayer = null
let basemapRevision = 0
async function syncBasemapLanguage() {
  const revision = ++basemapRevision
  const leafletMap = map.value
  if (!leafletMap || !baseLayer) return
  if (englishLabelsLayer) {
    englishLabelsLayer.remove()
    englishLabelsLayer = null
  }
  baseLayer.setUrl(basemapUrl(locale.value))
  if (locale.value !== 'en') return

  try {
    const { createEnglishLabels } = await import('../composables/englishBasemap.js')
    if (revision !== basemapRevision || leafletMap !== map.value) return
    const labels = createEnglishLabels()
    try {
      labels.addTo(leafletMap)
      englishLabelsLayer = labels
    } catch (err) {
      // The adapter registers its Leaflet layer before it allocates WebGL.
      if (!labels.getMaplibreMap()) labels.onRemove = () => labels.getContainer()?.remove()
      labels.remove()
      throw err
    }
  } catch (err) {
    console.warn('English basemap labels unavailable', err)
  }
}

function refreshMapSize() {
  if (!map.value) return
  try {
    map.value.invalidateSize({ animate: false })
  } catch (_) { /* ignore */ }
}

const props = defineProps({
  mapReady: {
    type: Boolean,
    default: true
  },
  accessibilityImage: {
    type: String,
    default: ''
  },
  accessibilityBounds: {
    type: Object,
    default: null
  },
  accessibilityData: {
    type: Object,
    default: null
  },
  accessibilityActivityData: {
    type: Object,
    default: null
  },
  accessibilityOpacity: {
    type: Number,
    default: 0.9
  },
  /** 热力图叠加透明度（可达性 / 公平性 / 碳预算等统一控制） */
  heatmapOpacity: {
    type: Number,
    default: 0.9
  },
  // 可达性结果的颜色阈值配置（来自后端）
  accessibilityThresholdConfig: {
    type: Object,
    default: null
  },
  equityImage: {
    type: String,
    default: ''
  },
  odiImage: {
    type: String,
    default: ''
  },
  mapLayerMode: {
    type: String,
    default: 'accessibility'
  },
  equityBounds: {
    type: Object,
    default: null
  },
  equityData: {
    type: Object,
    default: null
  },
  equityViewMode: {
    type: String,
    default: 'cluster'
  },

  carbonBudgetResults: {
    type: Object,
    default: null
  },
  carbonBudgetDisplayMode: {
    type: String,
    default: 'icb' // 'icb' 或 'minimum'
  },
  // 碳预算计算的区域（用于显示边界）
  carbonBudgetDistrict: {
    type: String,
    default: null
  },

  personalSelectionMode: {
    type: Boolean,
    default: false
  },
  personalSelectionHint: {
    type: String,
    default: ''
  },
  personalHint: {
    type: String,
    default: ''
  },
  personalHomeLocation: {
    type: Object,
    default: null
  },
  personalWorkLocation: {
    type: Object,
    default: null
  },
  personalRouteCoords: {
    type: Array,
    default: () => []
  },

  accessiblePois: {
    type: Array,
    default: () => []
  },
  showAccessiblePois: {
    type: Boolean,
    default: false
  },

  activitySpaceData: {
    type: Object,
    default: null
  },
  activityTravelPickMode: {
    type: Boolean,
    default: false
  },
  activityTravelPickHint: {
    type: String,
    default: ''
  },
  activityTravelMarkers: {
    type: Array,
    default: () => []
  },
  recommendRoutes: {
    type: Array,
    default: () => []
  },

  activityRangeMarkers: {
    type: Array,
    default: () => []
  },
  activityRangePolygons: {
    type: Array,
    default: () => []
  },
  activityRangePois: {
    type: Array,
    default: () => []
  },
  dailyRangePickMode: {
    type: Boolean,
    default: false
  },
  dailyRangePickHint: {
    type: String,
    default: ''
  }
})

const emit = defineEmits([
  'personal-position-selected',
  'activity-travel-position-selected',
  'daily-range-position-selected'
])
const selectedCity = inject('selectedCity', null)

/** 热力图影像叠加：0 完全透明，1 不透明（与父组件滑块一致） */
function clampHeatmapOpacity(v) {
  const n = Number(v)
  if (!Number.isFinite(n)) return 0.9
  return Math.min(1, Math.max(0, n))
}

function getHeatmapOpacity() {
  const fromProp = props.heatmapOpacity
  if (fromProp != null && Number.isFinite(Number(fromProp))) {
    return clampHeatmapOpacity(fromProp)
  }
  return clampHeatmapOpacity(props.accessibilityOpacity)
}

function isCarbonBudgetLayerActive() {
  const mode = props.carbonBudgetDisplayMode
  return props.mapLayerMode === 'accessibility'
    && (mode === 'icb' || mode === 'min_cb')
    && !!props.carbonBudgetResults?.icb_raster
}

function applyHeatmapOpacityToLayers() {
  const op = getHeatmapOpacity()
  if (accessibilityLayer) {
    accessibilityLayer.setOpacity(props.mapLayerMode === 'accessibility' ? op : 0)
  }
  if (equityLayer) {
    equityLayer.setOpacity(props.mapLayerMode === 'equity' ? op : 0)
  }
  if (odiLayer) {
    odiLayer.setOpacity(props.mapLayerMode === 'odi' ? op : 0)
  }
  if (carbonBudgetRasterLayer) {
    carbonBudgetRasterLayer.setOpacity(isCarbonBudgetLayerActive() ? op : 0)
  }
}

const NANJING_BOUNDS = {
  south: 31.14,
  north: 32.61,
  west: 118.22,
  east: 119.33
}

const NANJING_CENTER = [32.06, 118.79]

let tdtSearchControl = null
let tdtSearchInput = null

function applyMapSearchPlaceholder() {
  if (tdtSearchInput) tdtSearchInput.placeholder = t('mapSearchPlaceholder')
}

let refreshSearchResults
let openPopup
watch(locale, () => {
  syncBasemapLanguage()
  applyMapSearchPlaceholder()
  refreshSearchResults?.()
  openPopup?.update()
  if (accessibilityLegendControl) createAccessibilityLegend()
  if (equityLegendControl) createEquityLegend()
  if (poiLegendControl) createPoiLegend()
  if (activityRangePoiLegendControl) {
    map.value.removeControl(activityRangePoiLegendControl)
    activityRangePoiLegendControl = null
    createActivityRangePoiLegend(props.activityRangePois)
  }
})

function addTiandituSearchControl() {
  if (!map.value) return

  const TiandituSearch = L.Control.extend({
    options: { position: 'topright' },

    onAdd: function () {
      const container = L.DomUtil.create('div', 'tdt-search-container')
      container.innerHTML = `
        <div class="tdt-search-wrapper">
          <span class="tdt-search-icon">🔍</span>
          <input
            type="text"
            class="tdt-search-input"
            placeholder=""
            autocomplete="off"
          />
        </div>
        <div class="tdt-search-results" style="display:none"></div>
      `
      L.DomEvent.disableClickPropagation(container)
      L.DomEvent.disableScrollPropagation(container)

      const input = container.querySelector('.tdt-search-input')
      const resultsDiv = container.querySelector('.tdt-search-results')
      tdtSearchInput = input
      applyMapSearchPlaceholder()
      let debounceTimer = null
      let selectedIndex = -1
      let listedItems = []
      let selectedPlace
      refreshSearchResults = () => {
        if (resultsDiv.style.display === 'block') showResults(listedItems)
        if (selectedPlace) input.value = t.place(selectedPlace.display_name, selectedPlace.display_name_en)
      }

      function hideResults() {
        resultsDiv.style.display = 'none'
        resultsDiv.innerHTML = ''
        selectedIndex = -1
      }

      function showResults(items) {
        listedItems = items || []
        resultsDiv.innerHTML = ''
        if (!items || items.length === 0) {
          resultsDiv.innerHTML = `<div class="tdt-search-empty">${escapeHtml(t('mapSearchNoResults'))}</div>`
          resultsDiv.style.display = 'block'
          return
        }
        items.forEach((item, i) => {
          const row = document.createElement('div')
          row.className = 'tdt-search-item'
          row.innerHTML = `
            <span class="tdt-search-item-icon">📍</span>
            <span class="tdt-search-item-text">
              <span class="tdt-search-item-name">${escapeHtml(t.place(item.display_name, item.display_name_en))}</span>
              <span class="tdt-search-item-source">${escapeHtml(mapSearchSourceLabel(item.source))}</span>
            </span>
          `
          row.addEventListener('click', () => {
            selectResult(item)
            hideResults()
          })
          resultsDiv.appendChild(row)
        })
        resultsDiv.style.display = 'block'
        selectedIndex = -1
      }

      function selectResult(item) {
        selectedPlace = item
        input.value = t.place(item.display_name, item.display_name_en)
        input.blur()

        map.value.flyTo([item.lat, item.lon], Math.max(map.value.getZoom(), 15), {
          duration: 0.8,
          easeLinearity: 0.25
        })
      }

      async function doSearch(query) {
        const q = (query || '').trim()
        if (!q || q.length < 1) {
          hideResults()
          return
        }

        const city = selectedCity?.value || '南京'
        try {
          const { results } = await fetchGeocodeResults(q, city)
          showResults(results)
        } catch {
          hideResults()
        }
      }

      input.addEventListener('input', function () {
        selectedPlace = null
        if (debounceTimer) clearTimeout(debounceTimer)
        const val = this.value.trim()
        if (!val) {
          hideResults()
          return
        }
        debounceTimer = setTimeout(() => doSearch(val), 300)
      })

      input.addEventListener('keydown', function (e) {
        const items = resultsDiv.querySelectorAll('.tdt-search-item')
        if (e.key === 'Escape') {
          hideResults()
          input.blur()
        } else if (e.key === 'ArrowDown') {
          e.preventDefault()
          if (items.length > 0) {
            selectedIndex = Math.min(selectedIndex + 1, items.length - 1)
            items.forEach((el, i) => el.classList.toggle('active', i === selectedIndex))
          }
        } else if (e.key === 'ArrowUp') {
          e.preventDefault()
          if (items.length > 0) {
            selectedIndex = Math.max(selectedIndex - 1, 0)
            items.forEach((el, i) => el.classList.toggle('active', i === selectedIndex))
          }
        } else if (e.key === 'Enter') {
          e.preventDefault()
          if (selectedIndex >= 0 && items[selectedIndex]) {
            items[selectedIndex].click()
          } else {
            doSearch(input.value)
          }
        }
      })

      input.addEventListener('focus', function () {
        if (this.value.trim()) {
          doSearch(this.value)
        }
      })


      if (map.value) {
        map.value.on('click', () => hideResults())
      }

      return container
    }
  })

  tdtSearchControl = new TiandituSearch()
  tdtSearchControl.addTo(map.value)
}

function escapeHtml(str) {
  if (!str) return ''
  const div = document.createElement('div')
  div.textContent = str
  return div.innerHTML
}

function fitDefaultView() {
  if (!map.value) return
  const nanjingBounds = [
    [NANJING_BOUNDS.south, NANJING_BOUNDS.west],
    [NANJING_BOUNDS.north, NANJING_BOUNDS.east]
  ]
  map.value.fitBounds(nanjingBounds, { padding: [20, 20] })
  const zoom = Math.min(map.value.getMaxZoom(), map.value.getZoom() + 3)
  map.value.setView(NANJING_CENTER, zoom)
}

const mapContainer = ref(null)
const map = shallowRef(null)
let baseLayer = null
let mapResizeObserver = null
let accessibilityLayer = null
let equityLayer = null
let odiLayer = null
let carbonBudgetMarkersLayer = null // 居住地点标记图层
let carbonBudgetRasterLayer = null // 碳预算栅格热力图图层
let accessibilityLegendControl = null
let carbonBudgetLegendControl = null
let equityLegendControl = null
let odiLegendControl = null
let poiLegendControl = null
let activityRangePoiLegendControl = null  // 每日活动范围 POI 图例（按小类）
let districtBoundaryLayer = null
let nanjingBoundaryLayer = null // 城市行政边界图层
let lastBoundaryRequestId = 0 // 用于防止边界加载竞态条件

let personalMarkersLayer = null  // 个人位置标记图层
let personalRouteLayer = null  // 个人通勤路线图层
let accessiblePoisLayer = null  // 可达POI图层
let activitySpaceLayer = null  // 活动空间椭圆图层
let activityRangeMarkersLayer = null  // 每日活动范围 - 活动标记
let activityRangePolygonsLayer = null  // 每日活动范围 - 可达多边形
let activityRangePoisLayer = null  // 每日活动范围 - POI 标记
let activityTravelMarkersLayer = null // 个人活动出行选点
let recommendRoutesLayer = null // 出行推荐路线
let recommendRoutesArrowsPane = null // 出行推荐方向箭头（与路线同步缩放）
let recommendRoutesArrowData = []
let recommendRoutesArrowRaf = null

function createRecommendRouteArrowElement(lat, lng, bearing) {
  const outer = L.DomUtil.create('div', 'recommend-route-arrow leaflet-zoom-animated')
  outer.dataset.lat = String(lat)
  outer.dataset.lng = String(lng)
  L.DomUtil.setPosition(outer, map.value.latLngToLayerPoint([lat, lng]))

  const inner = L.DomUtil.create('div', 'recommend-route-arrow-inner')
  inner.textContent = '<'
  inner.style.transform = `rotate(${bearing + 90}deg)`
  outer.appendChild(inner)
  return outer
}

function updateRecommendRouteArrowsPositions() {
  if (!map.value || !recommendRoutesArrowsPane) return
  recommendRoutesArrowsPane.querySelectorAll('.recommend-route-arrow').forEach((outer) => {
    const lat = parseFloat(outer.dataset.lat)
    const lng = parseFloat(outer.dataset.lng)
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return
    L.DomUtil.setPosition(outer, map.value.latLngToLayerPoint([lat, lng]))
  })
}

function animateRecommendRouteArrows(e) {
  if (!map.value || !recommendRoutesArrowsPane) return
  recommendRoutesArrowsPane.querySelectorAll('.recommend-route-arrow').forEach((outer) => {
    const lat = parseFloat(outer.dataset.lat)
    const lng = parseFloat(outer.dataset.lng)
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return
    const pos = map.value._latLngToNewLayerPoint(L.latLng(lat, lng), e.zoom, e.center)
    L.DomUtil.setPosition(outer, pos)
  })
}

function scheduleRecommendRouteArrowsPositionUpdate() {
  if (!map.value || !recommendRoutesArrowsPane?.childElementCount) return
  if (recommendRoutesArrowRaf != null) return
  recommendRoutesArrowRaf = requestAnimationFrame(() => {
    recommendRoutesArrowRaf = null
    updateRecommendRouteArrowsPositions()
  })
}

const carbonBudgetRasterData = ref(null)   // flat raster array
const carbonBudgetRasterBounds = ref(null)  // {west,east,south,north}
const carbonBudgetRasterWidth = ref(0)
const carbonBudgetRasterHeight = ref(0)
/** 最近一次热力图 API 返回的 color_config（ICB / acc 为分位数 9 级，与基于位置可达性一致） */
const carbonBudgetHeatmapColorConfig = ref(null)
/** 递增序号：丢弃过期的热力图请求，避免切换 icb/acc 时后返回的旧图盖住新图 */
let carbonBudgetHeatmapFetchGen = 0

const hoverInfo = ref({
  visible: false,
  value: null,
  type: null // 'accessibility' 或 'carbonBudget'
})
let lastHoverUpdate = 0
const hoverThrottleMs = 120

const carbonBudgetLegendData = computed(() => {
  const mode = props.carbonBudgetDisplayMode
  if (mode === 'accessibility') return null
  const title = carbonBudgetModeTitle(mode)

  const stats = props.carbonBudgetResults?.stats || {}
  const modeStats = { icb: stats.icb, imb: stats.imb, acc: stats.acc, min_cb: stats.min_cb }[mode]

  // ICB、多活动可达性(acc)、最低碳预算(min_cb)：热力图 API 返回的 color_config（分位数档位）优先
  if (mode === 'icb' || mode === 'min_cb' || mode === 'acc') {
    const unit = mode === 'icb' ? t('gramPerPersonDay') : (mode === 'min_cb' ? t('gramUnit') : '')
    // ICB：单位写在标题「ICB」后，不跟在数字后面
    const legendTitle = mode === 'icb' && unit ? `${title} (${unit})` : title
    const cfg = carbonBudgetHeatmapColorConfig.value
    if (cfg?.colors?.length && cfg?.display_bounds?.length >= cfg.colors.length + 1) {
      const bounds = cfg.display_bounds
      const colors = cfg.colors
      const items = []
      const n = colors.length
      for (let i = 0; i < n; i++) {
        const lo = bounds[i]
        const hi = bounds[i + 1]
        let label
        if (cfg.has_zero_bucket && i === 0) {
          label = '0'
        } else if (mode === 'acc') {
          label = formatThresholdRange(lo, hi)
        } else if (mode === 'icb' || mode === 'min_cb') {
          label = formatLegendIntegerRange(lo, hi)
          if (mode === 'min_cb' && unit) label = `${label} ${unit}`
        } else {
          label = unit ? `${formatThresholdValue(lo)}–${formatThresholdValue(hi)} ${unit}` : `${formatThresholdValue(lo)}–${formatThresholdValue(hi)}`
        }
        items.push({ color: colors[i], label })
      }
      if (mode === 'min_cb') {
        const rate = stats.min_cb_compliance_rate
        const total = stats.min_cb_demand_cells ?? stats.valid_cells
        const ok = stats.min_cb_computable_cells
        if (rate != null && total > 0 && ok != null && ok < total) {
          items.push({
            color: 'rgba(210, 210, 210, 0.65)',
            label: t('minCbNotMetTimeBudget')
          })
        }
      }
      return { title: legendTitle, items, nodata: false }
    }
  }

  if (!modeStats || modeStats.count === 0) return { title, items: [], nodata: true }

  // 9级分段颜色配置（与后端 app.py 固定档一致，仅作 color_config 未就绪时的回退）
  const ICB_LEGEND_COLORS = [
    '#313695', '#4575b4', '#74add1', '#abd9e9', '#ffffbf',
    '#fee090', '#fdae61', '#f46d43', '#d73027'
  ]
  const ICB_LEGEND_THRESHOLDS = [0, 500, 1000, 1500, 2000, 3000, 4000, 5000, 6000]
  const ACC_LEGEND_COLORS = [
    '#313695', '#4575b4', '#74add1', '#abd9e9', '#ffffbf',
    '#fee090', '#fdae61', '#f46d43', '#d73027'
  ]
  const ACC_LEGEND_THRESHOLDS = [0, 1, 5, 10, 20, 30, 40, 50, 60]
  if (mode === 'icb') {
    const unit = t('gramPerPersonDay')
    const legendTitle = `${title} (${unit})`
    const thresholds = ICB_LEGEND_THRESHOLDS
    const colors = ICB_LEGEND_COLORS
    const items = []
    for (let i = 0; i < thresholds.length - 1; i++) {
      items.push({
        color: colors[i],
        label: `${thresholds[i]}~${thresholds[i + 1]}`
      })
    }
    items.push({ color: colors[thresholds.length - 1], label: `${thresholds[thresholds.length - 1]}+` })
    return { title: legendTitle, items, nodata: false }
  }

  if (mode === 'acc') {
    const thresholds = ACC_LEGEND_THRESHOLDS
    const colors = ACC_LEGEND_COLORS
    const items = []
    for (let i = 0; i < thresholds.length - 1; i++) {
      items.push({
        color: colors[i],
        label: `${thresholds[i]}~${thresholds[i + 1]}`
      })
    }
    items.push({ color: colors[thresholds.length - 1], label: `${thresholds[thresholds.length - 1]}+` })
    return { title, items, nodata: false }
  }

  // imb 等其他模式：基于 vmin/vmax 等分
  const min = modeStats.vmin != null ? modeStats.vmin : modeStats.min
  const max = modeStats.vmax != null ? modeStats.vmax : modeStats.max
  const unit = 'g'
  const fmt = (v) => `${Math.round(v * 100) / 100} ${unit}`
  const steps = 10
  const icbColors = ['#2b83ba', '#abdda4', '#ffffbf', '#fdae61', '#d7191c',
    '#d73027', '#f46d43', '#abd9e9', '#74add1', '#313695']
  const items = []
  for (let i = 0; i < steps; i++) {
    const t = i / (steps - 1)
    const v0 = min + (max - min) * t
    items.push({ color: icbColors[i % icbColors.length], label: fmt(v0) })
  }
  return { title, items, nodata: false }
})

onMounted(() => {
  if (mapContainer.value) {
    map.value = L.map(mapContainer.value)

    // CartoDB 浅灰（light_all）
    const labelsPane = map.value.createPane('englishBasemapLabels')
    labelsPane.style.zIndex = 250
    labelsPane.style.pointerEvents = 'none'
    baseLayer = L.tileLayer(basemapUrl(locale.value), {
      attribution: '© OpenStreetMap, © CARTO', maxZoom: 18
    }).addTo(map.value)

    fitDefaultView()
    syncBasemapLanguage()

    L.control.scale({ imperial: false }).addTo(map.value)

    addTiandituSearchControl()

    setupMapHoverEvents()

    setupZoomSync()

    map.value.on('popupopen', event => { openPopup = event.popup })
    map.value.on('popupclose', event => { if (openPopup === event.popup) openPopup = null })
    map.value.on('click', handleMapClick)

    nextTick(() => {
      refreshMapSize()
      fitDefaultView()
      updatePersonalMarkers()
    })

    window.addEventListener('resize', refreshMapSize)
    if (typeof ResizeObserver !== 'undefined' && mapContainer.value) {
      mapResizeObserver = new ResizeObserver(() => refreshMapSize())
      mapResizeObserver.observe(mapContainer.value)
    }

    map.value.on('zoomend', () => {
      if (personalMarkersLayer && personalMarkersLayer.bringToFront) {
        personalMarkersLayer.bringToFront()
      }
      if (personalRouteLayer && personalRouteLayer.bringToFront) {
        personalRouteLayer.bringToFront()
      }
      updateRecommendRouteArrowsOverlay()
    })

    map.value.on('moveend', () => {
      if (personalMarkersLayer && personalMarkersLayer.bringToFront) {
        personalMarkersLayer.bringToFront()
      }
      if (personalRouteLayer && personalRouteLayer.bringToFront) {
        personalRouteLayer.bringToFront()
      }
      updateRecommendRouteArrowsPositions()
    })
    map.value.on('move', scheduleRecommendRouteArrowsPositionUpdate)
    map.value.on('zoomanim', animateRecommendRouteArrows)
    map.value.on('viewreset', updateRecommendRouteArrowsOverlay)

    console.log('地图初始化完成')
  }
})

onUnmounted(() => {
  basemapRevision++
  window.removeEventListener('resize', refreshMapSize)
  if (mapResizeObserver) {
    mapResizeObserver.disconnect()
    mapResizeObserver = null
  }
  if (map.value) {
    map.value.off('click', handleMapClick)
    map.value.remove()
    map.value = null
  }
})

function handleMapClick(e) {
  if (props.dailyRangePickMode) {
    const { lat, lng } = e.latlng
    emit('daily-range-position-selected', { lat, lng })
    return
  }
  if (props.activityTravelPickMode) {
    const { lat, lng } = e.latlng
    emit('activity-travel-position-selected', { lat, lng })
    return
  }

  if (props.personalSelectionMode) {
    onMapClickForPersonalSelection(e)
    return
  }
}

function onMapClickForPersonalSelection(e) {
  if (!props.personalSelectionMode) return
  const { lat, lng } = e.latlng
  console.log('onMapClickForPersonalSelection: 点击位置', lat, lng)
  emit('personal-position-selected', { lat, lng })
}

function setPersonalSelectionMode(enabled) {

}

function updatePersonalMarkers() {
  if (!map.value) return


  if (personalMarkersLayer) {
    map.value.removeLayer(personalMarkersLayer)
    personalMarkersLayer = null
  }

  const hasPersonalData = props.personalHomeLocation || props.personalWorkLocation
  if (!hasPersonalData) return

  // 统一使用 LayerGroup 管理个人位置标记
  const markersGroup = L.layerGroup()


  if (props.personalHomeLocation) {
    L.circleMarker(
      [props.personalHomeLocation.lat, props.personalHomeLocation.lng],
      {
        radius: 8,
        fillColor: '#409eff',
        color: '#fff',
        weight: 2,
        opacity: 1,
        fillOpacity: 1
      }
    ).bindPopup(() => t('mapResidence')).addTo(markersGroup)
  }


  if (props.personalWorkLocation) {
    L.circleMarker(
      [props.personalWorkLocation.lat, props.personalWorkLocation.lng],
      {
        radius: 8,
        fillColor: '#67c23a',
        color: '#fff',
        weight: 2,
        opacity: 1,
        fillOpacity: 1
      }
    ).bindPopup(() => t('mapSchool')).addTo(markersGroup)
  }

  markersGroup.addTo(map.value)
  if (markersGroup.bringToFront) {
    markersGroup.bringToFront()
  }


  personalMarkersLayer = markersGroup
}

function clearPersonalMarkers() {
  if (personalMarkersLayer && map.value) {
    map.value.removeLayer(personalMarkersLayer)
    personalMarkersLayer = null
  }
}

function clearPersonalRoute() {
  if (personalRouteLayer && map.value) {
    map.value.removeLayer(personalRouteLayer)
    personalRouteLayer = null
  }
}

function clearAccessiblePois() {
  if (accessiblePoisLayer && map.value) {
    map.value.removeLayer(accessiblePoisLayer)
    accessiblePoisLayer = null
  }
  if (poiLegendControl && map.value) {
    map.value.removeControl(poiLegendControl)
    poiLegendControl = null
  }
  if (activityRangePoiLegendControl && map.value) {
    map.value.removeControl(activityRangePoiLegendControl)
    activityRangePoiLegendControl = null
  }
}

function updatePersonalRouteLayer() {
  if (!map.value) return


  if (personalRouteLayer) {
    map.value.removeLayer(personalRouteLayer)
    personalRouteLayer = null
  }

  const coords = props.personalRouteCoords
  if (!coords || coords.length < 2) return

  personalRouteLayer = L.layerGroup()


  const polyline = L.polyline(coords, {
    color: '#f56c6c',
    weight: 4,
    opacity: 0.8,
    dashArray: '10, 6'
  }).bindPopup(() => t('commuteRoute'))

  personalRouteLayer.addLayer(polyline)

  personalRouteLayer.addTo(map.value)
}

watch(() => props.personalSelectionMode, (enabled) => {
  setPersonalSelectionMode(enabled)
})

watch([() => props.personalHomeLocation, () => props.personalWorkLocation], () => {
  nextTick(() => {
    updatePersonalMarkers()
    updatePersonalRouteLayer()
  })
}, { deep: true })

watch(() => props.personalRouteCoords, () => {
  nextTick(() => {
    updatePersonalRouteLayer()
  })
}, { deep: true })

const PERSONAL_ACTIVITY_MODE_COLORS = {
  foot: '#409eff',
  bike: '#67c23a',
  subway: '#f56c6c',
  bus: '#e6a23c',
  drive: '#7533d9'
}

function updateActivityTravelMarkers() {
  if (!map.value) return
  if (activityTravelMarkersLayer) {
    map.value.removeLayer(activityTravelMarkersLayer)
    activityTravelMarkersLayer = null
  }
  const markers = props.activityTravelMarkers || []
  if (!markers.length) return

  const group = L.layerGroup()
  markers.forEach((m, i) => {
    const color = PERSONAL_ACTIVITY_MODE_COLORS[m.mode] || '#909399'
    const label = () => m.label ? t.place(m.label) : t('mapTrip', { n: i + 1 })
    const timeLine = () => m.time ? `<br/>${t('mapTime')}: ${escapeHtml(m.time)}` : ''
    L.circleMarker([m.lat, m.lng], {
      radius: 8,
      fillColor: color,
      color: '#fff',
      weight: 2,
      opacity: 1,
      fillOpacity: 0.95
    })
      .bindPopup(() => `<strong>${escapeHtml(label())}</strong>${timeLine()}`)
      .addTo(group)
  })
  activityTravelMarkersLayer = group
  activityTravelMarkersLayer.addTo(map.value)
}

watch(() => props.activityTravelMarkers, () => {
  nextTick(() => updateActivityTravelMarkers())
}, { deep: true })

function ensureRecommendRouteArrowsPane() {
  if (!map.value || recommendRoutesArrowsPane) return
  recommendRoutesArrowsPane = L.DomUtil.create('div', 'recommend-route-arrows-pane')
  map.value.getPanes().markerPane.appendChild(recommendRoutesArrowsPane)
}

function updateRecommendRouteArrowsOverlay() {
  if (!map.value || !recommendRoutesArrowsPane) return
  recommendRoutesArrowsPane.innerHTML = ''
  if (!recommendRoutesArrowData.length) return

  const zoom = map.value.getZoom()
  const centerLat = map.value.getCenter().lat
  const spacingM = recommendArrowSpacingM(centerLat, zoom)
  if (!Number.isFinite(spacingM)) return

  recommendRoutesArrowData.forEach(({ displayCoords, showDirection }) => {
    if (showDirection === false || !displayCoords || displayCoords.length < 2) return
    sampleDirectionMarkers(displayCoords, spacingM).forEach(({ lat, lng, bearing }) => {
      recommendRoutesArrowsPane.appendChild(
        createRecommendRouteArrowElement(lat, lng, bearing)
      )
    })
  })
}

function clearRecommendRouteArrowsOverlay() {
  recommendRoutesArrowData = []
  if (recommendRoutesArrowsPane) {
    recommendRoutesArrowsPane.innerHTML = ''
  }
}

function removeRecommendRouteArrowsPane() {
  clearRecommendRouteArrowsOverlay()
  if (recommendRoutesArrowsPane?.parentNode) {
    recommendRoutesArrowsPane.parentNode.removeChild(recommendRoutesArrowsPane)
  }
  recommendRoutesArrowsPane = null
}

function clearRecommendRoutes() {
  if (recommendRoutesLayer && map.value) {
    map.value.removeLayer(recommendRoutesLayer)
    recommendRoutesLayer = null
  }
  removeRecommendRouteArrowsPane()
}

function updateRecommendRoutesLayer() {
  if (!map.value) return
  clearRecommendRoutes()
  const routes = props.recommendRoutes || []
  if (!routes.length) return

  const spreadOffsets = computeRouteSpreadOffsets(routes)
  const group = L.layerGroup()
  const allBounds = []
  const arrowData = []
  routes.forEach((r) => {
    const coords = r.coords
    if (!coords || coords.length < 2) return
    const offsetM =
      r.line_offset_m ??
      (r.id != null ? spreadOffsets.get(r.id) : 0) ??
      0
    const displayCoords = offsetM ? offsetPolyline(coords, offsetM) : coords
    const color = r.color || '#409eff'
    const weight = r.weight ?? 4
    displayCoords.forEach((c) => allBounds.push(c))

    L.polyline(displayCoords, {
      color: '#ffffff',
      weight: weight + 4,
      opacity: 0.92,
      lineCap: 'round',
      lineJoin: 'round'
    }).addTo(group)

    const line = L.polyline(displayCoords, {
      color,
      weight,
      opacity: r.opacity ?? 0.85,
      dashArray: r.dashArray || null,
      lineCap: 'round',
      lineJoin: 'round'
    }).bindPopup(() => r.label ? r.label.split('<br/>').map(line => escapeHtml(t.place(line))).join('<br/>') : t('mapTravelRoute'))
    group.addLayer(line)
    arrowData.push({
      displayCoords,
      color,
      showDirection: r.showDirection
    })

    const stops = r.stops || []
    stops.forEach((s) => {
      if (s.lat == null || s.lon == null) return
      allBounds.push([s.lat, s.lon])
      const marker = L.circleMarker([s.lat, s.lon], {
        radius: 5,
        fillColor: color,
        color: '#fff',
        weight: 2,
        opacity: 1,
        fillOpacity: 0.95
      })
      const stopName = s.name || '站点'
      marker.bindPopup(() => `<strong>${escapeHtml(t.place(stopName, s.name_en))}</strong>`)
      group.addLayer(marker)
    })
  })
  recommendRoutesLayer = group
  recommendRoutesLayer.addTo(map.value)
  recommendRoutesArrowData = arrowData
  ensureRecommendRouteArrowsPane()
  updateRecommendRouteArrowsOverlay()
  if (allBounds.length >= 2) {
    map.value.fitBounds(L.latLngBounds(allBounds), { padding: [40, 40], maxZoom: 15 })
  }
}

watch(() => props.recommendRoutes, () => {
  nextTick(() => updateRecommendRoutesLayer())
}, { deep: true })

const ACTIVITY_COLORS_MAP = {
  'work': '#34495e',
  'education': '#3498db',    // 教育 - 蓝色
  'recreation': '#9b59b6',  // 娱乐 - 紫色
  'shopping': '#e74c3c',
  'catering': '#c0392b',
  'transport': '#f39c12',    // 交通站点 - 橙色
  'medical': '#2ecc71'       // 医疗 - 绿色
}

function updateAccessiblePoisLayer() {
  if (!map.value) return


  if (accessiblePoisLayer) {
    map.value.removeLayer(accessiblePoisLayer)
    accessiblePoisLayer = null
  }

  if (!props.showAccessiblePois || !props.accessiblePois || props.accessiblePois.length === 0) {
    return
  }

  accessiblePoisLayer = L.layerGroup()


  props.accessiblePois.forEach(poi => {
    const color = ACTIVITY_COLORS_MAP[poi.activity] || '#999'
    const decay = poi.decay || 0
    const label = poi.activity_label || poi.activity || '未知'


    const opacity = 0.5 + decay * 0.5

    const marker = L.circleMarker(
      [poi.coords[0], poi.coords[1]],
      {
        radius: 4,
        fillColor: color,
        color: '#fff',
        weight: 1,
        opacity: opacity,
        fillOpacity: opacity
      }
    )

    const popupContent = () => `
      <div style="font-size:15px;line-height:1.6;">
        <strong>${escapeHtml(t.text(label))}</strong><br/>
        ${poi.name ? `${t('mapName')}: ${escapeHtml(t.place(poi.name, poi.name_en))}<br/>` : ''}
        ${t('distance')}: ${(poi.distance || 0).toFixed(0)}m
      </div>
    `

    marker.bindPopup(popupContent)
    marker.addTo(accessiblePoisLayer)
  })

  accessiblePoisLayer.addTo(map.value)


  createPoiLegend()
}

function getPoiLegendLabel(cat) {
  const keys = {
    education: 'activityEducation',
    medical: 'activityMedical',
    shopping: 'activityShopping',
    catering: 'activityCatering',
    recreation: 'activityRecreation',
    transport: 'activityTransport',
    transportation_station: 'activityTransport',
    work: 'activityWork'
  }
  return keys[cat] ? t(keys[cat]) : cat
}

function createPoiLegend() {
  if (!map.value) return
  if (poiLegendControl) { map.value.removeControl(poiLegendControl); poiLegendControl = null }
  // 移除每日活动范围的子类图例，避免两个图例同时显示
  if (activityRangePoiLegendControl) {
    map.value.removeControl(activityRangePoiLegendControl)
    activityRangePoiLegendControl = null
  }

  const seen = new Set()
  if (props.accessiblePois) {
    props.accessiblePois.forEach(p => seen.add(p.activity || 'work'))
  }
  if (seen.size === 0) return

  let items = ''
  for (const cat of seen) {
    const color = ACTIVITY_COLORS_MAP[cat] || '#999'
    const label = getPoiLegendLabel(cat)
    items += `<div style="display:flex;align-items:center;gap:6px;margin-bottom:3px;font-size:15px">
      <span style="display:inline-block;width:14px;height:14px;border-radius:50%;background:${color};flex-shrink:0"></span>
      <span style="color:#606266">${escapeHtml(t.text(label))}</span>
    </div>`
  }

  const LegendControl = L.Control.extend({
    options: { position: 'bottomright' },
    onAdd: () => {
      const div = L.DomUtil.create('div')
      div.style.cssText = 'background:rgba(255,255,255,0.9);padding:8px 12px;border-radius:6px;box-shadow:0 2px 6px rgba(0,0,0,0.15);font-family:sans-serif'
      div.innerHTML = `<div style="font-size:15px;font-weight:600;color:#303133;margin-bottom:6px">${t('mapPlaceTypes')}</div>` + items
      return div
    }
  })
  poiLegendControl = new LegendControl()
  poiLegendControl.addTo(map.value)
}

const ACTIVITY_SPACE_COLORS = ['#e6a23c', '#409eff', '#67c23a', '#f56c6c']

function activityAreaStyle(color) {
  return { className: 'ppa-area', color, weight: 1.25, opacity: 0.65, fillOpacity: 0.17, smoothFactor: 0 }
}

function activityPolygonLatLngs(geometry, legacyRing) {
  if (geometry?.type === 'Polygon' || geometry?.type === 'MultiPolygon') {
    return L.GeoJSON.coordsToLatLngs(geometry.coordinates, geometry.type === 'MultiPolygon' ? 2 : 1)
  }
  return (legacyRing || []).map(([lng, lat]) => [lat, lng])
}

function addActivitySpaceEllipseToLayer(layer, space, index, total) {
  const polygonCoords = activityPolygonLatLngs(space.geometry, space.polygon)
  const hasPolygon = polygonCoords.length > 0
  const hasRoute = (
    (Array.isArray(space?.commute_route) && space.commute_route.length >= 2)
    || (Array.isArray(space?.route_parts) && space.route_parts.length > 0)
  )
  if (!hasPolygon && !hasRoute) return

  const color = ACTIVITY_SPACE_COLORS[index % ACTIVITY_SPACE_COLORS.length]
  const title = () => {
    if (space.segment_label || space.gap_label) return escapeHtml(t.place(space.segment_label || space.gap_label))
    if (space.route_only) return `${t('commuteRoute')} ${index + 1}/${total}`
    return total > 1 ? t('spaceNumber', { n: `${index + 1}/${total}` }) : t('potentialArea')
  }
  const elasticMin = space.elastic_time_min
  const commuteMin = space.network_direct_min != null ? Number(space.network_direct_min.toFixed(2)) : space.commute_time_min
  const stayMin = space.stay_time_min

  if (hasPolygon) {
    const ellipsePolygon = L.polygon(polygonCoords, activityAreaStyle(color))
    ellipsePolygon.bindPopup(() => `
      <div style="font-size:15px;line-height:1.6;">
        <strong>${title()}</strong><br/>
        ${space.method === 'route_sample_union_ppa' ? t('routeSampleSummary', { n: space.sample_count, m: space.sample_interval_m }) + '<br/>' : ''}
        ${['directed_network_ppa', 'state_supernetwork_ppa', 'route_sample_union_ppa'].includes(space.method) ? t('envelopeExplain') + '<br/>' : ''}
        ${space.parking_states_evaluated ? t('parkingSummary', { available: space.eligible_parking_count, used: space.parking_states_evaluated }) + '<br/>' : ''}
        ${space.accessible_location_count != null ? `${t('uniquePlaces')}: ${space.accessible_location_count}<br/>` : ''}
        ${t('mapCenter')}: ${space.center_lat?.toFixed(4)}, ${space.center_lon?.toFixed(4)}<br/>
        ${commuteMin != null ? `${t('mapCommute')}: ${commuteMin} ${t('minutes')}<br/>` : ''}
        ${stayMin != null ? `${t('mapStay')}: ${stayMin} ${t('minutes')}<br/>` : ''}
        ${elasticMin != null ? `${t('mapSlack')}: ${elasticMin} ${t('minutes')}<br/>` : ''}
      </div>
    `)
    ellipsePolygon.addTo(layer)
  }

  const commuteRoute = space.commute_route
  const routeParts = Array.isArray(space.route_parts) && space.route_parts.length
    ? space.route_parts
    : (commuteRoute && commuteRoute.length >= 2
      ? [{ geometry: 'road', coords: commuteRoute }]
      : [])

  routeParts.forEach((part) => {
    const coords = part.coords
    if (!coords || coords.length < 2) return
    const geometry = part.geometry || (part.type === 'metro' || part.type === 'bus' ? 'transit_ride' : 'road')
    const isTransitRide = geometry === 'transit_ride'
    const isAnchorAccess = geometry === 'anchor_access'
    const isAccess = isAnchorAccess || geometry === 'transit_access'
    const routeLatLngs = coords.map((c) => [c[0], c[1]])
    const partColor = isTransitRide
      ? (part.type === 'metro' ? '#409eff' : '#67c23a')
      : color
    L.polyline(routeLatLngs, {
      smoothFactor: 0,
      color: partColor,
      weight: isTransitRide ? 5 : 3,
      opacity: isTransitRide ? 0.95 : 0.75,
      dashArray: isAccess ? '8, 6' : null
    })
      .bindPopup(() =>
        `${title()} · ${
          isAccess ? t(isAnchorAccess ? 'anchorAccess' : 'mapAccessWalk')
            : (part.type ? t.mode(part.type) : t('commuteRoute'))
        }${
          commuteMin != null ? ` (${t('mapCommute')}: ${commuteMin} ${t('minutes')})` : ''
        }`
      )
      .addTo(layer)
  })
}

function updateActivitySpaceLayer(activitySpaceData) {
  if (!map.value) return

  if (activitySpaceLayer) {
    map.value.removeLayer(activitySpaceLayer)
    activitySpaceLayer = null
  }

  if (!activitySpaceData) return

  const spaces = Array.isArray(activitySpaceData.spaces) && activitySpaceData.spaces.length
    ? activitySpaceData.spaces
    : (activitySpaceData.geometry || activitySpaceData.polygon || activitySpaceData.commute_route ? [activitySpaceData] : [])
  if (!spaces.length) return

  activitySpaceLayer = L.layerGroup()
  spaces.forEach((space, i) => {
    addActivitySpaceEllipseToLayer(activitySpaceLayer, space, i, spaces.length)
  })

  if (activitySpaceData.input_points && activitySpaceData.input_points.length > 0) {
    activitySpaceData.input_points.forEach((point, index) => {
      const typed = activitySpaceData.input_points_with_type?.[index] || {}
      const type = typed.type || 'other'
      const label = String(typed.name || '').trim() || `位置 ${index + 1}`
      const colors = { home: '#67c23a', work: '#409eff', other: '#909399' }
      const icons = { home: '🏠', work: '💼', other: '📍' }
      const marker = L.circleMarker([point[0], point[1]], {
        radius: 6,
        fillColor: colors[type] || '#909399',
        color: '#fff',
        weight: 2,
        opacity: 1,
        fillOpacity: 0.9
      })
      marker.bindPopup(() => `${icons[type] || '📍'} ${escapeHtml(t.place(label))}`)
      marker.addTo(activitySpaceLayer)
    })
  }

  activitySpaceLayer.addTo(map.value)
}

function updateActivityRangeMarkersLayer(markers) {
  if (!map.value) return
  if (activityRangeMarkersLayer) {
    map.value.removeLayer(activityRangeMarkersLayer)
    activityRangeMarkersLayer = null
  }
  if (!markers || !markers.length) return

  const formatRangeTime = (minutes) => {
    const total = Math.max(0, Math.round(Number(minutes) || 0))
    const h = Math.floor(total / 60) % 24
    const m = total % 60
    return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
  }

  activityRangeMarkersLayer = L.layerGroup()
  markers.forEach((m, idx) => {
    const timeStr = m.start_time != null && m.end_time != null
      ? `${formatRangeTime(m.start_time)}-${formatRangeTime(m.end_time)}`
      : ''
    const marker = L.circleMarker([m.lat, m.lng], {
      radius: 9,
      fillColor: '#409eff',
      color: '#fff',
      weight: 2,
      fillOpacity: 0.9
    })
    marker.bindPopup(() => `<b>${t('activityN', { n: idx + 1 })}: ${escapeHtml(t.place(m.name || m.label))}</b><br/>${timeStr}`)
    marker.addTo(activityRangeMarkersLayer)


    const icon = L.divIcon({
      className: 'activity-range-number-icon',
      html: `<div style="
        color:#fff;font-size:15px;font-weight:bold;text-align:center;
        line-height:18px;width:18px;height:18px;
      ">${idx + 1}</div>`,
      iconSize: [18, 18],
      iconAnchor: [9, 9]
    })
    L.marker([m.lat, m.lng], { icon, interactive: false }).addTo(activityRangeMarkersLayer)
  })
  activityRangeMarkersLayer.addTo(map.value)
}

function updateActivityRangePolygonsLayer(polygons) {
  if (!map.value) return
  if (activityRangePolygonsLayer) {
    map.value.removeLayer(activityRangePolygonsLayer)
    activityRangePolygonsLayer = null
  }
  if (!polygons || !polygons.length) return

  activityRangePolygonsLayer = L.layerGroup()
  const colors = ['#e6a23c', '#67c23a', '#409eff', '#f56c6c', '#909399']

  polygons.forEach((poly, idx) => {
    const latlngs = activityPolygonLatLngs(poly.geometry, poly.coords)
    if (!latlngs.length) return
    const color = colors[idx % colors.length]
    const polygon = L.polygon(latlngs, activityAreaStyle(color))
    const oneWayLabel = () => poly.one_way_minutes
      ? t('oneWayTime', { minutes: Math.round(poly.one_way_minutes) })
      : ''
    polygon.bindPopup(() =>
      `<b>${escapeHtml(t.place(poly.from))} → ${escapeHtml(t.place(poly.to))}</b><br/>${oneWayLabel()}`
    )
    polygon.addTo(activityRangePolygonsLayer)
  })
  activityRangePolygonsLayer.addTo(map.value)
}

function updateActivityRangePoisLayer(pois) {
  if (!map.value) return
  if (activityRangePoisLayer) {
    map.value.removeLayer(activityRangePoisLayer)
    activityRangePoisLayer = null
  }
  // 清除旧图例（包括大类图例，避免重叠）
  if (activityRangePoiLegendControl) {
    map.value.removeControl(activityRangePoiLegendControl)
    activityRangePoiLegendControl = null
  }
  if (poiLegendControl) {
    map.value.removeControl(poiLegendControl)
    poiLegendControl = null
  }
  if (!pois || !pois.length) return

  activityRangePoisLayer = L.layerGroup()
  pois.forEach(poi => {
    const marker = L.circleMarker([poi.lat, poi.lng], {
      radius: 5,
      fillColor: poi.color || '#909399',
      color: '#fff',
      weight: 1,
      fillOpacity: 0.75
    })
    marker.bindPopup(() =>
      `<b>${escapeHtml(t.place(poi.name || 'POI', poi.name_en))}</b><br/>${t('mapCategory')}: ${escapeHtml(t.text(poi.category_label))}<br/><small>${escapeHtml(t.place(poi.gap_info))}</small>`
    )
    marker.addTo(activityRangePoisLayer)
  })
  activityRangePoisLayer.addTo(map.value)

  createActivityRangePoiLegend(pois)
}

function createActivityRangePoiLegend(pois) {
  const subtypeLegend = new Map()
  pois.forEach(poi => {
    const label = poi.category_label || poi.category || '其他'
    const color = poi.color || '#909399'
    if (!subtypeLegend.has(label)) {
      subtypeLegend.set(label, color)
    }
  })
  if (subtypeLegend.size > 0) {
    let items = ''
    for (const [label, color] of subtypeLegend) {
      items += `<div style="display:flex;align-items:center;gap:6px;margin-bottom:3px;font-size:15px">
        <span style="display:inline-block;width:14px;height:14px;border-radius:50%;background:${color};flex-shrink:0"></span>
        <span style="color:#606266">${escapeHtml(t.text(label))}</span>
      </div>`
    }
    const LegendControl = L.Control.extend({
      options: { position: 'bottomright' },
      onAdd: () => {
        const div = L.DomUtil.create('div')
        div.style.cssText = 'background:rgba(255,255,255,0.9);padding:8px 12px;border-radius:6px;box-shadow:0 2px 6px rgba(0,0,0,0.15);font-family:sans-serif;max-height:300px;overflow-y:auto'
        div.innerHTML = `<div style="font-size:15px;font-weight:600;color:#303133;margin-bottom:6px">${t('mapPlaceTypes')}</div>` + items
        return div
      }
    })
    activityRangePoiLegendControl = new LegendControl()
    activityRangePoiLegendControl.addTo(map.value)
  }
}

watch([() => props.showAccessiblePois, () => props.accessiblePois], () => {
  nextTick(() => {
    updateAccessiblePoisLayer()
  })
}, { deep: true })

watch(() => props.activitySpaceData, (newData) => {
  nextTick(() => {
    updateActivitySpaceLayer(newData)
  })
}, { deep: true })

watch(() => props.activityRangeMarkers, (newVal) => {
  nextTick(() => { updateActivityRangeMarkersLayer(newVal) })
}, { deep: true })

watch(() => props.activityRangePolygons, (newVal) => {
  nextTick(() => { updateActivityRangePolygonsLayer(newVal) })
}, { deep: true })

watch(() => props.activityRangePois, (newVal) => {
  nextTick(() => { updateActivityRangePoisLayer(newVal) })
}, { deep: true })

defineExpose({
  map,
  panTo,
  resetToInitialState,
  setPersonalSelectionMode,
  updateAccessiblePoisLayer,
  clearAllLayers,
})

watch(() => props.accessibilityImage, (newImage) => {
  if (!props.mapReady) return
  if (newImage && props.accessibilityBounds) {
    nextTick(() => {
      displayAccessibilityLayer(newImage, props.accessibilityBounds)
    })
  } else {
    clearAccessibilityLayer()
    restoreBoundaryLayers()
  }
})

watch(() => props.accessibilityThresholdConfig, (newConfig) => {
  if (newConfig && accessibilityLayer) {
    nextTick(() => {

      createAccessibilityLegend()
    })
  }
}, { deep: true })

watch(() => [props.heatmapOpacity, props.accessibilityOpacity], () => {
  applyHeatmapOpacityToLayers()
})

function applyLayerMode(mode) {
  if (!map.value) return

  if (accessibilityLegendControl) {
    map.value.removeControl(accessibilityLegendControl)
    accessibilityLegendControl = null
  }
  if (equityLegendControl) {
    map.value.removeControl(equityLegendControl)
    equityLegendControl = null
  }
  if (odiLegendControl) {
    map.value.removeControl(odiLegendControl)
    odiLegendControl = null
  }

  if (mode === 'equity') {
    if (accessibilityLayer) accessibilityLayer.setOpacity(0)
    if (odiLayer) odiLayer.setOpacity(0)
    if (carbonBudgetRasterLayer) carbonBudgetRasterLayer.setOpacity(0)
    if (!equityLayer && props.equityImage && props.equityBounds) {
      displayEquityLayer(props.equityImage, props.equityBounds)
    } else if (equityLayer) {
      equityLayer.setOpacity(getHeatmapOpacity())
      equityLayer.bringToFront()
      createEquityLegend()
    }
    return
  }

  if (mode === 'odi') {
    if (accessibilityLayer) accessibilityLayer.setOpacity(0)
    if (equityLayer) equityLayer.setOpacity(0)
    if (carbonBudgetRasterLayer) carbonBudgetRasterLayer.setOpacity(0)
    if (odiLayer) {
      odiLayer.setOpacity(getHeatmapOpacity())
      odiLayer.bringToFront()
      createODILegend()
    }
    return
  }

  if (equityLayer) equityLayer.setOpacity(0)
  if (odiLayer) odiLayer.setOpacity(0)
  if (carbonBudgetRasterLayer) {
    carbonBudgetRasterLayer.setOpacity(isCarbonBudgetLayerActive() ? getHeatmapOpacity() : 0)
    if (isCarbonBudgetLayerActive()) {
      carbonBudgetRasterLayer.bringToFront()
    }
  }
  // 若可达性图层被清空（如 fairness 流程中 resetToInitialState 调用后），需根据 image 重建
  if (!accessibilityLayer && props.accessibilityImage && props.accessibilityBounds) {
    displayAccessibilityLayer(props.accessibilityImage, props.accessibilityBounds)
  }
  if (accessibilityLayer) {
    accessibilityLayer.setOpacity(getHeatmapOpacity())
    accessibilityLayer.bringToFront()
    createAccessibilityLegend()
  }
}

watch(() => props.equityImage, (newImage) => {
  if (!props.mapReady) return
  if (newImage && props.equityBounds) {
    nextTick(() => {
      displayEquityLayer(newImage, props.equityBounds)
    })
  } else if (props.mapLayerMode === 'equity') {
    clearEquityLayer()
  }
})

watch(() => props.equityViewMode, () => {
  if (equityLayer && props.mapLayerMode === 'equity') {
    createEquityLegend()
  }
})

// equityLayer 由 equityImage watch 驱动（后端 /api/get_equity_heatmap_image）

watch(() => props.odiImage, (img) => {
  if (!props.mapReady) return
  if (!map.value) return

  if (odiLayer) {
    map.value.removeLayer(odiLayer)
    odiLayer = null
  }

  if (!img || !props.equityBounds) {
    if (odiLegendControl) {
      map.value.removeControl(odiLegendControl)
      odiLegendControl = null
    }
    return
  }

  const b = props.equityBounds

  const minLat = b.west    // 纬度
  const maxLat = b.east    // 纬度
  const minLng = b.south   // 经度
  const maxLng = b.north   // 经度

  odiLayer = L.imageOverlay(
    img,
    L.latLngBounds(
      [minLat, minLng],
      [maxLat, maxLng]
    ),
    { opacity: getHeatmapOpacity(), interactive: false }
  ).addTo(map.value)

  applyLayerMode(props.mapLayerMode)
})

watch(() => props.mapLayerMode, (mode) => {
  if (!props.mapReady) return
  applyLayerMode(mode)
})

watch(() => props.carbonBudgetResults, (newResults) => {
  if (!props.mapReady) return
  if (newResults && newResults.icb_raster) {
    nextTick(() => {
      updateCarbonBudgetDisplay()
    })
  } else {
    clearCarbonBudgetLayer()
  }
}, { deep: true })

watch(() => props.carbonBudgetDisplayMode, () => {
  if (!props.mapReady) return
  const mode = props.carbonBudgetDisplayMode
  if (mode === 'accessibility') {
    clearCarbonBudgetLayer()
    if (accessibilityLayer && map.value) {
      accessibilityLayer.bringToFront()
    } else if (props.accessibilityImage && props.accessibilityBounds) {
      displayAccessibilityLayer(props.accessibilityImage, props.accessibilityBounds)
    }
  } else {
    clearAccessibilityLayer()
    restoreBoundaryLayers()
    if (mode === 'icb' || mode === 'min_cb') {
      if (props.carbonBudgetResults?.icb_raster) {
        nextTick(() => {
          updateCarbonBudgetDisplay()
        })
      }
    } else if (mode === 'acc') {
      clearCarbonBudgetLayer()
    }
  }
})

watch(() => props.carbonBudgetDistrict, (newDistrict) => {
  if (props.carbonBudgetDisplayMode === 'accessibility') return
  if (newDistrict) {
    nextTick(() => {
      clearDistrictBoundary()
    })
  }
})

function setupMapHoverEvents() {
  if (!map.value) return

  map.value.on('moveend', function() {
    if (hoverInfo.value.visible) {
      hoverInfo.value.visible = false
    }
  })

  map.value.on('mousemove', function(e) {
    const now = Date.now()
    if (now - lastHoverUpdate < hoverThrottleMs) return
    lastHoverUpdate = now

    const { lat, lng } = e.latlng
    let found = false

    if (props.accessibilityData) {
      const bounds = props.accessibilityBounds
      if (bounds && lat >= bounds.south && lat <= bounds.north &&
          lng >= bounds.west && lng <= bounds.east) {
        const val = getAccessibilityValueAt(lat, lng)
        if (val !== null && !isNaN(val)) {
          hoverInfo.value.visible = true
          hoverInfo.value.value = val
          hoverInfo.value.type = 'accessibility'
          found = true
        }
      }
    }

    // 如果没有找到，检查碳预算数据（raster 模式：必须在边界内且当前为碳预算视图）
    if (!found && isCarbonBudgetLayerActive() && carbonBudgetRasterBounds.value) {
      const b = carbonBudgetRasterBounds.value
      if (lat >= b.south && lat <= b.north && lng >= b.west && lng <= b.east) {
        const val = getCarbonBudgetValueAt(lat, lng)
        if (val !== null && !isNaN(val)) {
          hoverInfo.value.visible = true
          hoverInfo.value.value = val
          hoverInfo.value.type = 'carbonBudget'
          found = true
        }
      }
    }

    if (!found) {
      hoverInfo.value.visible = false
      hoverInfo.value.value = null
      hoverInfo.value.type = null
    }
  })

  map.value.on('mouseout', function() {
    hoverInfo.value.visible = false
  })

  // 点击地图显示弹窗（选点模式下不显示，避免干扰）
  map.value.on('click', function(e) {
    if (props.personalSelectionMode || props.activityTravelPickMode || props.dailyRangePickMode) return
    const { lat, lng } = e.latlng
    const cellContent = () => {
      let content = null

      // 公平性 / 莫兰热力图：当前为 equity 模式时优先显示栅格像元信息
      if (props.mapLayerMode === 'equity' && props.equityData && props.equityBounds) {
        content = getEquityCellPopupHtml(lat, lng)
      }

      if (!content && props.accessibilityData) {
        const bounds = props.accessibilityBounds
        if (bounds && lat >= bounds.south && lat <= bounds.north &&
            lng >= bounds.west && lng <= bounds.east) {
          const val = getAccessibilityValueAt(lat, lng)
          const actVals = getAccessibilityActivityValueAt(lat, lng)
          if (val !== null && !isNaN(val)) {
            content = `<div style="font-size:15px;line-height:1.4;">${t('mapAccessScore')}: <b>${formatThresholdValue(val)}</b></div>`
            if (actVals && Object.keys(actVals).length > 0) {
              const lines = Object.entries(actVals)
                .filter(([, v]) => v !== null && v !== undefined)
                .map(([act, v]) => `${escapeHtml(getPoiLegendLabel(act))}: ${formatThresholdValue(v)}`)
                .join('<br>')
              if (lines) {
                content += `<div style="margin-top:6px;font-size:15px;color:#555;">${lines}</div>`
              }
            }
          }
        }
      }

      if (!content) {
        const b = carbonBudgetRasterBounds.value
        const inCarbonRaster = b && lat >= b.south && lat <= b.north && lng >= b.west && lng <= b.east
        if (inCarbonRaster) {
          const val = getCarbonBudgetValueAt(lat, lng)
          if (val !== null && !isNaN(val)) {
            const mode = props.carbonBudgetDisplayMode
            const label = carbonBudgetModeTitle(mode)
            const unit = mode === 'acc' ? '' : ` ${t('gramUnit')}`
            const fmt = formatThresholdValue(val)
            content = `<div style="font-size:15px;line-height:1.4;">${label}：<b>${fmt}${unit}</b></div>`
          }
        }
      }
      return content
    }

    if (cellContent()) {
      L.popup({
        autoClose: true,
        closeOnClick: true,
        offset: [0, -8]
      })
      .setLatLng([lat, lng])
      .setContent(cellContent)
      .openOn(map.value)
    }
  })
}

function panTo(lat, lng, zoom) {
  if (map.value && lat != null && lng != null) {
    const targetZoom = zoom || 15
    map.value.flyTo([lat, lng], targetZoom, { duration: 0.5 })
  }
}

function getAccessibilityValueAt(lat, lng) {
  if (!props.accessibilityData) return null

  const data = props.accessibilityData
  const bounds = data.bounds

  let col = Math.floor(((lng - bounds.west) / (bounds.east - bounds.west)) * data.width)
  let row = Math.floor(((lat - bounds.south) / (bounds.north - bounds.south)) * data.height)

  col = Math.min(data.width - 1, Math.max(0, col))
  row = Math.min(data.height - 1, Math.max(0, row))

  if (col >= 0 && col < data.width && row >= 0 && row < data.height) {
    const index = row * data.width + col
    return data.values[index]
  }

  return null
}

function getAccessibilityActivityValueAt(lat, lng) {
  if (!props.accessibilityActivityData) return null

  const bounds = props.accessibilityData?.bounds
  if (!bounds) return null

  let col = Math.floor(((lng - bounds.west) / (bounds.east - bounds.west)) * props.accessibilityData.width)
  let row = Math.floor(((lat - bounds.south) / (bounds.north - bounds.south)) * props.accessibilityData.height)

  col = Math.min(props.accessibilityData.width - 1, Math.max(0, col))
  row = Math.min(props.accessibilityData.height - 1, Math.max(0, row))

  const result = {}
  for (const [act, actData] of Object.entries(props.accessibilityActivityData)) {
    if (col >= 0 && col < actData.width && row >= 0 && row < actData.height) {
      const val = actData.values[row * actData.width + col]
      result[act] = val
    }
  }
  return result
}

/** 公平性栅格：扁平数组，row 0 为南侧（与可达性栅格一致） */
function getEquityRasterIndex(lat, lng) {
  const data = props.equityData
  if (!data?.bounds || !data.width || !data.height) return null
  const { north, south, west, east } = data.bounds
  if (lat < south || lat > north || lng < west || lng > east) return null
  const col = Math.min(data.width - 1, Math.max(0, Math.floor((lng - west) / (east - west) * data.width)))
  const row = Math.min(data.height - 1, Math.max(0, Math.floor((lat - south) / (north - south) * data.height)))
  return { row, col, index: row * data.width + col }
}

function getEquityCellPopupHtml(lat, lng) {
  const idx = getEquityRasterIndex(lat, lng)
  if (!idx) return null
  const data = props.equityData
  const moran = data.moranValues?.[idx.index]
  const pval = data.pvalueValues?.[idx.index]
  const z = data.zValues?.[idx.index]
  const cl = data.clusterValues?.[idx.index]
  const clusterNames = {
    0: '无数据',
    1: '低-低聚集 (LL)',
    2: '低-高聚集 (LH)',
    3: '高-低聚集 (HL)',
    4: '高-高聚集 (HH)'
  }
  const viewMode = props.equityViewMode || 'cluster'

  if (viewMode === 'gdp') {
    const beta = data.gwrGdpValues?.[idx.index]
    if (beta === null || beta === undefined || (typeof beta === 'number' && isNaN(beta))) {
      return `<div style="font-size:15px;color:#666;">${t.text('该栅格无有效 GWR β₁ 系数')}</div>`
    }
    let html = '<div style="font-size:15px;line-height:1.55;">'
    html += `<div style="font-weight:600;margin-bottom:4px;">${t.text('GWR · 人均 GDP 系数 β₁')}</div>`
    html += `<div>${t.text('局部系数')}: <b>${formatThresholdValue(beta)}</b></div>`
    html += `<div style="font-size:15px;color:#909399;margin-top:4px;">${t.text('Y=可达性；X₁=人均GDP（log）')}</div>`
    html += '</div>'
    return html
  }

  if (viewMode === 'population') {
    const beta = data.gwrPopValues?.[idx.index]
    if (beta === null || beta === undefined || (typeof beta === 'number' && isNaN(beta))) {
      return `<div style="font-size:15px;color:#666;">${t.text('该栅格无有效 GWR β₂ 系数')}</div>`
    }
    let html = '<div style="font-size:15px;line-height:1.55;">'
    html += `<div style="font-weight:600;margin-bottom:4px;">${t.text('GWR · 人口密度系数 β₂')}</div>`
    html += `<div>${t.text('局部系数')}: <b>${formatThresholdValue(beta)}</b></div>`
    html += `<div style="font-size:15px;color:#909399;margin-top:4px;">${t.text('Y=可达性；X₂=人口密度（log，人/km²）')}</div>`
    html += '</div>'
    return html
  }

  if (viewMode === 'significance') {
    if (pval === null || pval === undefined || (typeof pval === 'number' && isNaN(pval))) {
      return `<div style="font-size:15px;color:#666;">${t.text('该栅格无有效 P 值')}<br/><span style="font-size:15px;">${t.text('（多为无效可达性像元）')}</span></div>`
    }
    const p = Number(pval)
    const sigLabel = p < 0.05 ? '显著 (p &lt; 0.05)' : '不显著 (p ≥ 0.05)'
    const sigColor = p < 0.05 ? '#c0392b' : '#606266'
    let html = '<div style="font-size:15px;line-height:1.55;">'
    html += `<div style="font-weight:600;margin-bottom:4px;">${t.text('LISA 显著性 · 像元信息')}</div>`
    html += `<div>${t.text('P 值（双侧）')}: <b>${formatThresholdValue(p)}</b></div>`
    html += `<div style="color:${sigColor};">${t.text('检验结论')}: <b>${t.text(sigLabel)}</b></div>`
    if (moran !== null && moran !== undefined && !(typeof moran === 'number' && isNaN(moran))) {
      html += `<div>${t.text('观测局部 Moran')} <i>I</i> = <b>${formatThresholdValue(moran)}</b></div>`
    }
    html += '</div>'
    return html
  }

  if (moran === null || moran === undefined || (typeof moran === 'number' && isNaN(moran))) {
    return `<div style="font-size:15px;color:#666;">${t.text('该栅格无有效莫兰指数')}<br/><span style="font-size:15px;">${t.text('（多为无效可达性像元）')}</span></div>`
  }
  let html = '<div style="font-size:15px;line-height:1.55;">'
  html += `<div style="font-weight:600;margin-bottom:4px;">${t.text('空间公平性 · 像元信息')}</div>`
  html += `<div>${t.text('局部莫兰指数')} <i>I</i> = <b>${formatThresholdValue(moran)}</b></div>`
  if (z !== null && z !== undefined && !(typeof z === 'number' && isNaN(z))) {
    html += `<div><i>Z</i> ${t.text('值')}: <b>${formatThresholdValue(z)}</b></div>`
  }
  if (cl !== null && cl !== undefined && !(typeof cl === 'number' && isNaN(cl))) {
    const cid = Math.round(Number(cl))
    html += `<div>${t.text('LISA 类别')}: <b>${t.text(clusterNames[cid] ?? cid)}</b></div>`
  }
  html += '</div>'
  return html
}

function getCarbonBudgetValueAt(lat, lng) {
  const mode = props.carbonBudgetDisplayMode


  if (mode !== 'icb' && mode !== 'imb' && mode !== 'acc' && mode !== 'min_cb') return null
  if (!carbonBudgetRasterBounds.value) return null
  const b = carbonBudgetRasterBounds.value
  if (lng < b.west || lng > b.east || lat < b.south || lat > b.north) return null
  const w = carbonBudgetRasterWidth.value, h = carbonBudgetRasterHeight.value
  if (w <= 0 || h <= 0) return null
  const col = Math.floor((lng - b.west) / (b.east - b.west) * w)
  const row = Math.floor((lat - b.south) / (b.north - b.south) * h)
  if (col < 0 || col >= w || row < 0 || row >= h) return null
  return carbonBudgetRasterData.value?.[row * w + col]
}

function resetToInitialState(options = {}) {
  const resetView = options.resetView !== false

  if (!map.value) return

  clearAccessibilityLayer()
  clearEquityLayer()
  if (odiLayer) {
    map.value.removeLayer(odiLayer)
    odiLayer = null
  }
  if (odiLegendControl) {
    map.value.removeControl(odiLegendControl)
    odiLegendControl = null
  }
  clearCarbonBudgetLayer()
  clearDistrictBoundary()


  clearAccessiblePois()

  clearActivitySpaceLayer()

  if (personalMarkersLayer && map.value) {
    map.value.removeLayer(personalMarkersLayer)
    personalMarkersLayer = null
  }

  if (personalRouteLayer && map.value) {
    map.value.removeLayer(personalRouteLayer)
    personalRouteLayer = null
  }

  if (activityTravelMarkersLayer && map.value) {
    map.value.removeLayer(activityTravelMarkersLayer)
    activityTravelMarkersLayer = null
  }

  if (recommendRoutesLayer && map.value) {
    map.value.removeLayer(recommendRoutesLayer)
    recommendRoutesLayer = null
  }
  removeRecommendRouteArrowsPane()

  if (activityRangeMarkersLayer && map.value) {
    map.value.removeLayer(activityRangeMarkersLayer)
    activityRangeMarkersLayer = null
  }
  if (activityRangePolygonsLayer && map.value) {
    map.value.removeLayer(activityRangePolygonsLayer)
    activityRangePolygonsLayer = null
  }
  if (activityRangePoisLayer && map.value) {
    map.value.removeLayer(activityRangePoisLayer)
    activityRangePoisLayer = null
  }

  if (equityLegendControl && map.value) {
    map.value.removeControl(equityLegendControl)
    equityLegendControl = null
  }

  map.value.closePopup()
  hoverInfo.value.visible = false
  hoverInfo.value.value = null
  hoverInfo.value.type = null

  if (resetView) {
    fitDefaultView()
  }


  restoreBoundaryLayers()
}

function setupZoomSync() {
  if (!map.value) return

  const resetOverlayBounds = () => {
    if (accessibilityLayer && props.accessibilityBounds) {
      const b = props.accessibilityBounds
      accessibilityLayer.setBounds([
        [b.south, b.west],
        [b.north, b.east]
      ])
    }
    if (equityLayer && props.equityBounds) {
      const b = props.equityBounds
      equityLayer.setBounds([
        [b.south, b.west],
        [b.north, b.east]
      ])
    }
    if (odiLayer && props.equityBounds) {
      const b = props.equityBounds
      odiLayer.setBounds([
        [b.south, b.west],
        [b.north, b.east]
      ])
    }
    if (carbonBudgetRasterLayer && carbonBudgetRasterBounds.value) {
      const b = carbonBudgetRasterBounds.value
      carbonBudgetRasterLayer.setBounds([
        [b.south, b.west],
        [b.north, b.east]
      ])
    }
  }

  map.value.on('zoomend', resetOverlayBounds)
  map.value.on('moveend', resetOverlayBounds)
}

function displayAccessibilityLayer(imageUrl, bounds) {
  if (!map.value) return

  clearAccessibilityLayer()

  if (bounds && bounds.north && bounds.south && bounds.west && bounds.east) {
    accessibilityLayer = L.imageOverlay(imageUrl, [
      [bounds.south, bounds.west],
      [bounds.north, bounds.east]
    ], {
      opacity: getHeatmapOpacity(),
      interactive: true
    }).addTo(map.value)
    accessibilityLayer.bringToFront()
    // 碳预算模块不显示城市边界线


    createAccessibilityLegend()


    const layerBounds = [
      [bounds.south, bounds.west],
      [bounds.north, bounds.east]
    ]
    map.value.fitBounds(layerBounds, { padding: [20, 20] })

    console.log('可达性图层已添加')
  }
}

function clearEquityLayer() {
  if (equityLayer && map.value) {
    map.value.removeLayer(equityLayer)
    equityLayer = null
  }
  if (equityLegendControl && map.value) {
    map.value.removeControl(equityLegendControl)
    equityLegendControl = null
  }
}

function displayEquityLayer(imageUrl, bounds) {
  if (!map.value || !imageUrl || !bounds) return

  clearEquityLayer()

  if (!bounds.north || !bounds.south || !bounds.west || !bounds.east) {
    console.warn('[MapViz] equity bounds 无效，跳过显示:', bounds)
    return
  }

  equityLayer = L.imageOverlay(imageUrl, [
    [bounds.south, bounds.west],
    [bounds.north, bounds.east]
  ], {
    opacity: getHeatmapOpacity(),
    interactive: false
  }).addTo(map.value)

  if (carbonBudgetRasterLayer) {
    carbonBudgetRasterLayer.setOpacity(0)
  }

  equityLayer.bringToFront()
  createEquityLegend()

  if (
    bounds.north - bounds.south < 45 &&
    bounds.east - bounds.west < 45
  ) {
    map.value.fitBounds([
      [bounds.south, bounds.west],
      [bounds.north, bounds.east]
    ], { padding: [20, 20] })
  }

  console.log('[MapViz] 公平性栅格图层已添加')
}

function clearAccessibilityLayer() {
  if (accessibilityLayer && map.value) {
    map.value.removeLayer(accessibilityLayer)
    accessibilityLayer = null
  }
  if (accessibilityLegendControl && map.value) {
    map.value.removeControl(accessibilityLegendControl)
    accessibilityLegendControl = null
  }
}

function clearActivitySpaceLayer() {
  if (activitySpaceLayer && map.value) {
    map.value.removeLayer(activitySpaceLayer)
    activitySpaceLayer = null
  }
}

function clearAllLayers() {
  clearAccessibilityLayer()
  clearCarbonBudgetLayer()
  clearDistrictBoundary()
  clearPersonalMarkers()
  clearPersonalRoute()
  clearAccessiblePois()

  if (activityRangePoisLayer) {
    map.value.removeLayer(activityRangePoisLayer)
    activityRangePoisLayer = null
  }
  if (activityRangePoiLegendControl) {
    map.value.removeControl(activityRangePoiLegendControl)
    activityRangePoiLegendControl = null
  }

  if (activitySpaceLayer) {
    map.value.removeLayer(activitySpaceLayer)
    activitySpaceLayer = null
  }
  clearEquityLayer()
  if (odiLayer) {
    map.value.removeLayer(odiLayer)
    odiLayer = null
  }
  if (odiLegendControl) {
    map.value.removeControl(odiLegendControl)
    odiLegendControl = null
  }

  if (carbonBudgetLegendControl) {
    map.value.removeControl(carbonBudgetLegendControl)
    carbonBudgetLegendControl = null
  }

  carbonBudgetRasterData.value = null
  carbonBudgetRasterBounds.value = null
  carbonBudgetRasterWidth.value = 0
  carbonBudgetRasterHeight.value = 0
  carbonBudgetHeatmapColorConfig.value = null
}

function restoreBoundaryLayers() {
  if (!map.value) return
  if (props.carbonBudgetResults || props.carbonBudgetDisplayMode !== 'accessibility') {
    clearDistrictBoundary()
    return
  }
  if (props.carbonBudgetResults && props.carbonBudgetDistrict && districtBoundaryLayer && !map.value.hasLayer(districtBoundaryLayer)) {
    districtBoundaryLayer.addTo(map.value)
    districtBoundaryLayer.bringToFront()
  } else if (nanjingBoundaryLayer && !map.value.hasLayer(nanjingBoundaryLayer)) {
    nanjingBoundaryLayer.addTo(map.value)
  }
}

function createAccessibilityLegend() {
  if (!map.value) return

  if (accessibilityLegendControl) {
    map.value.removeControl(accessibilityLegendControl)
  }


  const config = props.accessibilityThresholdConfig || {
    thresholds: [],
    colors: [
      '#313695', '#4575b4', '#74add1', '#abd9e9', '#ffffbf',
      '#fee090', '#fdae61', '#f46d43', '#d73027'
    ],
    vmax: 1
  }

  const colors = config.colors || [
    '#313695', '#4575b4', '#74add1', '#abd9e9', '#ffffbf',
    '#fee090', '#fdae61', '#f46d43', '#d73027'
  ]
  const hasZeroBucket = config.has_zero_bucket
    && Array.isArray(config.display_bounds)
    && config.display_bounds.length === colors.length + 1


  let legendItemsHtml = ''
  if (hasZeroBucket) {
    const bounds = config.display_bounds
    for (let i = 0; i < colors.length; i++) {
      const lower = bounds[i]
      const upper = bounds[i + 1]
      const label = i === 0 ? '0' : formatThresholdRange(lower, upper)
      const color = colors[i] || colors[colors.length - 1]
      legendItemsHtml += `
      <div class="legend-item">
        <div class="legend-color" style="background-color: ${color}"></div>
        <div class="legend-label">${label}</div>
      </div>
    `
    }
  } else {
  const thresholds = config.thresholds && config.thresholds.length > 0
    ? config.thresholds
    : [0, 0.5, 1, 2, 5, 10, 20, 50, 100]
  const vmaxLegend = (config.vmax != null && Number.isFinite(Number(config.vmax)))
    ? Number(config.vmax)
    : null
  const dataMax = (config.data_max != null && Number.isFinite(Number(config.data_max)))
    ? Number(config.data_max)
    : vmaxLegend

  for (let i = 0; i < thresholds.length; i++) {
    const lower = thresholds[i]
    const upper = i < thresholds.length - 1 ? thresholds[i + 1] : null
    let label
    if (upper !== null) {
      label = formatThresholdRange(lower, upper)
    } else if (dataMax != null && dataMax > lower + 1e-9) {
      label = formatThresholdRange(lower, dataMax)
    } else if (vmaxLegend != null && vmaxLegend > lower + 1e-9) {
      label = formatThresholdRange(lower, vmaxLegend)
    } else {
      label = `${formatThresholdValue(lower)}+`
    }
    const color = colors[i] || colors[colors.length - 1]
    legendItemsHtml += `
      <div class="legend-item">
        <div class="legend-color" style="background-color: ${color}"></div>
        <div class="legend-label">${label}</div>
      </div>
    `
  }
  }

  const LegendControl = L.Control.extend({
    options: {
      position: 'bottomright'
    },
    onAdd: function(map) {
      const div = L.DomUtil.create('div', 'accessibility-legend')
      div.innerHTML = `
        <div class="legend-title">${t('mapAccessScore')}</div>
        <div class="legend-scale">
          ${legendItemsHtml}
        </div>
      `
      return div
    }
  })

  accessibilityLegendControl = new LegendControl()
  accessibilityLegendControl.addTo(map.value)
}

// 格式化阈值区间显示（自适应小数位，避免 12.77-12.77）
function formatThresholdRange(lower, upper) {
  const lo = formatThresholdValue(lower)
  const hi = formatThresholdValue(upper)
  if (lo === hi) return lo
  return `${lo}-${hi}`
}

/** 碳预算图例：克取整，并保留千分位 */
function formatLegendInteger(value) {
  const v = Number(value)
  if (!Number.isFinite(v)) return '—'
  return Math.round(v).toLocaleString('en-US')
}

function formatLegendIntegerRange(lo, hi) {
  const a = formatLegendInteger(lo)
  const b = formatLegendInteger(hi)
  return a === b ? a : `${a}–${b}`
}

/** 结果数值：最多保留两位小数 */
function formatThresholdValue(value) {
  const v = Number(value)
  if (!Number.isFinite(v)) return '—'
  const rounded = Math.round(v * 100) / 100
  if (Math.abs(rounded) >= 100) {
    return rounded.toLocaleString('zh-CN', {
      maximumFractionDigits: 2,
      minimumFractionDigits: 0,
    })
  }
  if (Math.abs(rounded - Math.round(rounded)) < 1e-9) {
    return String(Math.round(rounded))
  }
  return rounded.toFixed(2)
}

function equityClassLegendRows(colors, labels) {
  let html = ''
  for (let i = 0; i < colors.length; i++) {
    html += `
      <div class="legend-item">
        <div class="legend-color" style="background-color: ${colors[i]}"></div>
        <div class="legend-label">${escapeHtml(t.text(labels[i]))}</div>
      </div>`
  }
  return html
}

function createEquityLegend() {
  if (!map.value) return

  if (equityLegendControl) {
    map.value.removeControl(equityLegendControl)
    equityLegendControl = null
  }

  const mode = props.equityViewMode || 'cluster'
  const incoming = props.equityData?.colorConfig
  const cfg = incoming && (!incoming.view || incoming.view === mode) ? incoming : null
  const fallback = mode === 'significance'
    ? {
        legend_title: 'LISA 显著性（P 值）',
        colors: ['#7f0000', '#d7301f', '#fc8d59', '#fdcc8a', '#fff7bc'],
        labels: ['p ≤ 0.01', '0.01 < p ≤ 0.05', '0.05 < p ≤ 0.10', '0.10 < p ≤ 0.20', 'p > 0.20']
      }
    : mode === 'gdp' || mode === 'population'
      ? {
          legend_title: mode === 'gdp' ? 'GWR · 人均 GDP 系数 β₁' : 'GWR · 人口密度系数 β₂',
          colors: ['#40004b', '#762a83', '#9970ab', '#c2a5cf', '#d48cc8', '#b6e3a8', '#a6dba0', '#5aae61', '#00441b'],
          labels: []
        }
      : {
          legend_title: 'LISA 聚类分析',
          colors: ['#08519c', '#92c5de', '#f4a582', '#ca0020'],
          labels: ['低-低聚集 (LL)', '低-高离群 (LH)', '高-低离群 (HL)', '高-高聚集 (HH)']
        }
  const colors = Array.isArray(cfg?.colors) && cfg.colors.length ? cfg.colors : fallback.colors
  let labels = Array.isArray(cfg?.labels) && cfg.labels.length === colors.length
    ? cfg.labels
    : fallback.labels
  const bounds = Array.isArray(cfg?.display_bounds) ? cfg.display_bounds : []
  if (labels.length !== colors.length && bounds.length === colors.length + 1) {
    labels = colors.map((_, i) => formatThresholdRange(bounds[i], bounds[i + 1]))
  }
  const legendTitle = cfg?.legend_title || fallback.legend_title
  const legendItems = equityClassLegendRows(colors, labels)

  const LegendControl = L.Control.extend({
    options: { position: 'bottomright' },

    onAdd: function () {
      const div = L.DomUtil.create('div', 'equity-legend')

      div.innerHTML = `
        <div class="legend-title">${escapeHtml(t.text(legendTitle))}</div>
        <div class="legend-scale">
          ${legendItems}
        </div>
      `

      return div
    }
  })

  equityLegendControl = new LegendControl()
  equityLegendControl.addTo(map.value)
}

function createODILegend() {
  if (!map.value) return
  if (odiLegendControl) {
    map.value.removeControl(odiLegendControl)
    odiLegendControl = null
  }

  const LegendControl = L.Control.extend({
    options: { position: 'bottomright' },
    onAdd: function() {
      const div = L.DomUtil.create('div', 'odi-legend')
      div.innerHTML = `
        <div class="legend-title">ODI</div>
        <div class="legend-scale">
          <div class="legend-item">
            <div class="legend-color" style="background-color: #1a9850"></div>
            <div class="legend-label">0–0.2</div>
          </div>
          <div class="legend-item">
            <div class="legend-color" style="background-color: #91cf60"></div>
            <div class="legend-label">0.2–0.4</div>
          </div>
          <div class="legend-item">
            <div class="legend-color" style="background-color: #fee08b"></div>
            <div class="legend-label">0.4–0.6</div>
          </div>
          <div class="legend-item">
            <div class="legend-color" style="background-color: #fc8d59"></div>
            <div class="legend-label">0.6–0.8</div>
          </div>
          <div class="legend-item">
            <div class="legend-color" style="background-color: #d73027"></div>
            <div class="legend-label">0.8–1</div>
          </div>
        </div>
      `
      return div
    }
  })
  odiLegendControl = new LegendControl()
  odiLegendControl.addTo(map.value)
}

async function updateCarbonBudgetDisplay() {
  if (!map.value) return
  clearCarbonBudgetLayer()
  const mode = props.carbonBudgetDisplayMode

  const heatmapMode = mode === 'acc' ? 'icb' : mode
  if (heatmapMode === 'icb' || heatmapMode === 'min_cb') {
    await fetchCarbonBudgetHeatmap(heatmapMode)
  } else {
    return
  }

  createCarbonBudgetLegend(mode)

  if (carbonBudgetRasterBounds.value) {
    const b = carbonBudgetRasterBounds.value
    map.value.fitBounds([[b.south, b.west], [b.north, b.east]], { padding: [20, 20] })
  }
}

// 从 API 获取碳预算热力图图像（与可达性模块一致，地图缩放时 setBounds 重置位置）
async function fetchCarbonBudgetHeatmap(mode) {
  const gen = ++carbonBudgetHeatmapFetchGen
  try {
    const resp = await fetch(`http://127.0.0.1:5000/api/get_carbon_budget_heatmap_image?mode=${mode}`)
    const data = await resp.json()
    if (gen !== carbonBudgetHeatmapFetchGen || props.carbonBudgetDisplayMode !== mode) {
      return
    }
    if (!data.success) {
      console.warn('[碳预算热力图] API 返回失败:', mode, data.message || data.error)
      return
    }

    carbonBudgetRasterData.value = data.raster_data
    carbonBudgetRasterWidth.value = data.width
    carbonBudgetRasterHeight.value = data.height
    carbonBudgetRasterBounds.value = data.bounds
    carbonBudgetHeatmapColorConfig.value = data.color_config || null

    const imageUrl = `data:image/png;base64,${data.image_data}`
    const b = data.bounds

    carbonBudgetRasterLayer = L.imageOverlay(imageUrl, [
      [b.south, b.west],
      [b.north, b.east]
    ], { opacity: isCarbonBudgetLayerActive() ? getHeatmapOpacity() : 0, interactive: false })
    carbonBudgetRasterLayer.addTo(map.value)
    if (isCarbonBudgetLayerActive()) {
      carbonBudgetRasterLayer.bringToFront()
    }

    if (props.carbonBudgetResults && !props.carbonBudgetResults.stats && data.stats) {
      props.carbonBudgetResults.stats = data.stats
    }
  } catch (e) {
    if (gen === carbonBudgetHeatmapFetchGen) {
      console.error('[碳预算热力图] 获取热力图失败:', mode, e)
    }
  }
}

function clearCarbonBudgetLayer() {
  if (carbonBudgetMarkersLayer && map.value) {
    map.value.removeLayer(carbonBudgetMarkersLayer)
    carbonBudgetMarkersLayer = null
  }
  if (carbonBudgetRasterLayer && map.value) {
    map.value.removeLayer(carbonBudgetRasterLayer)
    carbonBudgetRasterLayer = null
  }
  if (carbonBudgetLegendControl && map.value) {
    map.value.removeControl(carbonBudgetLegendControl)
    carbonBudgetLegendControl = null
  }
  carbonBudgetHeatmapColorConfig.value = null
}

async function loadDistrictBoundary(districtName, autoFitBounds = true) {
  if (!map.value) return

  // 增加请求ID，防止旧请求覆盖新请求
  const requestId = ++lastBoundaryRequestId

  clearDistrictBoundary()


  const requestDistrict = districtName || '全部区域'

  try {
    const city = encodeURIComponent(selectedCity?.value || '南京')
    const response = await fetch(`http://127.0.0.1:5000/api/get_district_boundary?district=${encodeURIComponent(requestDistrict)}&city=${city}&t=${Date.now()}`)

    // 如果请求ID不匹配（已有更新的请求），则丢弃结果
    if (requestId !== lastBoundaryRequestId) {
      console.log('丢弃过期的边界数据请求', requestId)
      return
    }

    if (!response.ok) {
      console.warn('无法获取区域边界数据，使用矩形边界')
      createSimpleBoundary(requestDistrict)
      return
    }

    const data = await response.json().catch(() => null)
    if (!data || !data.success || !data.geojson) {
      console.warn('区域边界数据无效，使用矩形边界')
      createSimpleBoundary(requestDistrict)
      return
    }

    clearDistrictBoundary()

    districtBoundaryLayer = L.geoJSON(data.geojson, {
      style: {
        color: '#3388ff',
        weight: 3,
        opacity: 0.8,
        fillColor: 'transparent',
        fillOpacity: 0
      }
    })
    const showingAccessibility = accessibilityLayer && map.value.hasLayer(accessibilityLayer)
    if (!showingAccessibility) {
      districtBoundaryLayer.addTo(map.value)
      districtBoundaryLayer.bringToFront()
    }
    if (carbonBudgetMarkersLayer) {
      carbonBudgetMarkersLayer.bringToFront()
      districtBoundaryLayer.bringToFront()
    }

    if (autoFitBounds && districtBoundaryLayer.getBounds().isValid()) {
      map.value.fitBounds(districtBoundaryLayer.getBounds(), { padding: [20, 20] })
    }
  } catch (error) {
    if (requestId !== lastBoundaryRequestId) return
    console.error('加载区域边界失败:', error)
    createSimpleBoundary(requestDistrict)
  }
}

// 备用方案：不再绘制矩形边界，避免出现区域外包络框
function createSimpleBoundary(districtName) {
  console.warn('未加载到有效区域边界，已跳过矩形备用边界绘制:', districtName)
}

function clearDistrictBoundary() {
  if (districtBoundaryLayer && map.value) {
    map.value.removeLayer(districtBoundaryLayer)
    districtBoundaryLayer = null
  }
}

function interpolateColor(color1, color2, t) {
  const c1 = hexToRgb(color1)
  const c2 = hexToRgb(color2)
  const r = Math.round(c1.r + (c2.r - c1.r) * t)
  const g = Math.round(c1.g + (c2.g - c1.g) * t)
  const b = Math.round(c1.b + (c2.b - c1.b) * t)
  return `rgb(${r}, ${g}, ${b})`
}

function hexToRgb(hex) {
  const result = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex)
  return result ? {
    r: parseInt(result[1], 16),
    g: parseInt(result[2], 16),
    b: parseInt(result[3], 16)
  } : { r: 0, g: 0, b: 0 }
}

// 获取可达性颜色（支持动态阈值；0 值灰色，非 0 按 display_bounds 分段）
function getAccessibilityColor(value) {
  const config = props.accessibilityThresholdConfig || {
    thresholds: [],
    colors: [
      '#313695', '#4575b4', '#74add1', '#abd9e9', '#ffffbf',
      '#fee090', '#fdae61', '#f46d43', '#d73027'
    ],
    vmax: 1
  }

  const colors = config.colors || [
    '#313695', '#4575b4', '#74add1', '#abd9e9', '#ffffbf',
    '#fee090', '#fdae61', '#f46d43', '#d73027'
  ]
  const bounds = config.display_bounds

  if (config.has_zero_bucket && bounds?.length === colors.length + 1) {
    if (value < bounds[1]) {
      return config.zero_color || '#bdbdbd'
    }
    for (let i = 1; i < colors.length; i++) {
      const lo = bounds[i]
      const hi = bounds[i + 1]
      const last = i === colors.length - 1
      if (last) {
        if (value >= lo && value <= hi) return colors[i]
      } else if (value >= lo && value < hi) {
        return colors[i]
      }
    }
    if (value >= bounds[bounds.length - 2]) return colors[colors.length - 1]
    return config.zero_color || '#bdbdbd'
  }

  const thresholds = config.thresholds && config.thresholds.length > 0
    ? config.thresholds
    : [0, 0.5, 1, 2, 5, 10, 20, 50, 100]
  const vmax = config.vmax || thresholds[thresholds.length - 1]

  value = Math.max(0, value)

  for (let i = 0; i < thresholds.length - 1; i++) {
    if (value >= thresholds[i] && value <= thresholds[i + 1]) {
      const t = (value - thresholds[i]) / (thresholds[i + 1] - thresholds[i])
      return interpolateColor(colors[i], colors[i + 1], t)
    }
  }

  if (value >= thresholds[thresholds.length - 1]) {
    return colors[Math.min(thresholds.length - 1, colors.length - 1)]
  }

  return value > vmax ? colors[colors.length - 1] : colors[0]
}

function createCarbonBudgetLegend() {
  if (carbonBudgetLegendControl) {
    map.value?.removeControl(carbonBudgetLegendControl)
    carbonBudgetLegendControl = null
  }
}

const ICB_COLORS = [
  '#006400', '#1e7e34', '#3d9e4a', '#5ebf60', '#a8d96a',
  '#ffcc00', '#ff9900', '#ff6600', '#e63900', '#b30000'
]
const ICB_THRESHOLDS = [0, 200, 400, 600, 800, 1000, 1200, 1400, 1600, 1800]
const MINIMUM_BUDGET_COLORS = ICB_COLORS

function getCarbonBudgetGradientColor(normalized, mode) {
  normalized = Math.max(0, Math.min(1, normalized))
  const colors = mode === 'minimum' ? MINIMUM_BUDGET_COLORS : ICB_COLORS
  const n = colors.length
  const idx = normalized >= 1 ? n - 1 : Math.min(Math.floor(normalized * n), n - 1)
  return colors[idx]
}

// 获取碳预算颜色（ICB 与热力图 color_config 分位分段一致；其余模式沿用原逻辑）
function getCarbonBudgetColor(value, min, max, mode) {
  if (value === null || isNaN(value)) return '#cccccc'

  if (mode === 'icb' || mode === 'minimum' || mode === 'acc' || mode === 'min_cb') {
    if (mode === 'icb' || mode === 'min_cb' || mode === 'acc') {
      const cfg = carbonBudgetHeatmapColorConfig.value
      const bounds = cfg?.display_bounds
      const cols = cfg?.colors
      if (bounds?.length >= 2 && cols?.length && cols.length + 1 === bounds.length) {
        if (cfg?.has_zero_bucket && value < bounds[1]) {
          return cfg.zero_color || '#bdbdbd'
        }
        if (value <= bounds[0]) return cols[0]
        for (let i = 0; i < cols.length; i++) {
          const lo = bounds[i]
          const hi = bounds[i + 1]
          const last = i === cols.length - 1
          if (last) {
            if (value >= lo && value <= hi) return cols[i]
          } else if (value >= lo && value < hi) {
            return cols[i]
          }
        }
        return cols[cols.length - 1]
      }
    }
    if (mode === 'minimum') {
      const colors = MINIMUM_BUDGET_COLORS
      for (let i = 0; i < ICB_THRESHOLDS.length - 1; i++) {
        if (value < ICB_THRESHOLDS[i + 1]) return colors[i]
      }
      return colors[colors.length - 1]
    }
    const colors = ICB_COLORS
    for (let i = 0; i < ICB_THRESHOLDS.length - 1; i++) {
      if (value < ICB_THRESHOLDS[i + 1]) return colors[i]
    }
    return colors[colors.length - 1]
  }

  let normalized
  if (min === max) {
    const colors = mode === 'minimum' ? MINIMUM_BUDGET_COLORS : ICB_COLORS
    return colors[0]
  }
  const range = max - min
  normalized = (value - min) / range
  normalized = Math.max(0, Math.min(1, normalized))

  const n = 10
  const idx = normalized >= 1 ? n - 1 : Math.floor(normalized * n)
  const colors = mode === 'minimum' ? MINIMUM_BUDGET_COLORS : ICB_COLORS
  return colors[idx]
}

function formatNumber(num) {
  if (num === null || num === undefined) return 'N/A'
  return new Intl.NumberFormat('zh-CN').format(num)
}
</script>

<template>
  <div class="map-visualization">
    <!-- 悬停信息显示 -->
    <div v-show="hoverInfo.visible" class="hover-info-panel">
      <h4>{{ t('mapPointInfo') }}</h4>
      <div class="hover-details">
        <div class="hover-item" v-if="hoverInfo.type === 'accessibility'">
          <span class="hover-label">{{ t('mapAccessScore') }}:</span>
          <span class="hover-value">{{ hoverInfo.value !== null ? formatThresholdValue(hoverInfo.value) : t('mapNoData') }}</span>
        </div>
        <div class="hover-item" v-else-if="hoverInfo.type === 'carbonBudget'">
          <span class="hover-label">
            {{ carbonBudgetModeTitle(carbonBudgetDisplayMode) }}:
          </span>
          <span class="hover-value">
            {{
              hoverInfo.value !== null
                ? (formatThresholdValue(hoverInfo.value) +
                  (carbonBudgetDisplayMode === 'acc' ? '' : (' ' + t('gramUnit'))))
                : t('levelNoData')
            }}
          </span>
        </div>
      </div>
    </div>

    <!-- 地图容器 -->
    <div
      class="map-container"
      :class="{ 'personal-selection-mode': personalSelectionMode || dailyRangePickMode || activityTravelPickMode }"
      ref="mapContainer"
    >
      <!-- 地图将通过Leaflet动态生成 -->
    </div>

    <!-- 个人可达性选点提示 -->
    <div v-if="personalSelectionMode && personalSelectionHint" class="joint-selection-hint-overlay">
      {{ personalSelectionHint }}
    </div>

    <div v-if="dailyRangePickMode && dailyRangePickHint" class="joint-selection-hint-overlay">
      {{ dailyRangePickHint }}
    </div>

    <div v-if="activityTravelPickMode && activityTravelPickHint" class="joint-selection-hint-overlay">
      {{ activityTravelPickHint }}
    </div>

    <!-- 个人可达性操作提示 -->
    <div v-if="personalHint" class="joint-selection-hint-overlay">
      {{ personalHint }}
    </div>

    <!-- 碳预算图例 -->
    <div
      v-if="isCarbonBudgetLayerActive() && carbonBudgetLegendData"
      class="carbon-budget-legend-panel"
    >
      <div class="legend-title">{{ carbonBudgetLegendData.title }}</div>
      <div v-if="carbonBudgetLegendData.nodata" class="legend-nodata">{{ t('legendNoData') }}</div>
      <div v-else class="legend-scale">
        <div v-for="(item, i) in carbonBudgetLegendData.items" :key="i" class="legend-item">
          <div class="legend-color" :style="{ backgroundColor: item.color }"></div>
          <div class="legend-label">{{ item.label }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="less">
.map-visualization {
  position: relative;
  flex: 1;
  min-height: 0;
  width: 100%;
}

.map-container {
  width: 100%;
  height: 100%;
  min-height: 500px;
}

.map-container.personal-selection-mode {
  cursor: crosshair;
}

.joint-selection-hint-overlay {
  position: absolute;
  bottom: 16px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 1001;
  padding: 10px 20px;
  background: rgba(0, 0, 0, 0.75);
  color: #fff;
  border-radius: 6px;
  font-size: 15px;
  white-space: nowrap;
  pointer-events: none;
}

/* 碳预算图例（与公平性图例相同样式，右下角，10 段） */
.carbon-budget-legend-panel {
  position: absolute;
  bottom: 10px;
  right: 10px;
  z-index: 1000;
  background: white;
  padding: 10px;
  border-radius: 4px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  font-size: 15px;
  min-width: 200px;
  max-height: 320px;
  overflow-y: auto;
  pointer-events: none;

  .legend-title {
    font-weight: 600;
    margin-bottom: 6px;
    color: #333;
    font-size: 15px;
  }

  .legend-scale {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .legend-item {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .legend-color {
    width: 16px;
    height: 10px;
    border: 1px solid #ccc;
    flex-shrink: 0;
    border-radius: 2px;
  }

  .legend-label {
    color: #666;
    white-space: nowrap;
    font-size: 15px;
  }

  .legend-nodata {
    color: #999;
    font-style: italic;
  }
}

.hover-info-panel {
  position: absolute;
  top: 10px;
  left: 70px;
  background: white;
  padding: 12px 16px;
  border-radius: 4px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  z-index: 1000;
  min-width: 200px;
  pointer-events: none;

  h4 {
    margin: 0 0 8px 0;
    font-size: 15px;
    font-weight: 600;
    color: #333;
  }

  .hover-details {
    .hover-item {
      display: flex;
      justify-content: space-between;
      margin-bottom: 4px;

      &:last-child {
        margin-bottom: 0;
      }

      .hover-label {
        color: #666;
        font-size: 15px;
      }

      .hover-value {
        color: #333;
        font-size: 15px;
        font-weight: 600;
      }
    }
  }
}

// 图例样式（全局，因为图例是通过Leaflet控件添加的）
:global(.accessibility-legend),
:global(.carbon-budget-legend),
:global(.equity-legend),
:global(.odi-legend) {
  background: white !important;
  padding: 10px !important;
  border-radius: 4px !important;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15) !important;
  font-size: 16px !important;
  z-index: 1000 !important;
  position: relative !important;
  min-width: 200px;
}

:global(.carbon-budget-legend-control) {
  z-index: 1000 !important;
}

:global(.accessibility-legend .legend-title),
:global(.equity-legend .legend-title),
:global(.odi-legend .legend-title),
:global(.carbon-budget-legend .legend-title),
:global(.poi-density-legend .legend-title) {
  font-weight: 600;
  margin-bottom: 8px;
  color: #333;
  font-size: 16px;
}

:global(.accessibility-legend .legend-scale),
:global(.equity-legend .legend-scale),
:global(.odi-legend .legend-scale),
:global(.carbon-budget-legend .legend-scale),
:global(.poi-density-legend .legend-scale) {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

:global(.accessibility-legend .legend-item),
:global(.equity-legend .legend-item),
:global(.odi-legend .legend-item),
:global(.carbon-budget-legend .legend-item),
:global(.poi-density-legend .legend-item) {
  display: flex;
  align-items: center;
  gap: 8px;
}

:global(.accessibility-legend .legend-color),
:global(.equity-legend .legend-color),
:global(.odi-legend .legend-color),
:global(.carbon-budget-legend .legend-color),
:global(.poi-density-legend .legend-color) {
  width: 20px;
  height: 12px;
  border: 1px solid rgba(0, 0, 0, 0.2);
  flex-shrink: 0;
  border-radius: 2px;
  min-width: 20px;
}

:global(.accessibility-legend .legend-label),
:global(.equity-legend .legend-label),
:global(.odi-legend .legend-label),
:global(.carbon-budget-legend .legend-label),
:global(.poi-density-legend .legend-label) {
  color: #666;
  white-space: nowrap;
  font-size: 16px;
}

:global(.carbon-budget-legend .legend-nodata) {
  color: #999;
  font-style: italic;
}

:global(.equity-legend .legend-gradient-row) {
  margin-top: 4px;
}

:global(.equity-legend .legend-gradient) {
  height: 12px;
  border-radius: 4px;
  margin-bottom: 4px;
}

:global(.equity-legend .legend-gradient-labels) {
  display: flex;
  justify-content: space-between;
  font-size: 15px;
  color: #666;
}

:global(.equity-legend .legend-gradient-labels span) {
  text-align: center;
  line-height: 1.4;
}

:global(.equity-legend .legend-gradient-labels span:first-child) {
  text-align: left;
}

:global(.equity-legend .legend-gradient-labels span:last-child) {
  text-align: right;
}

:global(.poi-density-legend) {
  background: rgba(255, 255, 255, 0.92);
  padding: 10px 12px;
  border-radius: 6px;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.15);
  font-family: 'Microsoft YaHei', sans-serif;
  min-width: 180px;
}

:global(.poi-density-legend .legend-title) {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}

:global(.poi-density-legend .legend-gradient-row) {
  margin-top: 2px;
}

:global(.poi-density-legend .legend-gradient) {
  height: 14px;
  border-radius: 4px;
  margin-bottom: 4px;
}

:global(.poi-density-legend .legend-gradient-labels) {
  display: flex;
  justify-content: space-between;
  font-size: 15px;
  color: #666;
}

:global(.poi-density-legend .legend-gradient-labels span) {
  text-align: center;
  line-height: 1.4;
}

:global(.poi-density-legend .legend-gradient-labels span:first-child) {
  text-align: left;
}

:global(.poi-density-legend .legend-gradient-labels span:last-child) {
  text-align: right;
}

:global(.recommend-route-arrows-pane) {
  position: absolute;
  left: 0;
  top: 0;
  pointer-events: none;
}

:global(.recommend-route-arrow) {
  position: absolute;
  width: 16px;
  height: 16px;
  margin-left: -8px;
  margin-top: -8px;
  pointer-events: none;
}

:global(.recommend-route-arrow-inner) {
  position: absolute;
  inset: 0;
  color: #ffffff;
  font-size: 16px;
  font-weight: 700;
  line-height: 16px;
  text-align: center;
  transform-origin: 50% 50%;
  text-shadow: 0 0 2px rgba(0, 0, 0, 0.85), 0 1px 2px rgba(0, 0, 0, 0.6);
  user-select: none;
  pointer-events: none;
}
</style>
