import { createRouter, createWebHistory, createWebHashHistory } from 'vue-router'
import Map from '@/views/BugetViewer/index.vue'

// Electron 用 loadFile 打开时为 file://，HTML5 history 会白屏，需用 hash 路由
const history =
  typeof window !== 'undefined' && window.location.protocol === 'file:'
    ? createWebHashHistory()
    : createWebHistory(import.meta.env.BASE_URL)

const router = createRouter({
  history,
  routes: [
    {
      path: '/',
      redirect: '/mapview',
      component: Map
    },

    {
      path: '/mapview',
      component: Map,
    },
  ],
  // 路由行为配置项：每次切换路由回到页面顶部
  scrollBehavior() {
    return {
      top: 0,
    }
  },
})

export default router
