<script setup>
import { inject, ref } from 'vue'
import { fetchGeocodeResults } from '../composables/geocodeSearch.js'

const emit = defineEmits([
  'pan-to-location',
  'enable-map-pick',
  'disable-map-pick',
  'home-changed'
])

const t = inject('t', (key, params) => key)
const selectedCity = inject('selectedCity', ref('南京'))
const schedule = inject('dailyActivitySchedule', null)

if (!schedule) {
  throw new Error('ResidenceLocationPanel requires dailyActivitySchedule')
}

const {
  homeLocation,
  isHomeMapPickActive,
  startHomeMapPick,
  selectHomeLocation,
  clearHomeLocation,
  cancelMapPick
} = schedule

async function searchHomeLocation() {
  if (homeLocation.value.locationMethod === 'map' || isHomeMapPickActive.value) return
  const q = String(homeLocation.value.searchQuery || '').trim()
  if (!q) {
    homeLocation.value.searchError = t('enterAddress')
    return
  }
  homeLocation.value.searching = true
  homeLocation.value.searchError = ''
  homeLocation.value.searchResults = []
  try {
    const city = selectedCity.value || '南京'
    const { success, results, message } = await fetchGeocodeResults(q, city)
    if (!success) {
      homeLocation.value.searchError = message || t('searchFailed', { msg: '' })
      return
    }
    if (results.length > 0) {
      homeLocation.value.searchResults = results.map((item) => ({
        display_name: item.display_name,
        display_name_en: item.display_name_en,
        lat: item.lat,
        lng: item.lng,
        source: item.source
      }))
    } else {
      homeLocation.value.searchError = message || t('addressNotFound')
    }
  } catch (e) {
    homeLocation.value.searchError = t('searchFailed', {
      msg: e.message || t('backendNotRunning')
    })
  } finally {
    homeLocation.value.searching = false
  }
}

function onSelectHome(item) {
  const loc = selectHomeLocation(item)
  if (loc) {
    emit('pan-to-location', { lat: loc.lat, lng: loc.lng, zoom: 14 })
    emit('home-changed')
  }
}

function onStartHomeMapPick() {
  const token = startHomeMapPick()
  if (token != null) {
    emit('enable-map-pick', { hint: t('mapPickResidenceLocation') })
  } else if (!isHomeMapPickActive.value) {
    emit('disable-map-pick')
  }
}

function onClearHome() {
  const wasPicking = isHomeMapPickActive.value
  clearHomeLocation()
  if (wasPicking) emit('disable-map-pick')
  emit('home-changed')
}

function onCancelMapPick() {
  cancelMapPick()
  emit('disable-map-pick')
}

defineExpose({ cancelMapPick: onCancelMapPick })
</script>

<template>
  <div class="residence-location-panel sub-section">
    <div class="dar-section-head">
      <h3>{{ t('selectResidenceLocation') }}</h3>
      <button
        v-if="homeLocation.lat != null"
        type="button"
        class="pa-remove-btn"
        @click="onClearHome"
      >
        {{ t('clear') }}
      </button>
    </div>

    <div class="dar-activity-card residence-location-card">
      <div class="travel-recommend-row">
        <label class="travel-recommend-label">{{ t('searchLocation') }}</label>
        <div v-if="homeLocation.locationMethod !== 'map'" class="dar-location-search">
          <div class="pa-search-row">
            <input
              :value="homeLocation.selectedPlace && homeLocation.searchQuery === homeLocation.selectedPlace.display_name ? t.place(homeLocation.searchQuery, homeLocation.selectedPlace.display_name_en) : homeLocation.searchQuery"
                @input="homeLocation.selectedPlace = null; homeLocation.searchQuery = $event.target.value"
              type="text"
              class="pa-search-input"
              :placeholder="t('locationSearchPlaceholder')"
              :disabled="isHomeMapPickActive"
              @keyup.enter="searchHomeLocation"
            />
          </div>
          <div class="dar-search-actions">
            <button
              type="button"
              class="pa-search-btn"
              :disabled="homeLocation.searching || isHomeMapPickActive"
              @click="searchHomeLocation"
            >
              {{ homeLocation.searching ? '...' : t('search') }}
            </button>
            <button
              type="button"
              class="pa-pick-btn"
              :class="{ active: isHomeMapPickActive }"
              :disabled="homeLocation.locationMethod === 'search'"
              @click="onStartHomeMapPick"
            >
              {{ t('mapPick') }}
            </button>
          </div>
        </div>
        <div v-else class="dar-location-search">
          <span class="dar-map-locked-text">{{ t('residenceMapLocked') }}</span>
        </div>
        <p v-if="homeLocation.searchError" class="search-error">{{ t.text(homeLocation.searchError) }}</p>
        <div
          v-if="homeLocation.searchResults.length && homeLocation.locationMethod !== 'map'"
          class="pa-search-results"
        >
          <button
            v-for="item in homeLocation.searchResults"
            :key="item.display_name"
            type="button"
            class="dar-search-result-item"
            @click="onSelectHome(item)"
          >
            <span class="dar-search-result-text">{{ t.place(item.display_name, item.display_name_en) }}</span>
            <span
              v-if="item.source === 'tianditu' || item.source === 'tianditu_suggest' || item.source === 'amap' || item.source === 'amap_tips'"
              class="dar-search-badge dar-search-badge-tdt"
            >{{ t('geocodeSourceTianditu') }}</span>
            <span v-else class="dar-search-badge dar-search-badge-local">{{ t('geocodeSourceLocal') }}</span>
          </button>
        </div>
        <p v-if="homeLocation.lat != null" class="dar-selected-coords">
          <span
            v-if="homeLocation.locationMethod === 'map'"
            class="dar-search-badge dar-search-badge-local"
          >{{ t('selectedViaMap') }}</span>
          <span
            v-else-if="homeLocation.locationMethod === 'search'"
            class="dar-search-badge dar-search-badge-tdt"
          >{{ t('selectedViaSearch') }}</span>
          {{ t.place(homeLocation.searchQuery, homeLocation.selectedPlace?.display_name_en) || `${homeLocation.lat.toFixed(4)}, ${homeLocation.lng.toFixed(4)}` }}
        </p>
      </div>
    </div>
  </div>
</template>

<style scoped lang="less" src="@/assets/css/AccessibilityAnalysis.less"></style>
