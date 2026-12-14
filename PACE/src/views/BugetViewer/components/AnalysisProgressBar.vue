<script setup>
import { computed, inject } from 'vue'

const t = inject('t', (key) => key)

const props = defineProps({
  progress: {
    type: Number,
    default: 0
  },
  status: {
    type: String,
    default: ''
  },
  indeterminate: {
    type: Boolean,
    default: false
  }
})

const clampedProgress = computed(() => {
  const n = Number(props.progress)
  if (!Number.isFinite(n)) return 0
  return Math.max(0, Math.min(100, n))
})

const fillWidth = computed(() => {
  if (props.indeterminate) return null
  return `${Math.max(2, clampedProgress.value)}%`
})

const percentLabel = computed(() => {
  if (props.indeterminate) return t('calculating')
  return `${clampedProgress.value}%`
})
</script>

<template>
  <div class="analysis-progress">
    <div class="analysis-progress-bar">
      <div
        class="analysis-progress-fill"
        :class="{ 'is-indeterminate': indeterminate }"
        :style="fillWidth ? { width: fillWidth } : undefined"
      ></div>
    </div>
    <div class="analysis-progress-meta">
      <span class="analysis-progress-percent">{{ percentLabel }}</span>
      <span v-if="status" class="analysis-progress-status">{{ t.text(status) }}</span>
    </div>
  </div>
</template>
