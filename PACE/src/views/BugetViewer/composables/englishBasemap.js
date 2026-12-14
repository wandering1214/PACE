import { localizeLabelTile } from './englishLabelTile.js'
import { addProtocol, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { maplibreGL } from '@maplibre/maplibre-gl-leaflet'
import 'maplibre-gl/dist/maplibre-gl.css'

// Use the same Positron cartography as the raster map. Raster labels are baked
// into the tiles, so English uses a separate, transparent layer of vector labels.
const styleUrl = 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json'
function hasLatinName(suffix) {
  return ['all', ['has', 'name' + suffix],
    ['==', ['coalesce', ['get', 'script' + suffix], 'Latin'], 'Latin']]
}

const englishName = ['coalesce', ['get', 'name:en'], ['get', 'name:zh-Latn'], ['get', 'name:latin'],
  ['case', hasLatinName(''), ['get', 'name'], hasLatinName('2'), ['get', 'name2'],
    hasLatinName('3'), ['get', 'name3'], '']]

function englishLabels(_previous, style) {
  const layers = style.layers.filter(layer => layer.type === 'symbol' && layer.layout?.['text-field'])
    .map(layer => {
      const field = layer.layout['text-field']
      if (!JSON.stringify(field).includes('name')) return layer
      return { ...layer, layout: { ...layer.layout, 'text-field': englishName } }
    })
  const sources = { ...style.sources }
  for (const [id, source] of Object.entries(sources)) {
    if (source.type !== 'vector' || !source.tiles) continue
    const used = [...new Set(layers.filter(layer => layer.source === id).map(layer => layer['source-layer']))]
    sources[id] = { ...source, tiles: source.tiles.map(url =>
      url.replace('https://', 'iatp-labels://') + '#' + encodeURIComponent(used.join(','))
    ) }
  }
  return { ...style, sources, layers }
}

// Supply English names for Chinese-only features before the renderer places labels.
addProtocol('iatp-labels', async ({ url }, controller) => {
  const [tileUrl, fragment] = url.replace('iatp-labels://', 'https://').split('#')
  const response = await fetch(tileUrl, { signal: controller.signal })
  if (!response.ok) throw new Error(`Basemap tile: HTTP ${response.status}`)
  const data = localizeLabelTile(await response.arrayBuffer(), decodeURIComponent(fragment).split(','))
  return { data, cacheControl: response.headers.get('cache-control'), expires: response.headers.get('expires') }
})
setWorkerUrl(workerUrl)

export function createEnglishLabels() {
  return maplibreGL({
    style: styleUrl,
    transformStyle: englishLabels,
    interactive: false,
    attributionControl: false,
    canvasContextAttributes: { alpha: true },
    pane: 'englishBasemapLabels'
  })
}
