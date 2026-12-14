const EARTH_R = 6371000

function toRad(deg) {
  return (deg * Math.PI) / 180
}

function toDeg(rad) {
  return (rad * 180) / Math.PI
}

export function bearingDeg(lat1, lng1, lat2, lng2) {
  const φ1 = toRad(lat1)
  const φ2 = toRad(lat2)
  const Δλ = toRad(lng2 - lng1)
  const y = Math.sin(Δλ) * Math.cos(φ2)
  const x = Math.cos(φ1) * Math.sin(φ2) - Math.sin(φ1) * Math.cos(φ2) * Math.cos(Δλ)
  return (toDeg(Math.atan2(y, x)) + 360) % 360
}

export function movePoint(lat, lng, bearing, distM) {
  const brng = toRad(bearing)
  const φ1 = toRad(lat)
  const λ1 = toRad(lng)
  const δ = distM / EARTH_R
  const φ2 = Math.asin(
    Math.sin(φ1) * Math.cos(δ) + Math.cos(φ1) * Math.sin(δ) * Math.cos(brng)
  )
  const λ2 =
    λ1 +
    Math.atan2(
      Math.sin(brng) * Math.sin(δ) * Math.cos(φ1),
      Math.cos(δ) - Math.sin(φ1) * Math.sin(φ2)
    )
  return [toDeg(φ2), toDeg(λ2)]
}

function segmentLengthM(a, b) {
  const φ1 = toRad(a[0])
  const φ2 = toRad(b[0])
  const Δφ = toRad(b[0] - a[0])
  const Δλ = toRad(b[1] - a[1])
  const h =
    Math.sin(Δφ / 2) ** 2 +
    Math.cos(φ1) * Math.cos(φ2) * Math.sin(Δλ / 2) ** 2
  return 2 * EARTH_R * Math.asin(Math.min(1, Math.sqrt(h)))
}

export function polylineLengthM(coords) {
  let len = 0
  for (let i = 1; i < coords.length; i++) {
    len += segmentLengthM(coords[i - 1], coords[i])
  }
  return len
}

function pointToSegmentDistM(point, segStart, segEnd) {
  const lat = point[0]
  const lng = point[1]
  const lat1 = segStart[0]
  const lng1 = segStart[1]
  const lat2 = segEnd[0]
  const lng2 = segEnd[1]
  const dx = lat2 - lat1
  const dy = lng2 - lng1
  if (Math.abs(dx) < 1e-12 && Math.abs(dy) < 1e-12) {
    return segmentLengthM(point, segStart)
  }
  let t = ((lat - lat1) * dx + (lng - lng1) * dy) / (dx * dx + dy * dy)
  t = Math.max(0, Math.min(1, t))
  const proj = [lat1 + t * dx, lng1 + t * dy]
  return segmentLengthM(point, proj)
}

function pointToPolylineDistM(point, coords) {
  if (!coords || coords.length < 2) return Infinity
  let min = Infinity
  for (let i = 1; i < coords.length; i++) {
    min = Math.min(min, pointToSegmentDistM(point, coords[i - 1], coords[i]))
  }
  return min
}

export function polylinesOverlap(coordsA, coordsB, thresholdM = 15, minRatio = 0.35) {
  if (!coordsA?.length || !coordsB?.length || coordsA.length < 2 || coordsB.length < 2) {
    return false
  }
  const shorter = coordsA.length <= coordsB.length ? coordsA : coordsB
  const longer = shorter === coordsA ? coordsB : coordsA
  const step = Math.max(1, Math.floor(shorter.length / 24))
  let close = 0
  let samples = 0
  for (let i = 0; i < shorter.length; i += step) {
    samples++
    if (pointToPolylineDistM(shorter[i], longer) <= thresholdM) close++
  }
  return samples > 0 && close / samples >= minRatio
}

export function offsetPolyline(coords, offsetM) {
  if (!coords || coords.length < 2 || !offsetM) return coords
  return coords.map((pt, i) => {
    let brng
    if (i < coords.length - 1) {
      brng = bearingDeg(pt[0], pt[1], coords[i + 1][0], coords[i + 1][1])
    } else {
      brng = bearingDeg(coords[i - 1][0], coords[i - 1][1], pt[0], pt[1])
    }
    return movePoint(pt[0], pt[1], brng + 90, offsetM)
  })
}

export function metersPerPixel(lat, zoom) {
  return (156543.03392 * Math.cos((lat * Math.PI) / 180)) / 2 ** zoom
}

/** 按当前地图比例尺计算箭头地理间隔（米），缩放越大间隔越小 */
export function recommendArrowSpacingM(lat, zoom) {
  if (zoom < 10) return Infinity

  const tiers = [
    { maxZoom: 11, screenPx: 150 },
    { maxZoom: 13, screenPx: 105 },
    { maxZoom: 15, screenPx: 78 },
    { maxZoom: 17, screenPx: 58 },
    { maxZoom: 99, screenPx: 44 }
  ]
  let screenPx = tiers[tiers.length - 1].screenPx
  for (const tier of tiers) {
    screenPx = tier.screenPx
    if (zoom <= tier.maxZoom) break
  }

  const spacingM = metersPerPixel(lat, zoom) * screenPx
  return Math.max(20, Math.min(2500, spacingM))
}

export function sampleDirectionMarkersByPixelPoints(points, spacingPx = 72) {
  if (!points || points.length < 2) return []

  const pixelDist = (a, b) => Math.hypot(b.x - a.x, b.y - a.y)
  const screenBearingDeg = (from, to) => {
    const dx = to.x - from.x
    const dy = to.y - from.y
    return (Math.atan2(dy, dx) * 180) / Math.PI + 180
  }

  let totalPx = 0
  for (let i = 1; i < points.length; i++) {
    totalPx += pixelDist(points[i - 1], points[i])
  }
  if (totalPx < 1) return []

  const markers = []
  const addMarker = (x, y, bearing) => {
    markers.push({ x, y, bearing })
  }

  if (totalPx <= spacingPx * 1.5) {
    const mid = Math.floor(points.length / 2)
    const next = Math.min(mid + 1, points.length - 1)
    addMarker(
      points[mid].x,
      points[mid].y,
      screenBearingDeg(points[mid], points[next])
    )
    return markers
  }

  let acc = 0
  let target = spacingPx * 0.6
  for (let i = 1; i < points.length; i++) {
    const segLen = pixelDist(points[i - 1], points[i])
    const brng = screenBearingDeg(points[i - 1], points[i])
    while (acc + segLen >= target) {
      const t = (target - acc) / segLen
      const x = points[i - 1].x + t * (points[i].x - points[i - 1].x)
      const y = points[i - 1].y + t * (points[i].y - points[i - 1].y)
      addMarker(x, y, brng)
      target += spacingPx
    }
    acc += segLen
  }
  return markers
}

export function sampleDirectionMarkers(coords, spacingM) {
  if (!coords || coords.length < 2 || !Number.isFinite(spacingM) || spacingM <= 0) return []
  const totalLen = polylineLengthM(coords)
  if (totalLen < 1) return []

  const markers = []
  const addMarker = (lat, lng, brng) => {
    markers.push({ lat, lng, bearing: brng })
  }

  if (totalLen <= spacingM * 1.5) {
    const mid = Math.floor(coords.length / 2)
    const next = Math.min(mid + 1, coords.length - 1)
    addMarker(
      coords[mid][0],
      coords[mid][1],
      bearingDeg(coords[mid][0], coords[mid][1], coords[next][0], coords[next][1])
    )
    return markers
  }

  let acc = 0
  let target = spacingM * 0.6
  for (let i = 1; i < coords.length; i++) {
    const segLen = segmentLengthM(coords[i - 1], coords[i])
    const brng = bearingDeg(coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1])
    while (acc + segLen >= target) {
      const t = (target - acc) / segLen
      const lat = coords[i - 1][0] + t * (coords[i][0] - coords[i - 1][0])
      const lng = coords[i - 1][1] + t * (coords[i][1] - coords[i - 1][1])
      addMarker(lat, lng, brng)
      target += spacingM
    }
    acc += segLen
  }
  return markers
}

const OFFSET_SPACING_M = 6

export function computeRouteSpreadOffsets(routes, spacingM = OFFSET_SPACING_M) {
  const offsets = new Map()
  if (!routes?.length) return offsets

  routes.forEach((r) => {
    if (r.id != null) offsets.set(r.id, 0)
  })

  const groups = []
  const assigned = new Set()

  for (let i = 0; i < routes.length; i++) {
    if (assigned.has(i)) continue
    const cluster = [i]
    assigned.add(i)
    let changed = true
    while (changed) {
      changed = false
      for (let j = 0; j < routes.length; j++) {
        if (assigned.has(j)) continue
        const overlapsCluster = cluster.some((idx) =>
          polylinesOverlap(routes[idx].coords, routes[j].coords)
        )
        if (overlapsCluster) {
          cluster.push(j)
          assigned.add(j)
          changed = true
        }
      }
    }
    if (cluster.length > 1) groups.push(cluster)
  }

  groups.forEach((cluster) => {
    const sorted = cluster
      .map((idx) => ({ idx, route: routes[idx] }))
      .sort(
        (a, b) =>
          (a.route.leg_index ?? 0) - (b.route.leg_index ?? 0) ||
          (a.route.part_index ?? 0) - (b.route.part_index ?? 0)
      )
    const n = sorted.length
    sorted.forEach(({ idx, route }, slot) => {
      const offsetM = (slot - (n - 1) / 2) * spacingM
      if (route.id != null) offsets.set(route.id, offsetM)
    })
  })

  return offsets
}
