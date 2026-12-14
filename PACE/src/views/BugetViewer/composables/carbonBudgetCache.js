

const API_BASE = 'http://127.0.0.1:5000'

const cacheMeta = {
  city: null,
  lastCalculated: null
}

let ensureInFlight = null

export function getCarbonBudgetCacheMeta() {
  return { ...cacheMeta }
}

export function markCarbonBudgetCache(results, city) {
  if (!results?.icb_raster) return
  cacheMeta.city = city || cacheMeta.city
  cacheMeta.lastCalculated = results.last_calculated || cacheMeta.lastCalculated
}

export async function syncCarbonBudgetFromServer(carbonBudgetResults, carbonBudgetDistrict) {
  try {
    const res = await fetch(`${API_BASE}/api/get_carbon_budget_results`)
    const data = await res.json().catch(() => ({}))
    if (!data.success || !data.icb_raster) {
      return false
    }
    if (carbonBudgetResults) {
      carbonBudgetResults.value = data
    }
    if (carbonBudgetDistrict && !carbonBudgetDistrict.value) {
      carbonBudgetDistrict.value = '全部区域'
    }
    cacheMeta.lastCalculated = data.last_calculated || cacheMeta.lastCalculated
    return true
  } catch {
    return false
  }
}

/**
 * 确保当前城市碳预算栅格已在后端就绪（供出行推荐查询 ICB），不自动同步到地图显示。
 * 热力图仅在用户主动运行「出行碳预算分析」后展示。
 */
export async function ensureCarbonBudgetForTravel({
  city = '南京',
  carbonBudgetResults = null,
  maxWaitS = 45
} = {}) {
  const cityName = String(city || '南京').trim() || '南京'

  if (carbonBudgetResults?.value?.icb_raster) {
    cacheMeta.city = cityName
    cacheMeta.lastCalculated =
      carbonBudgetResults.value.last_calculated || cacheMeta.lastCalculated
    return true
  }

  if (ensureInFlight) {
    return ensureInFlight
  }

  ensureInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE}/api/ensure_carbon_budget_for_travel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ city: cityName, max_wait_s: maxWaitS })
      })
      const json = await res.json().catch(() => ({}))
      if (json.last_calculated) {
        cacheMeta.lastCalculated = json.last_calculated
      }
      cacheMeta.city = cityName
      return !!json.ready
    } catch {
      return false
    } finally {
      ensureInFlight = null
    }
  })()

  return ensureInFlight
}

export function invalidateCarbonBudgetCache(city = null) {
  if (city == null || cacheMeta.city === city) {
    cacheMeta.city = null
    cacheMeta.lastCalculated = null
  }
}
