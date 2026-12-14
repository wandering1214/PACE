<script setup>
import { ref, watch, onMounted, onUnmounted, inject } from 'vue'
import AnalysisProgressBar from './AnalysisProgressBar.vue'
import { useAnalysisProgress } from '../composables/useAnalysisProgress.js'
import { markCarbonBudgetCache } from '../composables/carbonBudgetCache.js'

const DISTRICT_RCB_DEFAULTS = {
  '全部区域': 3000,
  '玄武区': 104,
  '秦淮区': 160,
  '建邺区': 98,
  '鼓楼区': 198,
  '栖霞区': 208,
  '雨花台区': 122,
  '江宁区': 416,
  '浦口区': 290,
  '六合区': 212,
  '溧水区': 102,
  '高淳区': 90
}

const carbonBudgetResults = inject('carbonBudgetResults', null)
const carbonBudgetDistrict = inject('carbonBudgetDistrict', null)
const carbonBudgetDisplayMode = inject('carbonBudgetDisplayMode', null)

const DEFAULT_DISTRICTS = Object.keys(DISTRICT_RCB_DEFAULTS)
const prepareMapForFeature = inject('prepareMapForFeature', null)
const selectedCity = inject('selectedCity', null)
const t = inject('t', (key) => key)

function formatDistrictName(district) {
  return district === '全部区域' ? t('allDistricts') : t.place(district)
}

const TRAVEL_TIME_MIN = 5
const TRAVEL_TIME_MAX = 180
const TRAVEL_TIME_STEP = 5
const CARBON_BUDGET_TRAVEL_TIME_DEFAULT = 30

function clampTravelTimeMinutes(value, defaultMinutes = CARBON_BUDGET_TRAVEL_TIME_DEFAULT) {
  let n = Number(value)
  if (!Number.isFinite(n)) return defaultMinutes
  n = Math.round(n / TRAVEL_TIME_STEP) * TRAVEL_TIME_STEP
  return Math.min(TRAVEL_TIME_MAX, Math.max(TRAVEL_TIME_MIN, n))
}

function onCarbonBudgetTravelTimeInput() {
  carbonBudgetTravelTime.value = clampTravelTimeMinutes(
    carbonBudgetTravelTime.value,
    CARBON_BUDGET_TRAVEL_TIME_DEFAULT
  )
}

const rcb = ref(3000) // 区域碳排放总目标（万吨）
/** 多活动可达性出行时间（分钟），与基于位置模块默认一致；亦作为最低碳预算标准的时间预算 */
const carbonBudgetTravelTime = ref(CARBON_BUDGET_TRAVEL_TIME_DEFAULT)
const selectedDistrict = ref('全部区域') // 选择的区域
const districts = ref([...DEFAULT_DISTRICTS]) // 区域列表（先展示默认，后台再刷新）
const CARBON_BUDGET_RESOLUTION_M = 1000
const carbonBudgetMessage = ref('')

const {
  progress: carbonBudgetProgress,
  status: carbonBudgetStatus,
  isRunning: isCalculatingCarbonBudget,
  begin: beginCarbonProgress,
  fail: failCarbonProgress,
  startPolling: startCarbonBudgetProgressPolling,
  reset: resetCarbonProgress
} = useAnalysisProgress()

/** 参数变更后清除旧结果，避免面板/地图仍显示上次计算 */
function invalidateResultsOnParamChange() {
  if (isCalculatingCarbonBudget.value) return
  if (!carbonBudgetResults?.value?.stats && !carbonBudgetResults?.value?.icb_raster) return
  carbonBudgetResults.value = null
  if (carbonBudgetDistrict) carbonBudgetDistrict.value = null
  carbonBudgetMessage.value = ''
}

onMounted(async () => {
  await fetchDistricts()
})

onUnmounted(() => {
  resetCarbonProgress()
})

async function fetchDistricts() {
  try {
    const city = encodeURIComponent(selectedCity?.value || '南京')
    const response = await fetch(`http://127.0.0.1:5000/api/get_districts?city=${city}`)
    if (response.ok) {
      const data = await response.json()
      if (data.success && data.districts && Array.isArray(data.districts) && data.districts.length > 0) {
        districts.value = data.districts
      } else {
        districts.value = ['全部区域', '玄武区', '秦淮区', '建邺区', '鼓楼区', '栖霞区',
                          '雨花台区', '江宁区', '浦口区', '六合区', '溧水区', '高淳区']
      }
    } else {
      districts.value = ['全部区域', '玄武区', '秦淮区', '建邺区', '鼓楼区', '栖霞区',
                        '雨花台区', '江宁区', '浦口区', '六合区', '溧水区', '高淳区']
    }
  } catch (error) {
    console.error('获取区域列表失败:', error)
    districts.value = ['全部区域', '玄武区', '秦淮区', '建邺区', '鼓楼区', '栖霞区',
                      '雨花台区', '江宁区', '浦口区', '六合区', '溧水区', '高淳区']
  }


  if (districts.value.length > 0 && !districts.value.includes(selectedDistrict.value)) {
    selectedDistrict.value = districts.value[0]
  }
}

watch(selectedDistrict, (district) => {
  const defaultRcb = DISTRICT_RCB_DEFAULTS[district]
  if (defaultRcb !== undefined) {
    rcb.value = defaultRcb
  }
}, { immediate: true })

watch(() => selectedCity?.value, () => {
  fetchDistricts()
})

watch(
  [
    selectedDistrict,
    rcb,
    carbonBudgetTravelTime,
    () => selectedCity?.value
  ],
  invalidateResultsOnParamChange,
  { deep: true }
)

async function calculateCarbonBudget() {
  if (typeof prepareMapForFeature === 'function') {
    prepareMapForFeature('carbon')
  }
  carbonBudgetMessage.value = t('sendingCarbonBudgetRequest')
  beginCarbonProgress(t('waitingServer'))

  try {
    const response = await fetch('http://127.0.0.1:5000/api/calculate_carbon_budget', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        rcb_tons: rcb.value * 10000, // 万吨 → 吨
        resolution_m: CARBON_BUDGET_RESOLUTION_M,
        district: selectedDistrict.value,
        city: selectedCity?.value || '南京',
        travel_time: clampTravelTimeMinutes(
          carbonBudgetTravelTime.value,
          CARBON_BUDGET_TRAVEL_TIME_DEFAULT
        )
      })
    })

    const data = await response.json().catch(() => ({}))

    if (!response.ok) {
      throw new Error(data.message || data.error || `HTTP错误! 状态码: ${response.status}`)
    }

    if (data.success) {
      carbonBudgetMessage.value = t('carbonBudgetStarted')
      startCarbonBudgetProgressPolling('/api/get_carbon_budget_progress', {
        intervalMs: 1000,
        initialStatus: t('carbonBudgetStarted'),
        onComplete: async () => {
          carbonBudgetMessage.value = t('carbonBudgetCompleteFetching')
          await fetchCarbonBudgetResults()
        },
        onError: (err) => {
          carbonBudgetMessage.value = `${t('calcFailed')}: ${err?.message || t('calcFailed')}`
        }
      })
    } else {
      carbonBudgetMessage.value = `${t('calcFailed')}: ${data.message || t('calcFailed')}`
      failCarbonProgress(t('calcFailed'))
      console.error('碳预算计算失败:', data.error)
    }
  } catch (error) {
    console.error('网络请求错误:', error)
    carbonBudgetMessage.value = t('calcError', { msg: error.message })
    failCarbonProgress(t('calcFailed'))
  }
}

async function fetchCarbonBudgetResults() {
  try {
    console.log('开始获取碳预算计算结果...')
    const response = await fetch('http://127.0.0.1:5000/api/get_carbon_budget_results')
    const data = await response.json().catch(() => ({}))

    if (!response.ok) {
      throw new Error(data.message || data.error || `HTTP错误! 状态码: ${response.status}`)
    }
    console.log('碳预算API响应:', data)

    if (data.success) {

      const results = data
      if (carbonBudgetResults) {
        carbonBudgetResults.value = results
      }
      markCarbonBudgetCache(results, selectedCity?.value || '南京')

      if (carbonBudgetDistrict) {
        carbonBudgetDistrict.value = selectedDistrict.value
      }
      if (carbonBudgetDisplayMode) {
        carbonBudgetDisplayMode.value = 'icb'
      }
      carbonBudgetMessage.value = t('carbonBudgetComplete')
    } else {
      console.error('获取碳预算结果失败:', data.message)
      carbonBudgetMessage.value = `${t('getResultsFailed')}: ${data.message}`
    }
  } catch (error) {
    console.error('获取碳预算结果时发生错误:', error)
    carbonBudgetMessage.value = `${t('getResultsFailed')}: ${error.message}`
  }
}

function formatNumber(num) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) return 'N/A'
  return new Intl.NumberFormat('zh-CN', {
    maximumFractionDigits: 2,
    minimumFractionDigits: 0,
  }).format(Number(num))
}

function formatICB(value) {
  if (value === null || value === undefined || isNaN(value)) return 'N/A'
  return formatNumber(value) + 'g'
}

function formatRCB(value) {
  if (value === null || value === undefined || isNaN(value)) return 'N/A'
  const tons = value / 1000000
  return formatNumber(Math.round(tons * 100) / 100) + ' ' + t('tonsUnit')
}

function getICBStats() {
  if (!carbonBudgetResults.value || !carbonBudgetResults.value.stats) return null
  return carbonBudgetResults.value.stats.icb || null
}

function getMinICB() {
  const s = getICBStats()
  return s ? s.min : null
}

function getMaxICB() {
  const s = getICBStats()
  return s ? s.max : null
}

function getAvgICB() {
  const s = getICBStats()
  return s ? s.mean : null
}

function getMedianICB() {
  const s = getICBStats()
  return s ? s.median : null
}

function getAccStats() {
  if (!carbonBudgetResults.value || !carbonBudgetResults.value.stats) return null
  return carbonBudgetResults.value.stats.acc || null
}

function getMinCbStats() {
  if (!carbonBudgetResults.value || !carbonBudgetResults.value.stats) return null
  return carbonBudgetResults.value.stats.min_cb || null
}

function formatMinCb(val) {
  if (val === null || val === undefined || isNaN(val)) return 'N/A'
  return `${formatNumber(val)} g`
}

function getValidCells() {
  if (!carbonBudgetResults.value || !carbonBudgetResults.value.stats) return null
  return carbonBudgetResults.value.stats.valid_cells || 0
}

function formatDistance(meters) {
  if (meters === null || meters === undefined || isNaN(meters)) return 'N/A'
  if (meters < 1000) {
    return meters.toFixed(0) + 'm'
  }
  return (meters / 1000).toFixed(2) + 'km'
}

function formatTime(minutes) {
  if (minutes === null || minutes === undefined || isNaN(minutes)) return 'N/A'
  return minutes.toFixed(1) + t('minutes')
}

function resetOnMapRefresh() {
  selectedDistrict.value = '全部区域'
  rcb.value = DISTRICT_RCB_DEFAULTS['全部区域']
  carbonBudgetTravelTime.value = CARBON_BUDGET_TRAVEL_TIME_DEFAULT
  carbonBudgetMessage.value = ''
  resetCarbonProgress()
  if (carbonBudgetResults) carbonBudgetResults.value = null
  if (carbonBudgetDistrict) carbonBudgetDistrict.value = null
  if (carbonBudgetDisplayMode) carbonBudgetDisplayMode.value = 'icb'
}

defineExpose({ resetOnMapRefresh })

</script>

<template>
  <div class="carbon-budget-section">
    <h2>{{ t('nanjingCarbonBudget') }}</h2>

    <!-- 区域选择 -->
    <div class="input-group">
      <label>{{ t('selectCalcDistrict') }}</label>
      <select
        v-model="selectedDistrict"
        class="select-field"
        :disabled="districts.length === 0"
      >
        <option v-if="districts.length === 0" value="" disabled>{{ t('loading') }}</option>
        <option v-for="district in districts" :key="district" :value="district">
          {{ formatDistrictName(district) }}
        </option>
      </select>
      <small class="input-hint">{{ t('districtHint') }}</small>
    </div>

    <!-- RCB输入 -->
    <div class="input-group">
      <label>{{ t('rcbLabel') }}</label>
      <input
        type="number"
        v-model.number="rcb"
        min="0.1"
        step="0.1"
        :placeholder="t('rcbPlaceholder')"
        class="input-field"
      />
    </div>

    <div class="travel-time-input-horizontal">
      <input
        type="number"
        v-model.number="carbonBudgetTravelTime"
        :min="TRAVEL_TIME_MIN"
        :max="TRAVEL_TIME_MAX"
        :step="TRAVEL_TIME_STEP"
        @change="onCarbonBudgetTravelTimeInput"
        @blur="onCarbonBudgetTravelTimeInput"
      />
      <span class="travel-time-label">{{ t('minuteLivingCircle') }}</span>
    </div>

    <!-- 计算按钮 -->
    <button
      class="calculate-btn"
      @click="calculateCarbonBudget"
      :disabled="isCalculatingCarbonBudget"
      style="margin-top: 15px;"
    >
      {{ isCalculatingCarbonBudget ? t('calculating') : t('calculateIndividualCarbonBudget') }}
    </button>

    <!-- 计算消息 -->
    <div v-if="carbonBudgetMessage" class="calculation-message">
      {{ t.text(carbonBudgetMessage) }}
    </div>

    <!-- 进度条 -->
    <AnalysisProgressBar
      v-if="isCalculatingCarbonBudget"
      :progress="carbonBudgetProgress"
      :status="carbonBudgetStatus"
    />

    <!-- 结果显示 -->
    <div v-if="carbonBudgetResults && carbonBudgetResults.stats" class="carbon-budget-results">
      <h3>{{ t('calcResults') }}</h3>

      <!-- 统计信息 -->
      <div class="results-summary">
          <div class="summary-item">
            <span class="summary-label">{{ t('calcDistrict') }}</span>
            <span class="summary-value">{{ formatDistrictName(selectedDistrict) }}</span>
          </div>
          <div class="summary-item">
            <span class="summary-label">{{ t('validDistrictCount') }}</span>
            <span class="summary-value">{{ getValidCells() }} {{ t('cellsUnit') }}</span>
          </div>
          <div class="summary-item">
            <span class="summary-label">{{ t('rcbTonsPerYear') }}</span>
            <span class="summary-value">{{ carbonBudgetResults.stats.rcb_tons }} {{ t('tonsUnit') }}</span>
          </div>
      </div>

      <!-- ICB 分布统计 -->
      <div v-if="getICBStats()" class="results-section">
        <h4>{{ t('icbDistributionStats') }}</h4>
        <div class="stats-grid">
          <div class="stat-item">
            <span class="stat-label">{{ t('statMin') }}</span>
            <span class="stat-value">{{ formatICB(getMinICB()) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMax') }}</span>
            <span class="stat-value">{{ formatICB(getMaxICB()) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMean') }}</span>
            <span class="stat-value">{{ formatICB(getAvgICB()) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMedian') }}</span>
            <span class="stat-value">{{ formatICB(getMedianICB()) }}</span>
          </div>
        </div>
      </div>

      <!-- 可达性统计 -->
      <div v-if="getAccStats()" class="results-section">
        <h4>{{ t('multiActivityAccStats') }}</h4>
        <div class="stats-grid">
          <div class="stat-item">
            <span class="stat-label">{{ t('statMin') }}</span>
            <span class="stat-value">{{ formatNumber(getAccStats().min) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMax') }}</span>
            <span class="stat-value">{{ formatNumber(getAccStats().max) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMean') }}</span>
            <span class="stat-value">{{ formatNumber(getAccStats().mean) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statStdDev') }}</span>
            <span class="stat-value">{{ formatNumber(getAccStats().std) }}</span>
          </div>
        </div>
      </div>

      <!-- 最低碳预算统计 -->
      <div v-if="getMinCbStats()" class="results-section">
        <h4>{{ t('minCbDistributionStats') }}</h4>
        <div class="stats-grid">
          <div class="stat-item">
            <span class="stat-label">{{ t('statMin') }}</span>
            <span class="stat-value">{{ formatMinCb(getMinCbStats().min) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMax') }}</span>
            <span class="stat-value">{{ formatMinCb(getMinCbStats().max) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMean') }}</span>
            <span class="stat-value">{{ formatMinCb(getMinCbStats().mean) }}</span>
          </div>
          <div class="stat-item">
            <span class="stat-label">{{ t('statMedian') }}</span>
            <span class="stat-value">{{ formatMinCb(getMinCbStats().median) }}</span>
          </div>
        </div>
      </div>

    </div>
  </div>
</template>

<style scoped>

/* 输入组样式 */
.input-group {
  margin-bottom: 15px;
}

.input-group label {
  display: block;
  margin-bottom: 5px;
  font-weight: 600;
  color: #495057;
  font-size: 16px;
}

.input-field {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid #ced4da;
  border-radius: 4px;
  font-size: 15px;
  box-sizing: border-box;
  transition: border-color 0.2s, box-shadow 0.2s;
}

.input-field:focus {
  outline: none;
  border-color: #007bff;
  box-shadow: 0 0 0 0.2rem rgba(0, 123, 255, 0.25);
}

.select-field {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid #ced4da;
  border-radius: 4px;
  font-size: 15px;
  background-color: white;
  cursor: pointer;
  transition: border-color 0.2s, box-shadow 0.2s;
}

.select-field:focus {
  outline: none;
  border-color: #007bff;
  box-shadow: 0 0 0 0.2rem rgba(0, 123, 255, 0.25);
}

.input-hint {
  display: block;
  margin-top: 5px;
  font-size: 15px;
  color: #6c757d;
  font-style: italic;
}

/* 计算消息样式 */
.calculation-message {
  margin-top: 10px;
  padding: 10px;
  background-color: #e9ecef;
  border-radius: 4px;
  font-size: 15px;
  color: #495057;
}

/* 结果显示样式 */
.carbon-budget-results {
  margin-top: 20px;
  padding: 15px;
  background-color: #f8f9fa;
  border-radius: 6px;
  border: 1px solid #dee2e6;
}

.carbon-budget-results h3 {
  margin-top: 0;
  margin-bottom: 15px;
  color: #2c3e50;
  font-size: 20px;
}

.results-summary {
  display: grid;
  grid-template-columns: repeat(1, 1fr);
  gap: 10px;
  margin-bottom: 20px;
  padding: 10px;
  background-color: white;
  border-radius: 4px;
}

.summary-item {
  display: flex;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid #e9ecef;
}

.summary-item:last-child {
  border-bottom: none;
}

.summary-label {
  font-weight: 500;
  color: #495057;
  font-size: 15px;
}

.summary-value {
  color: #007bff;
  font-weight: 600;
  font-size: 15px;
}

.results-section {
  margin-top: 15px;
  padding: 10px;
  background-color: white;
  border-radius: 4px;
}

.results-section h4 {
  margin-top: 0;
  margin-bottom: 10px;
  color: #495057;
  font-size: 16px;
  font-weight: 600;
}

/* 统计网格样式 */
.stats-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 10px;
  margin-bottom: 10px;
}

.stat-item {
  display: flex;
  justify-content: space-between;
  padding: 8px;
  background-color: #f8f9fa;
  border-radius: 4px;
  border: 1px solid #e9ecef;
}

.stat-label {
  font-weight: 500;
  color: #495057;
}

.stat-value {
  color: #007bff;
  font-weight: 600;
}

/* 地图模式选择器样式 */
.map-mode-selector {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
  padding: 10px;
  background-color: #f8f9fa;
  border-radius: 4px;
}

.map-mode-selector label {
  font-weight: 500;
  color: #495057;
  font-size: 15px;
  margin: 0;
}

.mode-buttons {
  display: flex;
  gap: 5px;
}

.mode-btn {
  padding: 6px 12px;
  border: 1px solid #ced4da;
  border-radius: 4px;
  background-color: white;
  color: #495057;
  font-size: 15px;
  cursor: pointer;
  transition: all 0.2s;
}

.mode-btn:hover {
  background-color: #e9ecef;
  border-color: #adb5bd;
}

.mode-btn.active {
  background-color: #007bff;
  color: white;
  border-color: #007bff;
}

/* 透明度控制样式 */
.opacity-control {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
  padding: 8px;
  background-color: #f8f9fa;
  border-radius: 4px;
}

.opacity-control label {
  font-size: 15px;
  color: #495057;
  font-weight: 500;
  white-space: nowrap;
}

.opacity-control input[type="range"] {
  flex: 1;
  height: 6px;
  border-radius: 3px;
  background: #ddd;
  outline: none;
  -webkit-appearance: none;
  appearance: none;
}

.opacity-control input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #007bff;
  cursor: pointer;
}

.opacity-control input[type="range"]::-moz-range-thumb {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #007bff;
  cursor: pointer;
  border: none;
}

.opacity-value {
  font-size: 15px;
  color: #495057;
  font-weight: 600;
  min-width: 40px;
  text-align: right;
}

/* 图例样式（用于右侧地图） */
:deep(.carbon-budget-legend) {
  background-color: white;
  padding: 10px;
  border-radius: 4px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  font-size: 15px;
  min-width: 150px;
}

:deep(.carbon-budget-legend .legend-title) {
  font-weight: 600;
  color: #495057;
  margin-bottom: 8px;
  text-align: center;
  font-size: 15px;
}

:deep(.carbon-budget-legend .legend-scale) {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

:deep(.carbon-budget-legend .legend-item) {
  display: flex;
  align-items: center;
  gap: 8px;
}

:deep(.carbon-budget-legend .legend-color) {
  width: 20px;
  height: 16px;
  border: 1px solid #ccc;
  border-radius: 2px;
  flex-shrink: 0;
}

:deep(.carbon-budget-legend .legend-label) {
  color: #495057;
  font-size: 15px;
}

:deep(.carbon-budget-legend .legend-nodata) {
  color: #6c757d;
  font-style: italic;
  text-align: center;
  padding: 5px 0;
}

/* 活动出行模拟子模块样式 */
.collapsible-section {
  margin-top: 20px;
  border: 1px solid #dee2e6;
  border-radius: 6px;
  overflow: hidden;
}

.collapsible-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 15px;
  background-color: #f8f9fa;
  cursor: pointer;
  transition: background-color 0.2s;
}

.collapsible-header:hover {
  background-color: #e9ecef;
}

.collapsible-header h2 {
  margin: 0;
  font-size: 18px;
  color: #495057;
}

.collapse-icon {
  font-size: 15px;
  color: #6c757d;
  transition: transform 0.2s;
}

.collapsible-content {
  padding: 15px;
  background-color: white;
  border-top: 1px solid #dee2e6;
}

</style>
