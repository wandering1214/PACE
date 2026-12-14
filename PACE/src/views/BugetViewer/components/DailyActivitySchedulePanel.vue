<script setup>
import { inject, ref, watch } from 'vue'
import { fetchGeocodeResults } from '../composables/geocodeSearch.js'

const emit = defineEmits([
  'pan-to-location',
  'enable-map-pick',
  'disable-map-pick',
  'confirmed'
])

const t = inject('t', (key, params) => key)
const selectedCity = inject('selectedCity', ref('南京'))
const schedule = inject('dailyActivitySchedule', null)

if (!schedule) {
  throw new Error('DailyActivitySchedulePanel requires dailyActivitySchedule')
}

const {
  activities,
  activitiesConfirmed,
  activeMapPickRowId,
  confirmError,
  canConfirmActivities,
  confirmedScheduleLines,
  pendingCommutePrompt,
  COMMUTE_MODE_OPTIONS,
  MAX_FIXED_ACTIVITIES,
  canAddActivity,
  getActivityDisplayName,
  requestAddActivity,
  confirmPendingCommute,
  cancelPendingCommute,
  removeActivity,
  cancelMapPick,
  startMapPick,
  selectLocation,
  onActivityEndTimeChange,
  onActivityStartTimeChange,
  confirmActivities: doConfirmActivities,
  resetConfirmation,
  refreshCommuteLegCarbon,
  commuteCarbonLoading,
  commuteCarbonError,
  confirmedScheduleTotalCarbonG
} = schedule

watch(
  () => activities.value,
  () => resetConfirmation(),
  { deep: true }
)

function pendingPromptTitle() {
  const prompt = pendingCommutePrompt.value
  if (!prompt) return ''
  const fromName = getActivityDisplayName(
    prompt.fromRow || prompt.fromItem?.row,
    prompt.fromRow
      ? activities.value.findIndex((r) => r.id === prompt.fromRow.id)
      : prompt.fromItem?.index ?? 0
  )
  const toLabel = prompt.kind === 'add'
    ? t('activityN', { n: prompt.nextIndex })
    : getActivityDisplayName(prompt.toItem.row, prompt.toItem.index)
  return t('selectCommuteModePrompt', { from: fromName, to: toLabel })
}

async function searchLocation(row) {
  if (row.locationMethod === 'map' || activeMapPickRowId.value === row.id) return
  const q = String(row.searchQuery || '').trim()
  if (!q) {
    row.searchError = t('enterAddress')
    return
  }
  row.searching = true
  row.searchError = ''
  row.searchResults = []
  try {
    const city = selectedCity.value || '南京'
    const { success, results, message } = await fetchGeocodeResults(q, city)
    if (!success) {
      row.searchError = message || t('searchFailed', { msg: '' })
      return
    }
    if (results.length > 0) {
      row.searchResults = results.map((item) => ({
        display_name: item.display_name,
        display_name_en: item.display_name_en,
        lat: item.lat,
        lng: item.lng,
        source: item.source
      }))
    } else {
      row.searchError = message || t('addressNotFound')
    }
  } catch (e) {
    row.searchError = t('searchFailed', { msg: e.message || t('backendNotRunning') })
  } finally {
    row.searching = false
  }
}

function onSelectLocation(row, item) {
  const loc = selectLocation(row, item)
  if (loc) {
    emit('pan-to-location', { lat: loc.lat, lng: loc.lng, zoom: 14 })
  }
}

function onStartMapPick(row) {
  const rowId = startMapPick(row)
  if (rowId != null) {
    emit('enable-map-pick', { hint: t('mapPickActivityLocation') })
  } else if (activeMapPickRowId.value == null) {
    emit('disable-map-pick')
  }
}

function onCancelMapPick() {
  cancelMapPick()
  emit('disable-map-pick')
}

function onAddActivity() {
  const result = requestAddActivity()
  if (result?.atLimit) {
    alert(t('maxFixedActivitiesReached', { max: MAX_FIXED_ACTIVITIES }))
  }
}

function onConfirmCommutePrompt() {
  const result = confirmPendingCommute()
  if (result?.atLimit) {
    alert(t('maxFixedActivitiesReached', { max: MAX_FIXED_ACTIVITIES }))
    return
  }
  if (result?.continued) return
  if (result?.added && result.row) {
    emit('disable-map-pick')
  }
  if (result?.success) {
    afterConfirmSuccess(result)
  }
}

function onCancelCommutePrompt() {
  cancelPendingCommute()
}

function afterConfirmSuccess(result) {
  refreshCommuteLegCarbon(selectedCity.value || '南京')
  emit('confirmed', result)
  if (result.first) {
    emit('pan-to-location', {
      lat: result.first.lat,
      lng: result.first.lng,
      zoom: 13
    })
  }
}

function formatLegCarbonG(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return ''
  return String(Math.round(n))
}

function onConfirmActivities() {
  const result = doConfirmActivities()
  if (result.needsCommutePrompt) return
  if (!result.success) return
  afterConfirmSuccess(result)
}

defineExpose({ cancelMapPick: onCancelMapPick })
</script>

<template>
  <div class="daily-activity-schedule-panel">
    <div class="sub-section">
      <div class="dar-section-head">
        <h3>{{ t('todayActivitySchedule') }}</h3>
      </div>

      <div v-for="(row, idx) in activities" :key="row.id" class="dar-activity-card">
        <div class="recommend-activity-row-head">
          <span class="recommend-activity-row-label">{{ t('activityN', { n: idx + 1 }) }}</span>
          <button type="button" class="pa-remove-btn" @click="removeActivity(row.id)">
            {{ t('removeActivity') }}
          </button>
        </div>

        <div class="travel-recommend-row">
          <label class="travel-recommend-label">{{ t('activityName') }}</label>
          <div class="pa-search-row">
            <input
              :value="row.demoName ? t.place(row.name) : row.name"
              @input="row.demoName = false; row.name = $event.target.value"
              type="text"
              class="pa-search-input"
              :placeholder="t('activityNamePlaceholder')"
            />
          </div>
        </div>

        <div class="travel-recommend-row">
          <label class="travel-recommend-label">{{ t('searchLocation') }}</label>
          <div v-if="row.locationMethod !== 'map'" class="dar-location-search">
            <div class="pa-search-row">
              <input
                :value="row.selectedPlace && row.searchQuery === row.selectedPlace.display_name ? t.place(row.searchQuery, row.selectedPlace.display_name_en) : row.searchQuery"
                @input="row.selectedPlace = null; row.searchQuery = $event.target.value"
                type="text"
                class="pa-search-input"
                :placeholder="t('locationSearchPlaceholder')"
                :disabled="activeMapPickRowId === row.id"
                @keyup.enter="searchLocation(row)"
              />
            </div>
            <div class="dar-search-actions">
              <button
                type="button"
                class="pa-search-btn"
                :disabled="row.searching || activeMapPickRowId === row.id"
                @click="searchLocation(row)"
              >
                {{ row.searching ? '...' : t('search') }}
              </button>
              <button
                type="button"
                class="pa-pick-btn"
                :class="{ active: activeMapPickRowId === row.id }"
                :disabled="row.locationMethod === 'search'"
                @click="onStartMapPick(row)"
              >
                {{ t('mapPick') }}
              </button>
            </div>
          </div>
          <div v-else class="dar-location-search">
            <span class="dar-map-locked-text">{{ t('activityMapLocked') }}</span>
          </div>
          <p v-if="row.searchError" class="search-error">{{ t.text(row.searchError) }}</p>
          <div
            v-if="row.searchResults.length && row.locationMethod !== 'map'"
            class="pa-search-results"
          >
            <button
              v-for="item in row.searchResults"
              :key="item.display_name"
              type="button"
              class="dar-search-result-item"
              @click="onSelectLocation(row, item)"
            >
              <span class="dar-search-result-text">{{ t.place(item.display_name, item.display_name_en) }}</span>
              <span
                v-if="item.source === 'tianditu' || item.source === 'tianditu_suggest' || item.source === 'amap' || item.source === 'amap_tips'"
                class="dar-search-badge dar-search-badge-tdt"
              >{{ t('geocodeSourceTianditu') }}</span>
              <span v-else class="dar-search-badge dar-search-badge-local">{{ t('geocodeSourceLocal') }}</span>
            </button>
          </div>
          <p v-if="row.lat != null" class="dar-selected-coords">
            <span
              v-if="row.locationMethod === 'map'"
              class="dar-search-badge dar-search-badge-local"
            >{{ t('selectedViaMap') }}</span>
            <span
              v-else-if="row.locationMethod === 'search'"
              class="dar-search-badge dar-search-badge-tdt"
            >{{ t('selectedViaSearch') }}</span>
            {{ t.place(row.searchQuery, row.selectedPlace?.display_name_en) || `${row.lat.toFixed(4)}, ${row.lng.toFixed(4)}` }}
          </p>
        </div>

        <div class="dar-time-row">
          <div class="travel-recommend-row dar-time-field">
            <label class="travel-recommend-label">{{ t('startTime') }}</label>
            <input
              v-model="row.startTime"
              type="time"
              step="60"
              class="pa-time-input"
              @change="onActivityStartTimeChange(row)"
            />
          </div>
          <div class="travel-recommend-row dar-time-field">
            <label class="travel-recommend-label">{{ t('endTime') }}</label>
            <input
              v-model="row.endTime"
              type="time"
              step="60"
              class="pa-time-input"
              @change="onActivityEndTimeChange(row)"
            />
          </div>
        </div>
      </div>

      <p v-if="activities.length === 0" class="input-hint dar-empty-hint">
        {{ t('addActivityEmptyHint', { action: t('addActivity') }) }}
      </p>
      <p v-else-if="!canAddActivity" class="input-hint dar-empty-hint">
        {{ t('maxFixedActivitiesReached', { max: MAX_FIXED_ACTIVITIES }) }}
      </p>

      <div class="dar-add-btn-row">
        <button
          type="button"
          class="search-btn dar-add-btn"
          :disabled="!canAddActivity"
          @click="onAddActivity"
        >
          {{ t('addActivity') }}
        </button>
      </div>

      <button
        v-if="activities.length > 0"
        type="button"
        class="pa-confirm-btn"
        :disabled="!canConfirmActivities"
        @click="onConfirmActivities"
      >
        {{ t('confirmActivities') }}
      </button>
      <p v-if="confirmError" class="pa-form-error">{{ t(confirmError) }}</p>

      <div v-if="activitiesConfirmed && confirmedScheduleLines.length" class="dar-confirmed-panel">
        <div class="dar-confirmed-head">
          <h3>{{ t('confirmedActivities') }}</h3>
          <span
            v-if="confirmedScheduleTotalCarbonG != null"
            class="dar-confirmed-total-carbon"
          >
            {{ t('confirmedScheduleTotalCarbon', { carbon: formatLegCarbonG(confirmedScheduleTotalCarbonG) }) }}
          </span>
        </div>
        <template v-for="item in confirmedScheduleLines" :key="item.key">
          <div v-if="item.kind === 'activity'" class="dar-confirmed-item dar-confirmed-activity">
            <span class="dar-confirmed-time">{{ item.time }}</span>
            <span class="dar-confirmed-name">{{ item.name }}</span>
          </div>
          <div v-else class="dar-confirmed-item dar-confirmed-commute">
            <div class="dar-commute-text">
              {{ t('commuteToNext', { from: item.fromName, to: item.toName, mode: item.modeLabel }) }}
              <template v-if="item.distanceKm != null && item.distanceKm > 0">
                <span class="dar-commute-meta">
                  {{ t('commuteDistanceKm', { distance: Number(item.distanceKm).toFixed(1) }) }}
                </span>
              </template>
            </div>
            <div
              v-if="item.carbonG != null || commuteCarbonLoading || (item.gapMinutes != null && item.gapMinutes >= 0)"
              class="dar-commute-carbon-line"
            >
              <span
                v-if="item.carbonG != null"
                class="dar-commute-carbon"
              >
                {{ t('commuteCarbonEmission', { carbon: formatLegCarbonG(item.carbonG) }) }}
              </span>
              <span v-else-if="commuteCarbonLoading" class="dar-commute-carbon dar-commute-carbon--loading">
                {{ t('commuteCarbonCalculating') }}
              </span>
              <template v-if="item.gapMinutes != null && item.gapMinutes >= 0">
                <span class="dar-commute-meta">
                  {{ t('commuteGapMinutes', { minutes: item.gapMinutes }) }}
                </span>
              </template>
            </div>
          </div>
        </template>
        <p v-if="commuteCarbonError && !commuteCarbonLoading" class="dar-commute-carbon-error">
          {{ commuteCarbonError.startsWith('commute') ? t(commuteCarbonError) : t.text(commuteCarbonError) }}
        </p>
      </div>
    </div>

    <div
      v-if="pendingCommutePrompt"
      class="commute-dialog-overlay"
      @click.self="onCancelCommutePrompt"
    >
      <div class="commute-dialog">
        <h3>{{ pendingPromptTitle() }}</h3>
        <div class="commute-options">
          <label
            v-for="m in COMMUTE_MODE_OPTIONS"
            :key="m.value"
            class="commute-option"
          >
            <input
              v-model="pendingCommutePrompt.selectedMode"
              type="radio"
              :value="m.value"
            />
            <span>{{ t.mode(m.value) }}</span>
          </label>
        </div>
        <div class="dialog-buttons">
          <button type="button" class="dialog-btn cancel" @click="onCancelCommutePrompt">
            {{ t('cancel') }}
          </button>
          <button type="button" class="dialog-btn confirm" @click="onConfirmCommutePrompt">
            {{ t('confirm') }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="less" src="@/assets/css/AccessibilityAnalysis.less"></style>
