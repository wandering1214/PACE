<script>
export { APP_MESSAGES } from '../i18n.js'
</script>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { APP_MESSAGES } from '../i18n.js'

const props = defineProps({
  locale: {
    type: String,
    default: 'zh'
  }
})

const emit = defineEmits([
  'update:locale',
  'toggle-sidebar',
  'set-platform-mode',
  'refresh-map'
])

const langOpen = ref(false)
const menuOpen = ref(false)
const isFullscreen = ref(false)

const t = (key) => APP_MESSAGES[props.locale]?.[key] ?? key

const langLabel = computed(() => (props.locale === 'zh' ? '中文' : 'EN'))

function setLocale(next) {
  langOpen.value = false
  emit('update:locale', next)
}

function toggleLangDropdown() {
  langOpen.value = !langOpen.value
  if (langOpen.value) menuOpen.value = false
}

function toggleMenu() {
  menuOpen.value = !menuOpen.value
  if (menuOpen.value) langOpen.value = false
}

function closeDropdowns() {
  langOpen.value = false
  menuOpen.value = false
}

function onMenuAction(action) {
  closeDropdowns()
  if (action === 'personal' || action === 'government') {
    emit('set-platform-mode', action)
  } else if (action === 'refresh') {
    emit('refresh-map')
  } else if (action === 'toggle-panel') {
    emit('toggle-sidebar')
  }
}

function syncFullscreenState() {
  isFullscreen.value = !!document.fullscreenElement
}

async function toggleFullscreen() {
  closeDropdowns()
  try {
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen()
    } else {
      await document.exitFullscreen()
    }
  } catch (e) {
    console.warn('[Buttons] 全屏切换失败:', e)
  }
}

function onDocumentClick(e) {
  if (!e.target.closest?.('.top-navbar')) {
    closeDropdowns()
  }
}

onMounted(() => {
  document.addEventListener('fullscreenchange', syncFullscreenState)
  document.addEventListener('click', onDocumentClick)
})

onUnmounted(() => {
  document.removeEventListener('fullscreenchange', syncFullscreenState)
  document.removeEventListener('click', onDocumentClick)
})
</script>

<template>
  <header class="top-navbar" @click.stop>
    <div class="navbar-brand">
      <svg class="navbar-logo" viewBox="0 0 64 64" aria-hidden="true">
        <defs>
          <linearGradient id="navPathGrad" x1="8" y1="52" x2="56" y2="12" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="#22c55e" />
            <stop offset="50%" stop-color="#eab308" />
            <stop offset="100%" stop-color="#ef4444" />
          </linearGradient>
        </defs>
        <rect width="64" height="64" rx="12" fill="#1a1a1a" />
        <path
          d="M10 48 C22 46, 28 34, 36 26 C42 20, 48 16, 54 12"
          fill="none"
          stroke="url(#navPathGrad)"
          stroke-width="3.2"
          stroke-linecap="round"
        />
        <circle cx="12" cy="48" r="6.5" fill="#22c55e" stroke="#fff" stroke-width="2" />
        <circle cx="34" cy="28" r="6.5" fill="#eab308" stroke="#fff" stroke-width="2" />
        <circle cx="52" cy="14" r="7" fill="#ef4444" stroke="#fff" stroke-width="2" />
        <g fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="44" cy="36" r="2.2" fill="#fff" stroke="none" />
          <path d="M44 39.5 L44 46" />
          <path d="M44 41.5 L40 44.5" />
          <path d="M44 41.5 L48.5 44" />
          <path d="M44 46 L40.5 52" />
          <path d="M44 46 L48 52" />
        </g>
      </svg>
      <span class="navbar-title">{{ t('appTitle') }}</span>
    </div>

    <div class="navbar-actions">
      <div class="nav-action lang-switch">
        <button
          type="button"
          class="nav-btn lang-btn"
          :title="t('language')"
          @click.stop="toggleLangDropdown"
        >
          <span class="lang-label">{{ langLabel }}</span>
          <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.5" />
            <path d="M3 12h18M12 3c2.5 3 2.5 15 0 18M12 3c-2.5 3-2.5 15 0 18" fill="none" stroke="currentColor" stroke-width="1.5" />
          </svg>
        </button>
        <ul v-if="langOpen" class="dropdown-menu lang-menu">
          <li>
            <button type="button" :class="{ active: locale === 'zh' }" @click="setLocale('zh')">
              {{ t('chinese') }}
            </button>
          </li>
          <li>
            <button type="button" :class="{ active: locale === 'en' }" @click="setLocale('en')">
              {{ t('english') }}
            </button>
          </li>
        </ul>
      </div>

      <button
        type="button"
        class="nav-btn refresh-btn"
        :title="t('refreshMap')"
        @click="onMenuAction('refresh')"
      >
        <svg class="nav-icon refresh-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M4 4v6h6M20 20v-6h-6M5 19a9 9 0 0 0 14-7M19 5a9 9 0 0 0-14 7"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <span class="refresh-label">{{ t('refresh') }}</span>
      </button>

      <div class="nav-action menu-switch">
        <button
          type="button"
          class="nav-btn"
          :title="t('menu')"
          @click.stop="toggleMenu"
        >
          <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
          </svg>
        </button>
        <ul v-if="menuOpen" class="dropdown-menu menu-panel">
          <li>
            <button type="button" @click="onMenuAction('personal')">{{ t('personalService') }}</button>
          </li>
          <li>
            <button type="button" @click="onMenuAction('government')">{{ t('governmentPlanning') }}</button>
          </li>
          <li class="divider" />
          <li>
            <button type="button" @click="onMenuAction('toggle-panel')">{{ t('togglePanel') }}</button>
          </li>
        </ul>
      </div>

      <button
        type="button"
        class="nav-btn"
        :title="isFullscreen ? t('exitFullscreen') : t('fullscreen')"
        @click="toggleFullscreen"
      >
        <svg v-if="!isFullscreen" class="nav-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M8 4H4v4M16 4h4v4M8 20H4v-4M16 20h4v-4"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <svg v-else class="nav-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M9 9H5V5M15 9h4V5M9 15H5v4M15 15h4v4"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      </button>
    </div>
  </header>
</template>

<style scoped>
.top-navbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 64px;
  padding: 0 24px;
  background: #f0f2f5;
  color: #333;
  flex-shrink: 0;
  position: relative;
  z-index: 1200;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.08);
}

.navbar-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.navbar-logo {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 6px;
  display: block;
}

.navbar-title {
  font-size: 18px;
  font-weight: 600;
  letter-spacing: 0.02em;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.navbar-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.nav-action {
  position: relative;
}

.nav-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-width: 44px;
  height: 40px;
  padding: 0 10px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: #333;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.nav-btn:hover {
  background: rgba(0, 0, 0, 0.06);
}

.lang-btn {
  padding: 0 12px;
}

.lang-label {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.refresh-btn {
  padding: 0 12px;
}

.refresh-label {
  font-size: 15px;
  font-weight: 500;
}

.refresh-icon {
  flex-shrink: 0;
}

.nav-icon {
  width: 20px;
  height: 20px;
}

.dropdown-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  min-width: 180px;
  margin: 0;
  padding: 6px 0;
  list-style: none;
  background: #fff;
  color: #333;
  border-radius: 6px;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.18);
  z-index: 1300;
}

.dropdown-menu button {
  display: block;
  width: 100%;
  padding: 10px 16px;
  border: none;
  background: transparent;
  color: #333;
  font-size: 15px;
  text-align: left;
  cursor: pointer;
}

.dropdown-menu button:hover,
.dropdown-menu button.active {
  background: #f0f4f8;
  color: #1a73e8;
}

.dropdown-menu .divider {
  height: 1px;
  margin: 4px 0;
  padding: 0;
  background: #e8eaed;
  pointer-events: none;
}
</style>
