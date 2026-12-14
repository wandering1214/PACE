<script setup>
import { ref, watch, onMounted, onUnmounted, computed, inject } from 'vue'
import AnalysisProgressBar from './AnalysisProgressBar.vue'
import { useAnalysisProgress } from '../composables/useAnalysisProgress.js'

const t = inject('t', (key) => key)

const props = defineProps({
  spatialCorrelationResults: {
    type: Object,
    default: null
  },
  selectedCity: {
    type: String,
    default: '南京'
  },
  communityReportLocation: {
    type: Object,
    default: null
  }
})

const emit = defineEmits([
  'update:equityImage',
  'update:equityBounds',
  'update:equityData',
  'update:mapLayerMode',
  'update:spatialCorrelationLoading',
  'update:spatialCorrelationResults',
  'update:equityViewMode',
  'update:gdpViewAvailable',
  'update:populationViewAvailable'
])

const poiTypes = computed(() => [
  { value: 'work', label: t('activityWork') },
  { value: 'education', label: t('activityEducation') },
  { value: 'medical', label: t('activityMedical') },
  { value: 'shopping', label: t('activityShopping') },
  { value: 'catering', label: t('activityCatering') },
  { value: 'recreation', label: t('activityRecreation') },
  { value: 'transportation_station', label: t('activityTransport') }
])

const selectedPoiType = ref('work')
const poiSubcategories = ref({})
const selectedSubcategory = ref('')
const loading = ref(false)
const subcategoryLoading = ref(false)
const subcategoryLoaded = ref(false)
const message = ref('')
const results = ref(null)

const {
  progress: analysisProgress,
  status: analysisStatus,
  isRunning: analysisRunning,
  begin: beginAnalysisProgress,
  setProgress: setAnalysisProgress,
  finish: finishAnalysisProgress,
  fail: failAnalysisProgress,
  startPolling: startAnalysisProgressPolling,
  reset: resetAnalysisProgress
} = useAnalysisProgress()

const showAnalysisProgress = computed(() => loading.value || analysisRunning.value)

// 视图模式: 'significance' = LISA 置换检验 P 值显著性地图, 'cluster' = LISA 聚类
const viewMode = ref('cluster')

// GWR 子视图可用性（来自后端分析结果）
const gdpViewAvailable = ref(false)
const populationViewAvailable = ref(false)

// 出行时间与交通方式（与基于位置可达性分析一致）
const TRAVEL_TIME_MIN = 5
const TRAVEL_TIME_MAX = 180
const TRAVEL_TIME_STEP = 5
const LOCATION_TRAVEL_TIME_DEFAULT = 30

function clampTravelTimeMinutes(value, defaultMinutes = LOCATION_TRAVEL_TIME_DEFAULT) {
  let n = Number(value)
  if (!Number.isFinite(n)) n = defaultMinutes
  n = Math.round(n / TRAVEL_TIME_STEP) * TRAVEL_TIME_STEP
  return Math.min(TRAVEL_TIME_MAX, Math.max(TRAVEL_TIME_MIN, n))
}

function onLocationTravelTimeInput() {
  locationTravelTime.value = clampTravelTimeMinutes(
    locationTravelTime.value,
    LOCATION_TRAVEL_TIME_DEFAULT
  )
}

const locationTravelTime = ref(LOCATION_TRAVEL_TIME_DEFAULT)
const selectedTransportMode = ref('bike')

const showMoranStats = ref(true)

// 与「基于位置可达性」默认 1000m 栅格一致（0.009°≈999m 会落入 resol_999）
const ACCESSIBILITY_RESOLUTION_M = 1000
const ACCESSIBILITY_RESOLUTION_DEG = ACCESSIBILITY_RESOLUTION_M / 111000

const fairnessMetrics = computed(() => {
  return results.value?.fairness_metrics || null
})

const giniLevel = computed(() => {
  const g = fairnessMetrics.value?.gini_coefficient
  if (g == null) return ''
  if (g < 0.2) return t('giniHighlyEqual')
  if (g < 0.3) return t('giniRelativelyEqual')
  if (g < 0.4) return t('giniReasonable')
  if (g < 0.5) return t('giniLargeGap')
  return t('giniHugeGap')
})

const giniLevelClass = computed(() => {
  const g = fairnessMetrics.value?.gini_coefficient
  if (g == null) return ''
  if (g < 0.3) return 'level-good'
  if (g < 0.5) return 'level-warn'
  return 'level-bad'
})

const communityReport = ref(null)
const communityReportLoading = ref(false)
const communityReportError = ref('')

const levelColorMap = {
  high: '#67c23a',
  above_avg: '#409eff',
  below_avg: '#e6a23c',
  low: '#f56c6c',
  no_data: '#c0c4cc'
}

const levelLabelMap = computed(() => ({
  high: t('levelExcellent'),
  above_avg: t('levelGood'),
  below_avg: t('levelAverage'),
  low: t('levelWeak'),
  no_data: t('levelNoData')
}))

const lifeGradeColorMap = {
  excellent: '#67c23a',
  good: '#409eff',
  fair: '#e6a23c',
  limited: '#f56c6c'
}

async function fetchCommunityReport(location) {
  if (!location || communityReportLoading.value) return
  communityReportLoading.value = true
  communityReportError.value = ''
  communityReport.value = null

  try {
    const res = await fetch('http://127.0.0.1:5000/api/community_equity_report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        lat: location.lat,
        lng: location.lng,
        city: props.selectedCity || '南京'
      })
    })
    const data = await res.json()
    if (!data.success) {
      communityReportError.value = data.message || t('queryFailed')
    } else {
      communityReport.value = data
    }
  } catch (e) {
    communityReportError.value = t('networkRequestFailed', { msg: e.message })
    console.error('[CommunityEquity] Error:', e)
  } finally {
    communityReportLoading.value = false
  }
}

watch(() => props.communityReportLocation, (newLoc) => {
  if (!newLoc) return
  fetchCommunityReport(newLoc)
}, { deep: true })

async function fetchPoiSubcategories() {
  if (subcategoryLoading.value) return
  subcategoryLoading.value = true
  try {
    const cityParam = encodeURIComponent(props.selectedCity || '南京')
    const url = `http://127.0.0.1:5000/api/get_poi_subcategories?city=${cityParam}`
    const res = await fetch(url)
    if (!res.ok) {
      poiSubcategories.value = {}
      return
    }
    const json = await res.json()
    if (json.success && json.subcategories) {
      poiSubcategories.value = json.subcategories
    } else {
      poiSubcategories.value = {}
    }
  } catch (e) {
    console.error('[Equity] Failed to load subcategories:', e)
    poiSubcategories.value = {}
  } finally {
    subcategoryLoading.value = false
    subcategoryLoaded.value = true
  }
}

watch(() => selectedPoiType.value, () => {
  selectedSubcategory.value = ''
})

watch(() => props.selectedCity, () => {
  selectedSubcategory.value = ''
  subcategoryLoaded.value = false
  poiSubcategories.value = {}
  fetchPoiSubcategories()
})

onMounted(() => {
  fetchPoiSubcategories()
})

onUnmounted(() => {
  resetAnalysisProgress()
})

async function fetchEquityHeatmapImage(mode = 'cluster') {
  try {
    const res = await fetch(`http://127.0.0.1:5000/api/get_equity_heatmap_image?mode=${mode}`)
    const data = await res.json()
    if (!data.success) {
      message.value = data.message || t('heatmapGenFailed')
      return false
    }

    emit('update:equityImage', `data:image/png;base64,${data.image_data}`)
    emit('update:equityBounds', data.bounds)
    const base = {
      bounds: data.bounds,
      width: data.width,
      height: data.height,
      colorConfig: data.color_config || null
    }
    if (mode === 'gdp') {
      emit('update:equityData', {
        ...base,
        gwrGdpValues: data.raster_data,
        gwrMeta: data.gwr_meta
      })
    } else if (mode === 'population') {
      emit('update:equityData', {
        ...base,
        gwrPopValues: data.raster_data,
        gwrMeta: data.gwr_meta
      })
    } else {
      emit('update:equityData', {
        ...base,
        moranValues: data.raster_data,
        clusterValues: data.cluster_raster_data,
        zValues: data.z_raster_data,
        pvalueValues: data.pvalue_raster_data
      })
    }
    emit('update:mapLayerMode', 'equity')
    return true
  } catch (e) {
    message.value = t('heatmapGenFailed') + ': ' + e.message
    console.error('[Equity] Heatmap fetch error:', e)
    return false
  }
}

async function applyEquityResults(data) {
  results.value = data
  emit('update:spatialCorrelationResults', data)

  gdpViewAvailable.value = !!data.gdp_view_available
  populationViewAvailable.value = !!data.population_view_available
  emit('update:gdpViewAvailable', gdpViewAvailable.value)
  emit('update:populationViewAvailable', populationViewAvailable.value)

  setAnalysisProgress(85, t('generatingHeatmap'))
  const ok = await fetchEquityHeatmapImage(viewMode.value)
  if (ok) {
    finishAnalysisProgress(t('analysisComplete'))
    emit('update:equityViewMode', viewMode.value)
    emit('update:spatialCorrelationLoading', false)
    loading.value = false
    message.value = data.message || t('analysisComplete')
  } else {
    failAnalysisProgress(t('heatmapGenFailed'))
    emit('update:spatialCorrelationLoading', false)
    loading.value = false
  }
}

async function fetchEquityResults() {
  try {
    const res = await fetch('http://127.0.0.1:5000/api/get_equity_results')
    const data = await res.json()
    if (!data.success) {
      message.value = data.message || t('getResultsFailed')
      loading.value = false
      failAnalysisProgress(t('getResultsFailed'))
      emit('update:spatialCorrelationLoading', false)
      return
    }
    await applyEquityResults(data)
  } catch (e) {
    message.value = t('getResultsFailed') + ': ' + e.message
    console.error('[Equity] Fetch results error:', e)
    loading.value = false
    failAnalysisProgress('获取结果失败')
    emit('update:spatialCorrelationLoading', false)
  }
}

async function runAnalysis() {
  loading.value = true
  message.value = ''
  results.value = null
  gdpViewAvailable.value = false
  populationViewAvailable.value = false
  emit('update:gdpViewAvailable', false)
  emit('update:populationViewAvailable', false)
  beginAnalysisProgress(t('startingAnalysis'))
  emit('update:spatialCorrelationLoading', true)

  try {
    const payload = {
      poi_category: selectedPoiType.value,
      subcategory: selectedSubcategory.value || null,
      city: props.selectedCity || '南京',
      resolution: ACCESSIBILITY_RESOLUTION_DEG,
      travel_time: locationTravelTime.value,
      transport_mode: selectedTransportMode.value
    }

    const response = await fetch('http://127.0.0.1:5000/api/equity_analysis', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })

    const data = await response.json()

    if (!response.ok || !data.success) {
      message.value = data.message || t('analysisStartFailed')
      loading.value = false
      failAnalysisProgress(t('analysisStartFailed'))
      emit('update:spatialCorrelationLoading', false)
      return
    }

    if (data.progress_endpoint) {
      startAnalysisProgressPolling(data.progress_endpoint, {
        intervalMs: 1000,
        initialStatus: data.message || t('equityAnalysisStarted'),
        onComplete: () => fetchEquityResults(),
        onError: (err) => {
          message.value = t('analysisFailed') + ': ' + (err?.message || t('analysisFailed'))
          loading.value = false
          emit('update:spatialCorrelationLoading', false)
        }
      })
    } else {
      setAnalysisProgress(60, t('spatialEquityComplete'))
      viewMode.value = 'cluster'
      await applyEquityResults(data)
    }
  } catch (e) {
    message.value = t('analysisFailed') + ': ' + e.message
    console.error('[Equity] Analysis error:', e)
    loading.value = false
    failAnalysisProgress(t('analysisFailed'))
    emit('update:spatialCorrelationLoading', false)
  }
}

async function switchToSignificance() {
  viewMode.value = 'significance'
  emit('update:equityViewMode', 'significance')
  emit('update:mapLayerMode', 'equity')
  await fetchEquityHeatmapImage('significance')
}

async function switchToCluster() {
  viewMode.value = 'cluster'
  emit('update:equityViewMode', 'cluster')
  emit('update:mapLayerMode', 'equity')
  await fetchEquityHeatmapImage('cluster')
}

async function switchToGdp() {
  viewMode.value = 'gdp'
  emit('update:equityViewMode', 'gdp')
  emit('update:mapLayerMode', 'equity')
  await fetchEquityHeatmapImage('gdp')
}

async function switchToPopulation() {
  viewMode.value = 'population'
  emit('update:equityViewMode', 'population')
  emit('update:mapLayerMode', 'equity')
  await fetchEquityHeatmapImage('population')
}

function resetOnMapRefresh() {
  selectedPoiType.value = 'work'
  selectedSubcategory.value = ''
  viewMode.value = 'cluster'
  locationTravelTime.value = LOCATION_TRAVEL_TIME_DEFAULT
  selectedTransportMode.value = 'bike'
  results.value = null
  message.value = ''
  loading.value = false
  gdpViewAvailable.value = false
  populationViewAvailable.value = false
  resetAnalysisProgress()
  emit('update:equityImage', '')
  emit('update:equityBounds', null)
  emit('update:equityData', null)
  emit('update:equityViewMode', 'cluster')
  emit('update:mapLayerMode', 'accessibility')
  emit('update:spatialCorrelationResults', null)
  emit('update:spatialCorrelationLoading', false)
  emit('update:gdpViewAvailable', false)
  emit('update:populationViewAvailable', false)
}

defineExpose({
  switchToSignificance,
  switchToCluster,
  switchToGdp,
  switchToPopulation,
  resetOnMapRefresh
})
</script>

<template>
  <div class="equity-analysis">
    <div class="section">
      <div class="sub-section">
        <h3>{{ t('selectPoiType') }}</h3>
        <select v-model="selectedPoiType" :disabled="loading">
          <option v-for="type in poiTypes" :key="type.value" :value="type.value">
            {{ type.label }}
          </option>
        </select>
      </div>

      <div class="sub-section">
        <h3>{{ t('selectSubcategory') }}</h3>
        <div v-if="subcategoryLoading" class="subcategory-loading">{{ t('loading') }}</div>
        <div v-else-if="!subcategoryLoaded || Object.keys(poiSubcategories).length === 0" class="subcategory-loading">
          {{ t('noSubcategoriesShort') }}
        </div>
        <select v-else v-model="selectedSubcategory" class="subcategory-select" :disabled="loading">
          <option value="">{{ t('allPois') }}</option>
          <template v-if="poiSubcategories[selectedPoiType] && poiSubcategories[selectedPoiType].subcategories">
            <option
              v-for="(cnt, sub) in poiSubcategories[selectedPoiType].subcategories"
              :key="sub"
              :value="sub"
            >
              {{ t.text(sub) }}
            </option>
          </template>
        </select>
      </div>

      <div class="sub-section travel-time-input-horizontal">
        <input
          type="number"
          v-model.number="locationTravelTime"
          :min="TRAVEL_TIME_MIN"
          :max="TRAVEL_TIME_MAX"
          :step="TRAVEL_TIME_STEP"
          :disabled="loading"
          @change="onLocationTravelTimeInput"
          @blur="onLocationTravelTimeInput"
        />
        <span class="travel-time-label">{{ t('minuteLivingCircle') }}</span>
      </div>

      <div class="sub-section commute-mode-section">
        <h3>{{ t('transportMode') }}</h3>
        <div class="commute-mode-options">
          <label class="commute-mode-option">
            <input type="radio" v-model="selectedTransportMode" value="foot" :disabled="loading" />
            <span>{{ t('foot') }}</span>
          </label>
          <label class="commute-mode-option">
            <input type="radio" v-model="selectedTransportMode" value="bike" :disabled="loading" />
            <span>{{ t('bike') }}</span>
          </label>
          <label class="commute-mode-option">
            <input type="radio" v-model="selectedTransportMode" value="subway" :disabled="loading" />
            <span>{{ t('subway') }}</span>
          </label>
          <label class="commute-mode-option">
            <input type="radio" v-model="selectedTransportMode" value="bus" :disabled="loading" />
            <span>{{ t('bus') }}</span>
          </label>
          <label class="commute-mode-option">
            <input type="radio" v-model="selectedTransportMode" value="drive" :disabled="loading" />
            <span>{{ t('drive') }}</span>
          </label>
        </div>
      </div>

      <!-- 运行分析按钮 -->
      <button class="calculate-btn" @click="runAnalysis" :disabled="loading">
        {{ loading ? t('calculating') : t('calculateFairness') }}
      </button>

      <!-- 进度条 -->
      <AnalysisProgressBar
        v-if="showAnalysisProgress"
        :progress="analysisProgress"
        :status="analysisStatus"
      />

      <p v-if="message" class="search-error" :class="{ 'message-success': !message.includes(t('failedKeyword')) }">
        {{ t.text(message) }}
      </p>
    </div>

    <div v-if="results" class="section results">
      <!-- 公平性综合指标 -->
      <div v-if="fairnessMetrics" class="fairness-summary">
        <div class="summary-title">{{ t('fairnessMetricsSummary') }}</div>

        <div class="summary-row">
          <div class="summary-item" :class="giniLevelClass">
            <div class="summary-label">{{ t('giniCoefficient') }}</div>
            <div class="summary-value">{{ fairnessMetrics.gini_coefficient != null ? Number(fairnessMetrics.gini_coefficient).toFixed(2) : '-' }}</div>
            <div class="summary-tag">{{ giniLevel }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('theilT') }}</div>
            <div class="summary-value">{{ fairnessMetrics.theil_t != null ? Number(fairnessMetrics.theil_t).toFixed(2) : '-' }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('theilL') }}</div>
            <div class="summary-value">{{ fairnessMetrics.theil_l != null ? Number(fairnessMetrics.theil_l).toFixed(2) : '-' }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('cvSquared') }}</div>
            <div class="summary-value">{{ fairnessMetrics.cv_squared != null ? Number(fairnessMetrics.cv_squared).toFixed(2) : '-' }}</div>
          </div>
        </div>
      </div>

      <!-- GWR 系数 -->
      <div v-if="results?.gwr_meta" class="fairness-summary gwr-summary">
        <div class="summary-title">{{ t('gwrTitle') }}</div>
        <div class="summary-row">
          <div class="summary-item">
            <div class="summary-label">{{ t('betaGdpMean') }}</div>
            <div class="summary-value">{{ results.gwr_meta.beta_gdp_mean != null ? Number(results.gwr_meta.beta_gdp_mean).toFixed(2) : '-' }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('betaPopMean') }}</div>
            <div class="summary-value">{{ results.gwr_meta.beta_pop_mean != null ? Number(results.gwr_meta.beta_pop_mean).toFixed(2) : '-' }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('fittedCells') }}</div>
            <div class="summary-value">{{ results.gwr_meta.fitted_cells ?? '-' }}</div>
          </div>
        </div>
      </div>
      <div v-else-if="results && !results.gwr_meta" class="fairness-summary gwr-summary gwr-unavailable">
        <div class="summary-title">{{ t('gwrTitle') }}</div>
        <div class="gwr-data-note">
          ℹ {{ t('gwrDataUnavailableNote') }}
        </div>
      </div>

      <!-- Moran 统计信息 -->
      <div class="stats-toggle" @click="showMoranStats = !showMoranStats">
        <span>{{ t('spatialAutocorrStats') }}</span>
        <span class="toggle-icon">{{ showMoranStats ? '▼' : '▶' }}</span>
      </div>
      <div v-show="showMoranStats" class="stats">
        <div class="stat-item">
          <span class="stat-label">{{ t('globalMoranI') }}</span>
          <span class="stat-value">{{ results.moran_stats?.global_moran != null ? Number(results.moran_stats.global_moran).toFixed(2) : '-' }}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">{{ t('validCells') }}</span>
          <span class="stat-value">{{ results.moran_stats?.significant_cells?.toLocaleString() || '-' }}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">{{ t('meanAccessibility') }}</span>
          <span class="stat-value">{{ results.moran_stats?.mean_accessibility != null ? Number(results.moran_stats.mean_accessibility).toFixed(2) : '-' }}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">{{ t('mixLambda') }}</span>
          <span class="stat-value">{{ results.moran_stats?.spatial_weight_mix_lambda != null ? Number(results.moran_stats.spatial_weight_mix_lambda).toFixed(2) : '-' }}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">{{ t('powerAlpha') }}</span>
          <span class="stat-value">{{ results.moran_stats?.alpha != null ? Number(results.moran_stats.alpha).toFixed(2) : '-' }}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">{{ t('minuteLivingCircle') }}</span>
          <span class="stat-value">{{ results.travel_time_min ?? results.moran_stats?.travel_time_min ?? '-' }} {{ t('minutes') }}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">{{ t('transportMode') }}</span>
          <span class="stat-value">{{ t.text(results.transport_mode_label ?? results.moran_stats?.transport_mode_label ?? '-') }}</span>
        </div>
      </div>
    </div>

    <!-- 社区公平性评分卡 -->
    <div v-if="communityReport || communityReportLoading" class="section community-scorecard">
      <div class="scorecard-title">{{ t('communityScorecard') }}</div>
      <div class="scorecard-subtitle">{{ t('clickMapForFairness') }}</div>

      <!-- 加载中 -->
      <AnalysisProgressBar
        v-if="communityReportLoading"
        indeterminate
        :status="t('analyzingLocationFairness')"
      />

      <!-- 错误 -->
      <div v-if="communityReportError" class="scorecard-error">{{ t.text(communityReportError) }}</div>

      <!-- 报告内容 -->
      <div v-if="communityReport && !communityReportLoading" class="scorecard-body">
        <!-- 位置和综合评分 -->
        <div class="score-overview">
          <div class="score-circle" :style="{ borderColor: lifeGradeColorMap[communityReport.life_circle?.grade] || '#c0c4cc' }">
            <span class="score-number">{{ communityReport.overall_score }}</span>
            <span class="score-unit">{{ t('scoreUnit') }}</span>
          </div>
          <div class="score-meta">
            <div class="score-location">
              {{ communityReport.location?.lat?.toFixed(4) }}, {{ communityReport.location?.lng?.toFixed(4) }}
            </div>
            <div class="score-grade" :style="{ color: lifeGradeColorMap[communityReport.life_circle?.grade] || '#909399' }">
              {{ t.text(communityReport.life_circle?.grade_label || '-') }}
            </div>
            <div class="score-coverage">
              {{ t('lifeCircleCoverage') }} {{ communityReport.life_circle?.covered_count }}/{{ communityReport.life_circle?.total_count }}
            </div>
          </div>
        </div>

        <!-- 各品类对比条 -->
        <div class="category-bars">
          <div
            v-for="cat in communityReport.categories"
            :key="cat.key"
            class="category-bar-row"
          >
            <div class="cat-label">{{ t.text(cat.label_zh) }}</div>
            <div class="cat-bar-track">
              <div
                class="cat-bar-fill"
                :style="{
                  width: Math.max(2, (cat.percentile || 0)) + '%',
                  background: levelColorMap[cat.level] || '#c0c4cc'
                }"
              ></div>
            </div>
            <div class="cat-value">
              <span v-if="cat.level !== 'no_data'">{{ cat.percentile }}%</span>
              <span v-else class="cat-nodata">-</span>
            </div>
            <div class="cat-tag" :style="{ background: levelColorMap[cat.level] || '#c0c4cc' }">
              {{ levelLabelMap[cat.level] || '-' }}
            </div>
          </div>
        </div>

        <!-- 洞察建议 -->
        <div class="insights-box">
          <div class="insights-title">{{ t('analysisAndSuggestions') }}</div>
          <ul class="insights-list">
            <li v-for="(insight, idx) in communityReport.insights" :key="idx">
              {{ t.text(insight) }}
            </li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.equity-analysis {
  padding: 0;
}

.sub-section {
  margin-bottom: 8px;
}

.sub-section h3 {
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

.subcategory-loading {
  font-size: 15px;
  color: #909399;
  padding: 6px 0;
}

.subcategory-select {
  width: 100%;
}

.search-error.message-success {
  color: #67c23a;
  margin-top: 8px;
}

.results.section {
  margin-top: 12px;
}

.gwr-summary {
  margin-bottom: 12px;
}

.gwr-unavailable {
  opacity: 0.75;
}

.gwr-data-note {
  font-size: 15px;
  color: #909399;
  margin-top: 6px;
  padding: 6px 8px;
  background: #f5f7fa;
  border-radius: 4px;
  line-height: 1.5;
}

/* 公平性综合指标 */
.fairness-summary {
  margin-bottom: 12px;
  padding: 10px;
  background: #f5f7fa;
  border-radius: 6px;
}

.summary-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}

.summary-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

.summary-item {
  padding: 8px;
  background: white;
  border-radius: 4px;
  text-align: center;
}

.summary-item.level-good {
  border-left: 3px solid #67c23a;
}

.summary-item.level-warn {
  border-left: 3px solid #e6a23c;
}

.summary-item.level-bad {
  border-left: 3px solid #f56c6c;
}

.summary-label {
  font-size: 15px;
  color: #909399;
  margin-bottom: 2px;
}

.summary-value {
  font-size: 16px;
  font-weight: 700;
  color: #303133;
  font-family: 'Consolas', monospace;
}

.summary-tag {
  font-size: 15px;
  padding: 1px 6px;
  border-radius: 8px;
  display: inline-block;
  margin-top: 2px;
}

.level-good .summary-tag {
  background: #e1f3d8;
  color: #67c23a;
}

.level-warn .summary-tag {
  background: #fdf6ec;
  color: #e6a23c;
}

.level-bad .summary-tag {
  background: #fef0f0;
  color: #f56c6c;
}

/* 可折叠统计 */
.stats-toggle {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 10px;
  background: #f5f7fa;
  border-radius: 4px;
  margin-bottom: 8px;
  cursor: pointer;
  font-size: 15px;
  color: #606266;
  user-select: none;
}

.stats-toggle:hover {
  background: #e8eaed;
}

.toggle-icon {
  font-size: 15px;
  color: #909399;
}

.stats {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 8px;
}

.stat-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 10px;
  background: #f5f7fa;
  border-radius: 4px;
}

.stat-label {
  font-size: 15px;
  color: #909399;
}

.stat-value {
  font-size: 15px;
  color: #303133;
  font-weight: 600;
  font-family: 'Consolas', monospace;
}

/* ======== 社区公平性评分卡 ======== */
.community-scorecard {
  margin-top: 14px;
  border-top: 2px solid #e4e7ed;
  padding-top: 12px;
}

.scorecard-title {
  font-size: 15px;
  font-weight: 700;
  color: #303133;
  margin-bottom: 2px;
}

.scorecard-subtitle {
  font-size: 15px;
  color: #909399;
  margin-bottom: 10px;
}

.scorecard-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px;
  font-size: 15px;
  color: #909399;
  background: #f5f7fa;
  border-radius: 6px;
}

.loading-spinner {
  width: 16px;
  height: 16px;
  border: 2px solid #e4e7ed;
  border-top-color: #409eff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.scorecard-error {
  padding: 8px 10px;
  background: #fef0f0;
  color: #f56c6c;
  font-size: 15px;
  border-radius: 4px;
}

.score-overview {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px;
  background: #f5f7fa;
  border-radius: 8px;
  margin-bottom: 10px;
}

.score-circle {
  width: 64px;
  height: 64px;
  border-radius: 50%;
  border: 4px solid #409eff;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: white;
  flex-shrink: 0;
}

.score-number {
  font-size: 22px;
  font-weight: 700;
  color: #303133;
  line-height: 1;
}

.score-unit {
  font-size: 15px;
  color: #909399;
}

.score-meta {
  font-size: 15px;
  color: #606266;
}

.score-location {
  font-family: 'Consolas', monospace;
  font-size: 15px;
  color: #909399;
  margin-bottom: 4px;
}

.score-grade {
  font-size: 18px;
  font-weight: 700;
}

.score-coverage {
  font-size: 15px;
  color: #606266;
  margin-top: 2px;
}

/* 品类对比条 */
.category-bars {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}

.category-bar-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cat-label {
  width: 60px;
  font-size: 15px;
  color: #606266;
  text-align: right;
  flex-shrink: 0;
}

.cat-bar-track {
  flex: 1;
  height: 10px;
  background: #f0f0f0;
  border-radius: 5px;
  overflow: hidden;
}

.cat-bar-fill {
  height: 100%;
  border-radius: 5px;
  transition: width 0.5s ease;
  min-width: 2px;
}

.cat-value {
  width: 36px;
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  text-align: right;
  font-family: 'Consolas', monospace;
  flex-shrink: 0;
}

.cat-nodata {
  color: #c0c4cc;
}

.cat-tag {
  width: 40px;
  font-size: 15px;
  color: white;
  text-align: center;
  border-radius: 3px;
  padding: 1px 4px;
  flex-shrink: 0;
}

/* 洞察 */
.insights-box {
  padding: 10px;
  background: #fdf6ec;
  border-radius: 6px;
  border: 1px solid #faecd8;
}

.insights-title {
  font-size: 15px;
  font-weight: 600;
  color: #e6a23c;
  margin-bottom: 6px;
}

.insights-list {
  margin: 0;
  padding-left: 16px;
  list-style: disc;
}

.insights-list li {
  font-size: 15px;
  color: #606266;
  line-height: 1.7;
  margin-bottom: 2px;
}
</style>
