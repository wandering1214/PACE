<template>
  <div class="activity-preference">
    <div class="preference-header">
      <h3>{{ t('activityPreferenceTitle') }}</h3>
    </div>

    <div class="sliders">
      <div v-for="(label, key) in activityLabels" :key="key" class="slider-item">
        <div class="slider-label">
          <span class="activity-name">{{ label }}</span>
          <span class="weight-value">
            {{ tripCounts[key] }}{{ t('tripsPerWeekUnit') }}
          </span>
        </div>
        <input
          type="range"
          min="0"
          max="10"
          step="1"
          :value="tripCounts[key]"
          @input="onSliderChange(key, $event)"
          class="slider"
        />
      </div>
    </div>

    <div class="preference-actions">
      <button class="reset-btn" @click="resetToDefault">{{ t('resetDefault') }}</button>
      <button class="apply-btn" @click="applyPreferences" :disabled="totalTrips <= 0">
        {{ t('applyPreferences') }}
      </button>
    </div>

    <!-- 成功对话框 -->
    <div v-if="showSuccessDialog" class="success-dialog-overlay" @click.self="closeSuccessDialog">
      <div class="success-dialog">
        <div class="success-icon">✓</div>
        <p class="success-message">{{ t('preferenceSuccess') }}</p>
        <button class="dialog-confirm-btn" @click="closeSuccessDialog">{{ t('confirm') }}</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, inject } from 'vue'

const emit = defineEmits(['apply'])
const t = inject('t', (key) => key)

const TRIP_COUNT_MIN = 0
const TRIP_COUNT_MAX = 10
const TRIP_COUNT_DEFAULT = 3

const activityLabels = computed(() => ({
  education: t('activityEducation'),
  medical: t('activityMedical'),
  shopping: t('activityShopping'),
  catering: t('activityCatering'),
  recreation: t('activityRecreation')
}))

const ACTIVITY_KEYS = ['education', 'medical', 'shopping', 'catering', 'recreation']

function createDefaultTripCounts() {
  return Object.fromEntries(ACTIVITY_KEYS.map((key) => [key, TRIP_COUNT_DEFAULT]))
}

const defaultTripCounts = createDefaultTripCounts()
const tripCounts = ref({ ...defaultTripCounts })
const showSuccessDialog = ref(false)

function computeWeightsFromTripCounts(counts) {
  const total = ACTIVITY_KEYS.reduce(
    (sum, key) => sum + Math.max(0, Number(counts[key]) || 0),
    0
  )
  if (total <= 0) {
    const share = 1 / ACTIVITY_KEYS.length
    return Object.fromEntries(ACTIVITY_KEYS.map((key) => [key, share]))
  }
  return Object.fromEntries(
    ACTIVITY_KEYS.map((key) => [
      key,
      Math.max(0, Number(counts[key]) || 0) / total
    ])
  )
}

const weights = computed(() => computeWeightsFromTripCounts(tripCounts.value))

const totalTrips = computed(() =>
  ACTIVITY_KEYS.reduce((sum, key) => sum + Math.max(0, Number(tripCounts.value[key]) || 0), 0)
)

function onSliderChange(key, event) {
  let value = parseInt(event.target.value, 10)
  if (!Number.isFinite(value)) value = TRIP_COUNT_DEFAULT
  tripCounts.value[key] = Math.min(TRIP_COUNT_MAX, Math.max(TRIP_COUNT_MIN, value))
}

function resetToDefault() {
  tripCounts.value = { ...defaultTripCounts }
}

function applyPreferences() {
  if (totalTrips.value <= 0) return
  emit('apply', { ...weights.value })
  showSuccessDialog.value = true
}

function closeSuccessDialog() {
  showSuccessDialog.value = false
}

function getWeights() {
  return { ...weights.value }
}

function getTripCounts() {
  return { ...tripCounts.value }
}

defineExpose({
  getWeights,
  getTripCounts,
  resetToDefault
})
</script>

<style scoped>
.activity-preference {
  padding: 16px;
  background: white;
}

.preference-header {
  margin-bottom: 16px;
}

.preference-header h3 {
  margin: 0;
  font-size: 15px;
  color: #333;
}

.sliders {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.slider-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.slider-label {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.activity-name {
  font-size: 15px;
  color: #333;
  flex-shrink: 0;
}

.weight-value {
  font-size: 15px;
  font-weight: 600;
  color: #666;
  text-align: right;
}

.slider {
  width: 100%;
  height: 6px;
  border-radius: 3px;
  appearance: none;
  background: #e0e0e0;
  outline: none;
  cursor: pointer;
}

.slider::-webkit-slider-thumb {
  appearance: none;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #409eff;
  cursor: pointer;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
}

.slider::-moz-range-thumb {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #409eff;
  cursor: pointer;
  border: none;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
}

.preference-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.reset-btn,
.apply-btn {
  width: 100%;
  height: 36px;
  padding: 0 16px;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
  box-sizing: border-box;
  transition: background 0.2s;
}

.reset-btn {
  background: #e9ecef;
  color: #495057;
}

.reset-btn:hover {
  background: #dee2e6;
}

.apply-btn {
  margin-top: 0.2cm;
  background: #3498db;
  color: white;
}

.apply-btn:hover:not(:disabled) {
  background: #2980b9;
}

.apply-btn:disabled {
  background: #bdc3c7;
  cursor: not-allowed;
}

.success-dialog-overlay {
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

.success-dialog {
  background: white;
  padding: 24px 32px;
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  text-align: center;
  min-width: 240px;
}

.success-icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 12px;
  background: #67c23a;
  color: white;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24px;
  font-weight: bold;
}

.success-message {
  margin: 0 0 16px 0;
  font-size: 16px;
  color: #333;
}

.dialog-confirm-btn {
  padding: 8px 32px;
  background: #409eff;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  font-size: 15px;
}

.dialog-confirm-btn:hover {
  background: #66b1ff;
}
</style>
