const GEOCODE_API = 'http://127.0.0.1:5000/api/geocode'

export function isTiandituSearchSource(source) {
  return source === 'tianditu' || source === 'tianditu_suggest'
}

/** @deprecated 兼容旧引用 */
export const isAmapSearchSource = isTiandituSearchSource

export function geocodeSourceLabel(source) {
  return isTiandituSearchSource(source) ? '天地图' : '本地'
}

export function sortSearchResultsBySource(items) {
  return [...items].sort((a, b) => {
    const aTdt = isTiandituSearchSource(a.source)
    const bTdt = isTiandituSearchSource(b.source)
    if (aTdt !== bTdt) return aTdt ? -1 : 1
    if (a.source === 'tianditu' && b.source === 'tianditu_suggest') return -1
    if (a.source === 'tianditu_suggest' && b.source === 'tianditu') return 1
    return 0
  })
}

export function buildGeocodeQueryText(q, city = '南京') {
  const text = String(q || '').trim()
  const cityName = String(city || '南京').trim()
  if (!text) return ''
  return text.includes(cityName) ? text : `${cityName}${text}`
}

export function normalizeGeocodeResultItem(item) {
  const lng = parseFloat(item.lon ?? item.lng)
  const lat = parseFloat(item.lat)
  return {
    display_name: item.display_name,
    display_name_en: item.display_name_en || item.name_en,
    lat,
    lon: lng,
    lng,
    source: item.source || 'poi',
    category: item.category || '',
    poi_category: item.poi_category || '',
    poi_subtype: item.poi_subtype || '',
  }
}

/**
 * 地址搜索统一走后端（使用安装目录 .env 中的 TIANDITU_API_KEY），
 * 前后端共用同一把 Key，打包后无需再配前端 VITE Key。
 */
export async function fetchGeocodeResults(q, city = '南京') {
  const text = String(q || '').trim()
  const cityName = String(city || '南京').trim()
  if (!text) {
    return { success: false, results: [], message: '请输入地址' }
  }

  const query = buildGeocodeQueryText(text, cityName)

  let backendPayload
  try {
    const res = await fetch(
      `${GEOCODE_API}?q=${encodeURIComponent(query)}&city=${encodeURIComponent(cityName)}`
    )
    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      throw new Error(data.message || data.error || `请求失败 ${res.status}`)
    }
    backendPayload = await res.json().catch(() => ({}))
  } catch (err) {
    return {
      success: false,
      results: [],
      message: err.message || '搜索失败（请确认后端已启动）',
    }
  }

  if (backendPayload.success === false) {
    return {
      success: false,
      results: [],
      message: backendPayload.message || backendPayload.error || '搜索失败',
    }
  }

  const seen = new Set()
  const merged = []
  for (const item of sortSearchResultsBySource(
    (backendPayload.results || []).map(normalizeGeocodeResultItem)
  )) {
    if (!Number.isFinite(item.lat) || !Number.isFinite(item.lon)) continue
    const key = `${item.lat.toFixed(5)},${item.lon.toFixed(5)}`
    if (seen.has(key)) continue
    seen.add(key)
    merged.push(item)
  }

  const results = merged.slice(0, 15)
  return {
    success: true,
    results,
    message: results.length
      ? ''
      : (backendPayload.message || '未找到匹配地址（已尝试天地图 + 本地POI搜索）'),
  }
}
