import {createApp} from'vue'
import App from'./App.vue'
import router from './router'

import 'element-plus/dist/index.css'

import 'leaflet/dist/leaflet.css'

import * as L from 'leaflet'
import 'leaflet.pm'
import 'leaflet.pm/dist/leaflet.pm.css'
import 'leaflet.heat'

// ImageOverlay 在 zoomanim 与 removeLayer / 销毁地图并发时，可能出现 _map 已为 null 仍收到动画回调，
// 从而在 _animateZoom 内调用 getZoomScale 报错；对原型做防御性守卫（VideoOverlay / SVGOverlay 继承同一实现）。
;(function patchLeafletImageOverlayZoomGuards () {
  const proto = L.ImageOverlay && L.ImageOverlay.prototype
  if (!proto || proto.__zoomGuardPatched) return
  const _animateZoom = proto._animateZoom
  const _reset = proto._reset
  proto._animateZoom = function (e) {
    if (!this._map || !this._image) return
    return _animateZoom.call(this, e)
  }
  proto._reset = function () {
    if (!this._map || !this._image) return
    return _reset.call(this)
  }
  proto.__zoomGuardPatched = true
})()

const app=createApp(App)

app.L = L

app.use(router)
app.mount('#app')
