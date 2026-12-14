/** 每日活动范围：想去的 POI 类型（与 daily_activity_range.POI_TYPE_DEFS 的 id 一致） */
export const POI_TYPE_GROUPS = [
  {
    key: 'shopping_dining',
    labelKey: 'poiGroupShoppingDining',
    options: [
      { id: 'shopping_mall', labelKey: 'poiShoppingMall' },
      { id: 'supermarket', labelKey: 'poiSupermarket' },
      { id: 'convenience', labelKey: 'poiConvenience' },
      { id: 'bookstore', labelKey: 'poiBookstore' },
      { id: 'fast_food', labelKey: 'poiFastFood' },
      { id: 'hotpot', labelKey: 'poiHotpot' },
      { id: 'chinese_cuisine', labelKey: 'poiChineseCuisine' },
      { id: 'bbq', labelKey: 'poiBbq' }
    ]
  },
  {
    key: 'life_services',
    labelKey: 'poiGroupLifeServices',
    options: [
      { id: 'hospital', labelKey: 'poiHospital' },
      { id: 'bank', labelKey: 'poiBank' },
      { id: 'pharmacy', labelKey: 'poiPharmacy' },
      { id: 'florist', labelKey: 'poiFlorist' },
      { id: 'hotel', labelKey: 'poiHotel' }
    ]
  },
  {
    key: 'recreation',
    labelKey: 'poiGroupRecreation',
    options: [
      { id: 'park', labelKey: 'poiPark' },
      { id: 'cinema', labelKey: 'poiCinema' },
      { id: 'amusement_park', labelKey: 'poiAmusementPark' },
      { id: 'bar', labelKey: 'poiBar' }
    ]
  }
]

/** 各 POI 子类默认活动时间（分钟），与 daily_activity_range.DEFAULT_POI_ACTIVITY_TIMES 保持一致 */
export const DEFAULT_POI_ACTIVITY_TIMES = {
  shopping_mall: 30,
  supermarket: 20,
  convenience: 10,
  bookstore: 10,
  fast_food: 20,
  hotpot: 10,
  chinese_cuisine: 20,
  bbq: 20,
  hospital: 60,
  bank: 15,
  pharmacy: 10,
  florist: 15,
  hotel: 30,
  park: 30,
  cinema: 120,
  amusement_park: 60,
  bar: 30
}

export const ALL_POI_TYPE_IDS = POI_TYPE_GROUPS.flatMap((g) => g.options.map((o) => o.id))

export function getDefaultPoiActivityTime(typeId) {
  return DEFAULT_POI_ACTIVITY_TIMES[typeId] ?? 5
}
