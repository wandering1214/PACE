import assert from 'node:assert/strict'
import test from 'node:test'
import { ref } from 'vue'
import { VectorTile } from '@mapbox/vector-tile'
import { fromVectorTileJs } from '@maplibre/vt-pbf'
import { PbfReader } from 'pbf'
import { localizeLabelTile } from '../src/views/BugetViewer/composables/englishLabelTile.js'
import { APP_MESSAGES, createTranslator } from '../src/views/BugetViewer/i18n.js'
import { createDailyActivitySchedule } from '../src/views/BugetViewer/composables/dailyActivitySchedule.js'

test('English covers every interface message, including language options', () => {
  assert.deepEqual(Object.keys(APP_MESSAGES.zh).sort(), Object.keys(APP_MESSAGES.en).sort())
  for (const [key, value] of Object.entries(APP_MESSAGES.en)) {
    assert.doesNotMatch(value, /\p{Script=Han}/u, key)
  }
})

test('existing schedule and network results follow the locale without changing their data', () => {
  const locale = ref('zh')
  const t = createTranslator(locale)
  const schedule = createDailyActivitySchedule(t)
  const reason = '在可用时间内无法沿所选路网从起点到达终点'
  const gap = '活动空间 1：活动2 → 活动3'
  const row = { name: '' }
  const fields = { gap: 150, commute: 63, stay: 20, slack: 67 }
  assert.equal(t.place(gap), gap)
  locale.value = 'en'
  assert.equal(t.place(gap), 'Activity space 1: Activity 2 → Activity 3')
  assert.equal(t('gapBreakdown', fields), 'Gap 150 min | Commute 63 min | Stay 20 min | Flexible time 67 min')
  assert.equal(t('countPlaces', { type: t('poiSupermarket'), count: 4526 }), 'Supermarkets: 4526')
  assert.equal(t.text(reason), 'The destination cannot be reached from the origin on the selected network within the available time.')
  assert.equal(t.place('07:00-08:00 活动1'), '07:00-08:00 Activity 1')
  assert.equal(schedule.getActivityName(row, 0), '活动1')
  assert.equal(schedule.getActivityDisplayName(row, 0), 'Activity 1')
  assert.equal(t.text('地铁 + 步行'), t.mode('metro') + ' + ' + t.mode('foot'))
  locale.value = 'zh'
  assert.equal(t.text(reason), reason)
  assert.equal(t.place(gap), gap)
  assert.equal(t.mode('metro'), '地铁')
})

test('place names prefer supplied English and can switch back to the original', () => {
  const locale = ref('en')
  const t = createTranslator(locale)
  assert.equal(t.place('南京南站', 'Nanjing South Railway Station'), 'Nanjing South Railway Station')
  assert.equal(t.place('六合区'), 'Luhe District')
  assert.doesNotMatch(t.place('新街口'), /\p{Script=Han}/u)
  locale.value = 'zh'
  assert.equal(t.place('南京南站', 'Nanjing South Railway Station'), '南京南站')
})

test('English basemap preserves Chinese-only places, official names and their positions', () => {
  const places = [{ name: '新街口', script: 'Han' }, { name: '南京', 'name:en': 'Nanjing' }]
  const tile = { layers: { places: {
    name: 'places', version: 2, extent: 4096, length: places.length,
    feature: id => ({ id, properties: places[id], type: 1, loadGeometry: () => [[{ x: 10, y: 20 }]] })
  } } }
  const original = fromVectorTileJs(tile)
  const localized = localizeLabelTile(original.buffer.slice(original.byteOffset, original.byteOffset + original.byteLength), ['places'])
  const layer = new VectorTile(new PbfReader(new Uint8Array(localized))).layers.places
  assert.equal(layer.length, 2)
  assert.equal(layer.feature(0).properties['name:en'], 'Xinjiekou')
  assert.equal(layer.feature(1).properties['name:en'], 'Nanjing')
  const pt = layer.feature(0).loadGeometry()[0][0]
  assert.deepEqual([pt.x, pt.y], [10, 20])
})
