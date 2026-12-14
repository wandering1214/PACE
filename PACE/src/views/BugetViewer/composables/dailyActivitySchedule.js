import { ref, computed } from 'vue'

const FIRST_ACTIVITY_START = '07:00'
const FIRST_ACTIVITY_END = '08:00'
const ACTIVITY_GAP_MINUTES = 30
/** 今日固定活动安排最多活动数 */
export const MAX_FIXED_ACTIVITIES = 5
/** 居住地点地图选点标记（与活动 row.id 区分） */
export const HOME_MAP_PICK_ID = '__home__'

export const COMMUTE_MODE_OPTIONS = [
  { value: 'walk', label: '步行' },
  { value: 'bike', label: '骑行' },
  { value: 'metro', label: '地铁' },
  { value: 'bus', label: '公交' },
  { value: 'car', label: '驾车' }
]

function timeStringToMinutes(timeStr) {
  const [h, m] = String(timeStr || '00:00').split(':').map((v) => parseInt(v, 10) || 0)
  return h * 60 + m
}

function minutesToTimeString(minutes) {
  const total = Math.max(0, Math.min(Math.round(minutes), 23 * 60 + 59))
  const h = Math.floor(total / 60)
  const m = total % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

function createEmptyHomeLocation() {
  return {
    searchQuery: '',
    searchResults: [],
    searching: false,
    searchError: '',
    lat: null,
    lng: null,
    locationMethod: null
  }
}

export function createDailyActivitySchedule(t) {
  let activityRowId = 0
  const activities = ref([])
  const activitiesConfirmed = ref(false)
  /** @type {import('vue').Ref<Array<{ fromId: number, toId: number, mode: string }>>} */
  const commuteLegs = ref([])
  const activeMapPickRowId = ref(null)
  const confirmError = ref('')
  const pendingCommutePrompt = ref(null)
  const pendingConfirmQueue = ref([])
  /** @type {import('vue').Ref<Record<string, { carbonG: number|null, distanceKm: number|null, timeMin: number|null }>>} */
  const commuteLegCarbonByKey = ref({})
  const commuteCarbonLoading = ref(false)
  const commuteCarbonError = ref('')
  const homeLocation = ref(createEmptyHomeLocation())

  const homeLocationReady = computed(
    () => homeLocation.value.lat != null && homeLocation.value.lng != null
  )
  const isHomeMapPickActive = computed(
    () => activeMapPickRowId.value === HOME_MAP_PICK_ID
  )

  const sortedActivities = computed(() =>
    [...activities.value]
      .map((row, index) => ({
        row,
        index,
        start: timeStringToMinutes(row.startTime)
      }))
      .sort((a, b) => a.start - b.start)
  )

  function rowHasLocation(row) {
    return row.lat != null && row.lng != null
  }

  function rowHasRecommendIntent(row) {
    return rowHasLocation(row) || String(row.activityType || '').trim().length > 0
  }

  const scheduleReady = computed(() => {
    if (!activitiesConfirmed.value) return false
    const items = sortedActivities.value
    if (items.length < 2) return false
    return items.every(({ row }) => rowHasLocation(row))
  })

  /** 出行推荐：首活动有坐标作锚点，其余活动有坐标或活动类型关键词 */
  const travelRecommendReady = computed(() => {
    if (!activitiesConfirmed.value) return false
    const items = sortedActivities.value
    if (items.length < 2) return false
    if (!rowHasLocation(items[0].row)) return false
    return items.every(({ row }) => rowHasRecommendIntent(row))
  })

  const canConfirmActivities = computed(() => {
    if (activities.value.length === 0) return false
    const items = sortedActivities.value
    if (!items.length || !rowHasLocation(items[0].row)) return false
    return activities.value.every(
      (row) =>
        rowHasRecommendIntent(row) &&
        timeStringToMinutes(row.endTime) > timeStringToMinutes(row.startTime)
    )
  })

  function getActivityName(row, index) {
    return String(row.name || '').trim() || `活动${index + 1}`
  }

  function getActivityDisplayName(row, index) {
    return t.place(getActivityName(row, index))
  }

  function getCommuteModeLabel(mode) {
    return t.mode(mode || 'walk')
  }

  function findCommuteLeg(fromId, toId) {
    return commuteLegs.value.find((leg) => leg.fromId === fromId && leg.toId === toId) || null
  }

  function getCommuteModeForPair(fromId, toId) {
    return findCommuteLeg(fromId, toId)?.mode || 'walk'
  }

  function buildSortedCommuteModes() {
    const items = sortedActivities.value
    const modes = []
    for (let i = 0; i < items.length - 1; i += 1) {
      modes.push(getCommuteModeForPair(items[i].row.id, items[i + 1].row.id))
    }
    return modes
  }

  function getMissingCommuteLegs() {
    const items = sortedActivities.value
    const missing = []
    for (let i = 0; i < items.length - 1; i += 1) {
      const fromItem = items[i]
      const toItem = items[i + 1]
      if (!findCommuteLeg(fromItem.row.id, toItem.row.id)) {
        missing.push({ fromItem, toItem })
      }
    }
    return missing
  }

  const confirmedScheduleLines = computed(() => {
    if (!activitiesConfirmed.value) return []
    const items = sortedActivities.value
    const lines = []
    items.forEach(({ row, index }, i) => {
      lines.push({
        kind: 'activity',
        key: `activity-${row.id}`,
        time: `${row.startTime}-${row.endTime}`,
        name: getActivityDisplayName(row, index)
      })
      if (i < items.length - 1) {
        const toItem = items[i + 1]
        const mode = getCommuteModeForPair(row.id, toItem.row.id)
        lines.push({
          kind: 'commute',
          key: `commute-${row.id}-${toItem.row.id}`,
          fromName: getActivityDisplayName(row, index),
          toName: getActivityDisplayName(toItem.row, toItem.index),
          mode,
          modeLabel: getCommuteModeLabel(mode),
          carbonG: commuteLegCarbonByKey.value[`commute-${row.id}-${toItem.row.id}`]?.carbonG ?? null,
          distanceKm: commuteLegCarbonByKey.value[`commute-${row.id}-${toItem.row.id}`]?.distanceKm ?? null,
          timeMin: commuteLegCarbonByKey.value[`commute-${row.id}-${toItem.row.id}`]?.timeMin ?? null,
          gapMinutes: Math.max(
            0,
            timeStringToMinutes(toItem.row.startTime) - timeStringToMinutes(row.endTime)
          ),
        })
      }
    })
    return lines
  })

  const confirmedScheduleTotalCarbonG = computed(() => {
    let total = 0
    let hasValue = false
    for (const line of confirmedScheduleLines.value) {
      if (line.kind !== 'commute') continue
      const carbonG = line.carbonG
      if (carbonG == null || !Number.isFinite(Number(carbonG))) continue
      total += Number(carbonG)
      hasValue = true
    }
    return hasValue ? total : null
  })

  /** @deprecated 兼容旧引用，取首段出行方式 */
  const travelMode = computed(() => commuteLegs.value[0]?.mode || 'walk')

  function travelModeToCarbonMode(mode) {
    const map = {
      walk: 'foot',
      bike: 'bike',
      metro: 'subway',
      bus: 'bus',
      car: 'drive'
    }
    return map[mode] || 'foot'
  }

  function createActivity(previousRow = null) {
    let startTime = FIRST_ACTIVITY_START
    let endTime = FIRST_ACTIVITY_END
    if (previousRow) {
      startTime = minutesToTimeString(
        timeStringToMinutes(previousRow.endTime || FIRST_ACTIVITY_END) + ACTIVITY_GAP_MINUTES
      )
      endTime = minutesToTimeString(timeStringToMinutes(startTime) + 60)
    }
    return {
      id: ++activityRowId,
      name: '',
      activityType: '',
      searchQuery: '',
      searchResults: [],
      searching: false,
      searchError: '',
      lat: null,
      lng: null,
      locationMethod: null,
      startTime,
      endTime
    }
  }

  function buildLocatedSegments() {
    const segments = []
    let current = []
    for (const item of sortedActivities.value) {
      if (rowHasLocation(item.row)) {
        current.push(item)
      } else if (current.length >= 2) {
        segments.push(current)
        current = []
      } else {
        current = []
      }
    }
    if (current.length >= 2) segments.push(current)
    return segments
  }

  async function refreshCommuteLegCarbon(city = '南京') {
    if (!activitiesConfirmed.value) return
    commuteCarbonLoading.value = true
    commuteCarbonError.value = ''
    commuteLegCarbonByKey.value = {}
    const carbonMap = {}
    const warnings = []
    try {
      for (const segment of buildLocatedSegments()) {
        const stops = segment.map(({ row, index }, i) => ({
          lat: row.lat,
          lng: row.lng,
          label: getActivityName(row, index),
          mode: i === 0
            ? 'foot'
            : travelModeToCarbonMode(getCommuteModeForPair(segment[i - 1].row.id, row.id))
        }))
        const res = await fetch('http://127.0.0.1:5000/api/personal_activity_carbon', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ stops, city: city || '南京' })
        })
        const data = await res.json()
        if (!data.success) {
          warnings.push(data.message || '部分行程碳排放计算失败')
          continue
        }
        if (Array.isArray(data.warnings)) {
          warnings.push(...data.warnings)
        }
        if (!Array.isArray(data.legs)) continue
        data.legs.forEach((leg, legIdx) => {
          const fromRow = segment[legIdx]?.row
          const toRow = segment[legIdx + 1]?.row
          if (!fromRow || !toRow) return
          carbonMap[`commute-${fromRow.id}-${toRow.id}`] = {
            carbonG: leg.carbon_g == null ? null : Number(leg.carbon_g),
            distanceKm: leg.distance_km == null ? null : Number(leg.distance_km),
            timeMin: leg.time_min == null ? null : Number(leg.time_min),
          }
        })
      }
      commuteLegCarbonByKey.value = carbonMap
      if (warnings.length > 0) {
        commuteCarbonError.value = warnings[0]
      } else if (Object.keys(carbonMap).length === 0 && getMissingCommuteLegs().length === 0) {
        commuteCarbonError.value = 'commuteCarbonFailed'
      }
    } catch (err) {
      commuteLegCarbonByKey.value = {}
      commuteCarbonError.value = err?.message || 'commuteCarbonFailed'
    } finally {
      commuteCarbonLoading.value = false
    }
  }

  function resetConfirmation() {
    activitiesConfirmed.value = false
    confirmError.value = ''
    pendingConfirmQueue.value = []
    commuteLegCarbonByKey.value = {}
    commuteCarbonLoading.value = false
    commuteCarbonError.value = ''
  }

  function resetToInitialState() {
    activityRowId = 0
    activities.value = []
    activitiesConfirmed.value = false
    commuteLegs.value = []
    activeMapPickRowId.value = null
    confirmError.value = ''
    pendingCommutePrompt.value = null
    pendingConfirmQueue.value = []
    commuteLegCarbonByKey.value = {}
    commuteCarbonLoading.value = false
    commuteCarbonError.value = ''
    homeLocation.value = createEmptyHomeLocation()
  }

  function pushActivityWithLeg(fromRow, mode) {
    if (activities.value.length >= MAX_FIXED_ACTIVITIES) return null
    const newRow = createActivity(fromRow)
    activities.value.push(newRow)
    commuteLegs.value.push({
      fromId: fromRow.id,
      toId: newRow.id,
      mode: mode || 'walk'
    })
    resetConfirmation()
    return newRow
  }

  const canAddActivity = computed(() => activities.value.length < MAX_FIXED_ACTIVITIES)

  function requestAddActivity() {
    if (activities.value.length >= MAX_FIXED_ACTIVITIES) {
      return { added: false, needsPrompt: false, atLimit: true }
    }
    if (activities.value.length === 0) {
      activities.value.push(createActivity())
      resetConfirmation()
      return { added: true, needsPrompt: false }
    }
    const previous = activities.value[activities.value.length - 1]
    pendingCommutePrompt.value = {
      kind: 'add',
      fromRow: previous,
      nextIndex: activities.value.length + 1,
      selectedMode: 'walk'
    }
    return { added: false, needsPrompt: true }
  }

  function confirmPendingCommute() {
    const prompt = pendingCommutePrompt.value
    if (!prompt) return null

    const mode = prompt.selectedMode || 'walk'
    let newRow = null

    if (prompt.kind === 'add') {
      if (activities.value.length >= MAX_FIXED_ACTIVITIES) {
        pendingCommutePrompt.value = null
        return { added: false, atLimit: true }
      }
      newRow = pushActivityWithLeg(prompt.fromRow, mode)
    } else if (prompt.kind === 'confirm') {
      const { fromItem, toItem } = prompt
      commuteLegs.value.push({
        fromId: fromItem.row.id,
        toId: toItem.row.id,
        mode
      })
      if (pendingConfirmQueue.value.length > 0) {
        const next = pendingConfirmQueue.value.shift()
        pendingCommutePrompt.value = {
          kind: 'confirm',
          fromItem: next.fromItem,
          toItem: next.toItem,
          nextIndex: null,
          selectedMode: 'walk'
        }
        return { continued: true }
      }
      pendingCommutePrompt.value = null
      return finishConfirmActivities()
    }

    pendingCommutePrompt.value = null
    return { added: true, row: newRow }
  }

  function cancelPendingCommute() {
    pendingCommutePrompt.value = null
    pendingConfirmQueue.value = []
  }

  function removeActivity(id) {
    if (activeMapPickRowId.value === id) {
      activeMapPickRowId.value = null
    }
    commuteLegs.value = commuteLegs.value.filter(
      (leg) => leg.fromId !== id && leg.toId !== id
    )
    const idx = activities.value.findIndex((r) => r.id === id)
    if (idx >= 0) activities.value.splice(idx, 1)
    resetConfirmation()
  }

  function cancelMapPick() {
    activeMapPickRowId.value = null
  }

  function startMapPick(row) {
    if (row.locationMethod === 'search') return null
    if (activeMapPickRowId.value === row.id) {
      cancelMapPick()
      return null
    }
    activeMapPickRowId.value = row.id
    return row.id
  }

  function startHomeMapPick() {
    if (homeLocation.value.locationMethod === 'search') return null
    if (activeMapPickRowId.value === HOME_MAP_PICK_ID) {
      cancelMapPick()
      return null
    }
    activeMapPickRowId.value = HOME_MAP_PICK_ID
    return HOME_MAP_PICK_ID
  }

  function applyMapPick({ lat, lng }) {
    if (lat == null || lng == null) return null
    if (activeMapPickRowId.value === HOME_MAP_PICK_ID) {
      homeLocation.value.lat = lat
      homeLocation.value.lng = lng
      homeLocation.value.locationMethod = 'map'
      homeLocation.value.searchQuery = `${Number(lat).toFixed(4)}, ${Number(lng).toFixed(4)}`
      homeLocation.value.searchResults = []
      homeLocation.value.searchError = ''
      cancelMapPick()
      return { lat, lng, kind: 'home' }
    }
    const row = activities.value.find((r) => r.id === activeMapPickRowId.value)
    if (!row) return null
    row.lat = lat
    row.lng = lng
    row.locationMethod = 'map'
    row.searchQuery = `${Number(lat).toFixed(4)}, ${Number(lng).toFixed(4)}`
    row.searchResults = []
    row.searchError = ''
    cancelMapPick()
    resetConfirmation()
    return { lat, lng, row }
  }

  function selectLocation(row, item) {
    row.lat = item.lat
    row.lng = item.lng
    row.locationMethod = 'search'
    row.selectedPlace = item
    row.searchQuery = item.display_name
    row.searchResults = []
    row.searchError = ''
    if (activeMapPickRowId.value === row.id) cancelMapPick()
    resetConfirmation()
    return { lat: item.lat, lng: item.lng }
  }

  function selectHomeLocation(item) {
    homeLocation.value.lat = item.lat
    homeLocation.value.lng = item.lng
    homeLocation.value.locationMethod = 'search'
    homeLocation.value.selectedPlace = item
    homeLocation.value.searchQuery = item.display_name
    homeLocation.value.searchResults = []
    homeLocation.value.searchError = ''
    if (activeMapPickRowId.value === HOME_MAP_PICK_ID) cancelMapPick()
    return { lat: item.lat, lng: item.lng }
  }

  function clearHomeLocation() {
    if (activeMapPickRowId.value === HOME_MAP_PICK_ID) cancelMapPick()
    homeLocation.value = createEmptyHomeLocation()
  }

  function onActivityEndTimeChange(row) {
    const start = timeStringToMinutes(row.startTime)
    const end = timeStringToMinutes(row.endTime)
    if (end <= start) {
      row.endTime = minutesToTimeString(start + 60)
    }
    resetConfirmation()
  }

  function onActivityStartTimeChange(row) {
    onActivityEndTimeChange(row)
  }

  function buildActivityMarkersPayload() {
    return sortedActivities.value
      .filter(({ row }) => rowHasLocation(row))
      .map(({ row, index }) => ({
        lat: row.lat,
        lng: row.lng,
        name: getActivityName(row, index),
        start_time: timeStringToMinutes(row.startTime),
        end_time: timeStringToMinutes(row.endTime),
        type: 'activity'
      }))
  }

  function finishConfirmActivities() {
    activitiesConfirmed.value = true
    const markers = buildActivityMarkersPayload()
    const first = markers[0]
    return { success: true, markers, first }
  }

  function confirmActivities() {
    confirmError.value = ''
    cancelMapPick()

    if (activities.value.length === 0) {
      confirmError.value = 'addAtLeastOneActivity'
      return { success: false }
    }

    const items = sortedActivities.value
    if (!items.length || !rowHasLocation(items[0].row)) {
      confirmError.value = 'needLocationForFirstActivity'
      return { success: false }
    }

    const missingIntent = activities.value.find((a) => !rowHasRecommendIntent(a))
    if (missingIntent) {
      confirmError.value = 'needLocationOrTypeForActivities'
      return { success: false }
    }

    const invalidTime = activities.value.find(
      (a) => timeStringToMinutes(a.endTime) <= timeStringToMinutes(a.startTime)
    )
    if (invalidTime) {
      confirmError.value = 'invalidActivityTime'
      return { success: false }
    }

    const missingLegs = getMissingCommuteLegs()
    if (missingLegs.length > 0) {
      const [first, ...rest] = missingLegs
      pendingConfirmQueue.value = rest
      pendingCommutePrompt.value = {
        kind: 'confirm',
        fromItem: first.fromItem,
        toItem: first.toItem,
        nextIndex: null,
        selectedMode: 'walk'
      }
      return { success: false, needsCommutePrompt: true }
    }

    return finishConfirmActivities()
  }

  return {
    activities,
    activitiesConfirmed,
    commuteLegs,
    pendingCommutePrompt,
    travelMode,
    activeMapPickRowId,
    confirmError,
    sortedActivities,
    scheduleReady,
    travelRecommendReady,
    canConfirmActivities,
    confirmedScheduleLines,
    confirmedScheduleTotalCarbonG,
    commuteLegCarbonByKey,
    commuteCarbonLoading,
    commuteCarbonError,
    homeLocation,
    homeLocationReady,
    isHomeMapPickActive,
    COMMUTE_MODE_OPTIONS,
    MAX_FIXED_ACTIVITIES,
    HOME_MAP_PICK_ID,
    canAddActivity,
    getActivityName,
    getActivityDisplayName,
    getCommuteModeLabel,
    getCommuteModeForPair,
    buildSortedCommuteModes,
    travelModeToCarbonMode,
    timeStringToMinutes,
    minutesToTimeString,
    requestAddActivity,
    confirmPendingCommute,
    cancelPendingCommute,
    removeActivity,
    cancelMapPick,
    startMapPick,
    startHomeMapPick,
    applyMapPick,
    selectLocation,
    selectHomeLocation,
    clearHomeLocation,
    onActivityEndTimeChange,
    onActivityStartTimeChange,
    resetConfirmation,
    resetToInitialState,
    buildActivityMarkersPayload,
    confirmActivities,
    refreshCommuteLegCarbon
  }
}
