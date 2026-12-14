<script setup>
import { inject, computed, ref } from 'vue'

const selection = inject('personalLocationSelection', null)
const t = inject('t', (key) => key)
const emit = defineEmits(['pan-to-location'])

const selectedLocations = computed(() => selection?.selectedLocations?.value ?? [])
const isSelectingLocations = computed(() => selection?.isSelectingLocations?.value ?? false)
const selectionConfirmed = computed(() => selection?.selectionConfirmed?.value ?? false)
const currentSelectionType = computed(() => selection?.currentSelectionType?.value ?? 'home')

const homeMethod = computed(() => selection?.homeSelectionMethod?.value ?? null)
const workMethod = computed(() => selection?.workSelectionMethod?.value ?? null)

// 居住位置搜索状态
const selectedPlaces = ref({ home: null, work: null })
const homeSearchQuery = ref('')
const homeSearchResults = ref([])
const homeSearching = ref(false)
const homeSearchError = ref('')

// 工作位置搜索状态
const workSearchQuery = ref('')
const workSearchResults = ref([])
const workSearching = ref(false)
const workSearchError = ref('')

// 已有位置的快速信息
const existingHome = computed(() => selectedLocations.value.find(l => l.type === 'home'))
const existingWork = computed(() => selectedLocations.value.find(l => l.type === 'work'))

async function searchLocation(type) {

  const mRef = type === 'home' ? homeMethod : workMethod
  if (mRef.value === 'map') return

  const q = type === 'home' ? homeSearchQuery.value : workSearchQuery.value
  const trimmed = String(q || '').trim()
  if (!trimmed) {
    if (type === 'home') homeSearchError.value = t('enterAddress')
    else workSearchError.value = t('enterAddress')
    return
  }
  if (type === 'home') {
    homeSearching.value = true; homeSearchError.value = ''; homeSearchResults.value = []
  } else {
    workSearching.value = true; workSearchError.value = ''; workSearchResults.value = []
  }
  try {
    const query = encodeURIComponent(trimmed.includes('南京') ? trimmed : `南京市${trimmed}`)
    const res = await fetch(`http://127.0.0.1:5000/api/geocode?q=${query}`)
    const json = await res.json().catch(() => ({}))
    if (!res.ok || !json.success) throw new Error(json.error || `请求失败 ${res.status}`)
    const data = json.results || []
    if (data.length > 0) {
      const results = data.map(item => ({
        display_name: item.display_name,
        display_name_en: item.display_name_en || item.name_en,
        lat: parseFloat(item.lat),
        lon: parseFloat(item.lng || item.lon)
      }))
      if (type === 'home') homeSearchResults.value = results
      else workSearchResults.value = results
    } else {
      if (type === 'home') homeSearchError.value = t('addressNotFound')
      else workSearchError.value = t('addressNotFound')
    }
  } catch (e) {
    const msg = t('searchFailed', { msg: e.message || t('backendNotRunning') })
    if (type === 'home') homeSearchError.value = msg
    else workSearchError.value = msg
  } finally {
    if (type === 'home') homeSearching.value = false
    else workSearching.value = false
  }
}

function selectResult(type, item) {
  if (!selection) return

  const mRef = type === 'home' ? homeMethod : workMethod
  if (mRef.value === 'map') return

  selectedPlaces.value[type] = item
  selection.addLocation(item.lat, item.lon, type, 'search')
  if (type === 'home') {
    homeSearchResults.value = []
    homeSearchQuery.value = item.display_name
  } else {
    workSearchResults.value = []
    workSearchQuery.value = item.display_name
  }
  emit('pan-to-location', { lat: item.lat, lng: item.lon })
}

function startSelecting() {
  if (!selection) return
  selection.startLocationSelection()
}
</script>

<template>
  <div v-if="selection" class="sub-section location-selection-section">
    <h3>{{ t('selectHomeAndWork') }}</h3>

    <div v-if="!isSelectingLocations && !selectionConfirmed" class="location-selection-buttons">
      <button
        class="start-selection-btn"
        @click="startSelecting"
      >
        {{ t('startSelection') }}
      </button>
    </div>

    <div v-if="isSelectingLocations" class="location-search-area">
      <!-- 初始提示 -->
      <div v-if="!homeMethod && !workMethod" class="loc-method-hint">
        {{ t('searchOrMapHint') }}
      </div>

      <!-- 地图选点类型切换 -->
      <div class="location-type-selection">
        <span class="type-label">{{ t('mapClickTargetType') }}</span>
        <div class="type-buttons">
          <button
            class="type-btn"
            :class="{ active: currentSelectionType === 'home' }"
            :disabled="homeMethod === 'search'"
            @click="selection.setCurrentSelectionType('home')"
          >
            {{ t('homeLocation') }}
          </button>
          <button
            class="type-btn"
            :class="{ active: currentSelectionType === 'work' }"
            :disabled="workMethod === 'search'"
            @click="selection.setCurrentSelectionType('work')"
          >
            {{ t('workLocation') }}
          </button>
        </div>
      </div>

      <!-- 居住位置搜索 -->
      <div class="search-type-block">
        <div class="search-type-header">
          <span class="search-type-label">{{ t('homeLocation') }}</span>
          <span v-if="homeMethod === 'map'" class="type-method-badge map-badge">{{ t('selectedViaMap') }}</span>
          <span v-else-if="homeMethod === 'search'" class="type-method-badge search-badge">{{ t('selectedViaSearch') }}</span>
          <span v-else class="type-method-badge none-badge">{{ t('notSelected') }}</span>
        </div>
        <div v-if="homeMethod !== 'map'" class="loc-search-row">
          <input
            :value="selectedPlaces.home && homeSearchQuery === selectedPlaces.home.display_name ? t.place(homeSearchQuery, selectedPlaces.home.display_name_en) : homeSearchQuery"
            @input="selectedPlaces.home = null; homeSearchQuery = $event.target.value"
            type="text"
            class="loc-search-input"
            :placeholder="t('searchAddress')"
            @keyup.enter="searchLocation('home')"
          />
          <button
            type="button"
            class="loc-search-btn"
            :disabled="homeSearching"
            @click="searchLocation('home')"
          >
            {{ homeSearching ? '...' : t('search') }}
          </button>
        </div>
        <div v-else class="loc-search-row">
          <span class="loc-map-locked-text">
            {{ t('homeMapLocked') }}
          </span>
        </div>
        <div v-if="homeSearchResults.length > 0" class="loc-search-results">
          <button
            v-for="(item, i) in homeSearchResults"
            :key="i"
            type="button"
            class="loc-search-result-item"
            @click="selectResult('home', item)"
          >
            {{ t.place(item.display_name, item.display_name_en) }}
          </button>
        </div>
        <p v-if="homeSearchError" class="loc-search-error">{{ t.text(homeSearchError) }}</p>
      </div>

      <!-- 工作位置搜索 -->
      <div class="search-type-block">
        <div class="search-type-header">
          <span class="search-type-label">{{ t('workLocation') }}</span>
          <span v-if="workMethod === 'map'" class="type-method-badge map-badge">{{ t('selectedViaMap') }}</span>
          <span v-else-if="workMethod === 'search'" class="type-method-badge search-badge">{{ t('selectedViaSearch') }}</span>
          <span v-else class="type-method-badge none-badge">{{ t('notSelected') }}</span>
        </div>
        <div v-if="workMethod !== 'map'" class="loc-search-row">
          <input
            :value="selectedPlaces.work && workSearchQuery === selectedPlaces.work.display_name ? t.place(workSearchQuery, selectedPlaces.work.display_name_en) : workSearchQuery"
            @input="selectedPlaces.work = null; workSearchQuery = $event.target.value"
            type="text"
            class="loc-search-input"
            :placeholder="t('searchAddress')"
            @keyup.enter="searchLocation('work')"
          />
          <button
            type="button"
            class="loc-search-btn"
            :disabled="workSearching"
            @click="searchLocation('work')"
          >
            {{ workSearching ? '...' : t('search') }}
          </button>
        </div>
        <div v-else class="loc-search-row">
          <span class="loc-map-locked-text">
            {{ t('workMapLocked') }}
          </span>
        </div>
        <div v-if="workSearchResults.length > 0" class="loc-search-results">
          <button
            v-for="(item, i) in workSearchResults"
            :key="i"
            type="button"
            class="loc-search-result-item"
            @click="selectResult('work', item)"
          >
            {{ t.place(item.display_name, item.display_name_en) }}
          </button>
        </div>
        <p v-if="workSearchError" class="loc-search-error">{{ t.text(workSearchError) }}</p>
      </div>
    </div>

    <div v-if="selectedLocations.length > 0" class="selected-locations-list">
      <div class="locations-list-title">{{ t('selectedLocations') }}</div>
      <div
        v-for="location in selectedLocations"
        :key="location.id"
        class="location-item"
      >
        <span class="location-type-icon">
          {{ location.type === 'home' ? '🏠' : '💼' }}
        </span>
        <span class="location-type-label">
          {{ location.type === 'home' ? t('homeLocation') : t('workLocation') }}
        </span>
        <span class="location-coords">
          ({{ location.lat.toFixed(5) }}, {{ location.lng.toFixed(5) }})
        </span>
        <button
          v-if="isSelectingLocations"
          class="remove-location-btn"
          @click="selection.removeLocation(location.id)"
        >
          ×
        </button>
      </div>
    </div>

    <div v-if="isSelectingLocations" class="location-selection-buttons confirm-bottom">
      <button
        class="confirm-selection-btn"
        @click="selection.confirmLocationSelection()"
      >
        {{ t('confirm') }}
      </button>
    </div>

    <div v-if="selectionConfirmed" class="selection-confirmed-info">
      <span class="confirmed-icon">✓</span>
      <span class="confirmed-text">
        {{ t('locationsSelectedSummary', {
          total: selectedLocations.length,
          home: selectedLocations.filter(l => l.type === 'home').length,
          work: selectedLocations.filter(l => l.type === 'work').length
        }) }}
      </span>
    </div>
  </div>
</template>

<style scoped>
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
.location-selection-buttons.confirm-bottom {
  margin-top: 4px;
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

/* 互斥提示 */
.loc-method-hint {
  padding: 8px 12px;
  background: #ecf5ff;
  border: 1px solid #b3d8ff;
  border-radius: 6px;
  font-size: 15px;
  color: #409eff;
  text-align: center;
}
.loc-method-hint strong {
  color: #e6a23c;
}

/* 地图选点类型切换 */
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
.type-btn:hover:not(:disabled) {
  border-color: #409eff;
  color: #409eff;
}
.type-btn.active {
  background: #409eff;
  color: white;
  border-color: #409eff;
}
.type-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* 搜索区域 */
.location-search-area {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px;
  background: #f5f7fa;
  border-radius: 6px;
}
.search-type-block {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
  background: white;
  border-radius: 4px;
  border: 1px solid #e4e7ed;
}
.search-type-header {
  display: flex;
  align-items: center;
  gap: 8px;
}
.search-type-label {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}
.type-method-badge {
  font-size: 15px;
  padding: 2px 8px;
  border-radius: 10px;
}
.type-method-badge.map-badge {
  background: #e8f4fd;
  color: #409eff;
}
.type-method-badge.search-badge {
  background: #ecf5ff;
  color: #67c23a;
}
.type-method-badge.none-badge {
  background: #f5f7fa;
  color: #c0c4cc;
}
.loc-search-row {
  display: flex;
  gap: 4px;
}
.loc-search-input {
  flex: 1;
  min-width: 0;
  padding: 6px 10px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  font-size: 15px;
}
.loc-search-btn {
  flex: none;
  padding: 6px 12px;
  background: #409eff;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
  white-space: nowrap;
}
.loc-search-btn:disabled {
  background: #a0cfff;
  cursor: not-allowed;
}
.loc-map-locked-text {
  flex: 1;
  padding: 6px 10px;
  font-size: 15px;
  color: #909399;
  font-style: italic;
}
.loc-search-results {
  max-height: 130px;
  overflow-y: auto;
}
.loc-search-result-item {
  display: block;
  width: 100%;
  text-align: left;
  padding: 5px 8px;
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 3px;
  margin-bottom: 2px;
  cursor: pointer;
  font-size: 15px;
  color: #606266;
}
.loc-search-result-item:hover {
  background: #ecf5ff;
  color: #409eff;
}
.loc-search-error {
  color: #f56c6c;
  font-size: 15px;
  margin: 2px 0 0 0;
}

/* 已选位置列表 */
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
</style>
