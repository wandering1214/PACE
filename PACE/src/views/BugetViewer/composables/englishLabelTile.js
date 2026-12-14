import { VectorTile } from '@mapbox/vector-tile'
import { fromVectorTileJs } from '@maplibre/vt-pbf'
import { PbfReader } from 'pbf'
import { romanizePlace } from '../resultText.js'

const han = /\p{Script=Han}/u

// This tile feeds only the label overlay. Keep original geometries, IDs and
// attributes in the layers used for labeling, including road shields.
export function localizeLabelTile(buffer, sourceLayers) {
  const tile = new VectorTile(new PbfReader(new Uint8Array(buffer)))
  const layers = {}
  let changed = false
  for (const key of sourceLayers) {
    const layer = tile.layers[key]
    if (!layer) continue
    const features = []
    for (let i = 0; i < layer.length; i++) {
      const feature = layer.feature(i)
      const p = feature.properties
      const names = [p['name:en'], p['name:zh-Latn'], p['name:latin'], p.name, p.name2, p.name3]
      const original = names.find(value => typeof value === 'string' && han.test(value))
      if (original) {
        const latin = names.find(value => typeof value === 'string' && /\p{Script=Latin}/u.test(value) && !han.test(value))
        const english = latin || romanizePlace(original)
        if (p['name:en'] !== english) {
          p['name:en'] = english
          changed = true
        }
      }
      if (typeof p.ref === 'string' && han.test(p.ref)) {
        p.ref = romanizePlace(p.ref)
        changed = true
      }
      features.push(feature)
    }
    layers[key] = { name: key, extent: layer.extent, version: layer.version,
      length: features.length, feature: i => features[i] }
  }
  if (!changed) return buffer
  const bytes = fromVectorTileJs({ layers })
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)
}
