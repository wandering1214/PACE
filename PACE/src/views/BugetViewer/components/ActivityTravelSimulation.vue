<script setup>
import { ref, watch, inject, computed } from 'vue'
import ResidenceLocationPanel from './ResidenceLocationPanel.vue'
import TravelRecommendation from './travel_recommendation.vue'

const dailyActivitySchedule = inject('dailyActivitySchedule', null)

const emit = defineEmits([
  'update-activity-travel-markers',
  'update-recommend-routes',
  'pan-to-location',
  'enable-map-pick',
  'disable-map-pick'
])

const residencePanelRef = ref(null)
const travelRecommendRef = ref(null)

const scheduleReady = computed(() => dailyActivitySchedule?.scheduleReady?.value ?? false)
const t = inject('t', (key) => key)

function syncPersonalActivityMarkers() {
  const points = []
  const home = dailyActivitySchedule?.homeLocation?.value
  if (home?.lat != null && home?.lng != null) {
    points.push({
      id: 'residence-home',
      lat: home.lat,
      lng: home.lng,
      label: t('selectResidenceLocation'),
      mode: 'foot'
    })
  }

  const recommendPoints = travelRecommendRef.value?.getRecommendMarkerPoints?.() ?? []
  points.push(...recommendPoints)

  if (scheduleReady.value) {
    const items = dailyActivitySchedule.sortedActivities?.value ?? []
    items.forEach(({ row, index }, i) => {
      if (row.lat == null || row.lng == null) return
      let mode = 'walk'
      if (i < items.length - 1) {
        mode = dailyActivitySchedule.getCommuteModeForPair(row.id, items[i + 1].row.id)
      } else if (i > 0) {
        mode = dailyActivitySchedule.getCommuteModeForPair(items[i - 1].row.id, row.id)
      }
      points.push({
        id: `schedule-${row.id}`,
        lat: row.lat,
        lng: row.lng,
        label: dailyActivitySchedule.getActivityName(row, index),
        mode: dailyActivitySchedule.travelModeToCarbonMode(mode)
      })
    })
  }
  emit('update-activity-travel-markers', points)
}

function onHomeChanged() {
  travelRecommendRef.value?.onHomeLocationChanged?.()
  syncPersonalActivityMarkers()
}

function onEnableMapPick(payload) {
  emit('enable-map-pick', payload)
}

function onDisableMapPick() {
  emit('disable-map-pick')
}

function resetOnMapRefresh() {
  travelRecommendRef.value?.resetRecommendState?.()
  emit('update-recommend-routes', [])
  emit('update-activity-travel-markers', [])
}

function cancelMapPick() {
  residencePanelRef.value?.cancelMapPick?.()
}

watch(
  () => [
    dailyActivitySchedule?.activitiesConfirmed?.value,
    dailyActivitySchedule?.sortedActivities?.value,
    dailyActivitySchedule?.commuteLegs?.value,
    dailyActivitySchedule?.homeLocation?.value?.lat,
    dailyActivitySchedule?.homeLocation?.value?.lng
  ],
  () => {
    syncPersonalActivityMarkers()
  },
  { deep: true, immediate: true }
)

defineExpose({
  resetOnMapRefresh,
  cancelMapPick,
  onHomeMapPicked: onHomeChanged
})
</script>

<template>
  <div class="activity-travel-simulation">
    <div class="section ats-residence-section">
      <ResidenceLocationPanel
        ref="residencePanelRef"
        @pan-to-location="emit('pan-to-location', $event)"
        @enable-map-pick="onEnableMapPick"
        @disable-map-pick="onDisableMapPick"
        @home-changed="onHomeChanged"
      />
    </div>

    <TravelRecommendation
      ref="travelRecommendRef"
      @update-recommend-routes="emit('update-recommend-routes', $event)"
      @pan-to-location="emit('pan-to-location', $event)"
      @request-marker-sync="syncPersonalActivityMarkers"
      @enable-map-pick="onEnableMapPick"
      @disable-map-pick="onDisableMapPick"
    />
  </div>
</template>

<style scoped lang="less" src="@/assets/css/AccessibilityAnalysis.less"></style>
