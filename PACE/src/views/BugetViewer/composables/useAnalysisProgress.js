import { ref, onUnmounted } from 'vue'

const DEFAULT_API_BASE = 'http://127.0.0.1:5000'

export function useAnalysisProgress(apiBase = DEFAULT_API_BASE) {
  const progress = ref(0)
  const status = ref('')
  const isRunning = ref(false)

  let intervalId = null
  let timeoutId = null

  function clearTimers() {
    if (intervalId) {
      clearInterval(intervalId)
      intervalId = null
    }
    if (timeoutId) {
      clearTimeout(timeoutId)
      timeoutId = null
    }
  }

  function reset() {
    clearTimers()
    progress.value = 0
    status.value = ''
    isRunning.value = false
  }

  function stop() {
    clearTimers()
    isRunning.value = false
  }

  function begin(initialStatus = '等待服务器响应') {
    clearTimers()
    isRunning.value = true
    progress.value = 0
    status.value = initialStatus
  }

  function setProgress(value, nextStatus) {
    progress.value = Math.max(0, Math.min(100, Number(value) || 0))
    if (nextStatus != null) status.value = nextStatus
  }

  function finish(nextStatus = '计算完成') {
    clearTimers()
    progress.value = 100
    status.value = nextStatus
    isRunning.value = false
  }

  function fail(message = '计算失败') {
    clearTimers()
    status.value = message
    isRunning.value = false
  }

  function isProgressDone(data) {
    const pct = Number(data?.progress)
    return !data?.is_running && (pct >= 100 || pct === 100)
  }

  /**
   * @param {string} endpoint 例如 '/api/get_progress'
   * @param {{ intervalMs?: number, useTimeout?: boolean, initialStatus?: string, onComplete?: Function, onError?: Function }} options
   */
  function startPolling(endpoint, options = {}) {
    const {
      intervalMs = 800,
      useTimeout = false,
      initialStatus = '等待服务器响应',
      onComplete,
      onError
    } = options

    begin(initialStatus)

    const pollOnce = async () => {
      try {
        const res = await fetch(`${apiBase}${endpoint}`)
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        const data = await res.json()

        progress.value = Math.max(0, Math.min(100, Number(data.progress) || 0))
        status.value = data.status || status.value

        if (data.error) {
          fail(`计算失败: ${data.error}`)
          onError?.(new Error(data.error))
          return
        }

        if (isProgressDone(data)) {
          finish(data.status || '计算完成')
          onComplete?.(data)
        }
      } catch (e) {
        fail(e.message || '进度查询失败')
        onError?.(e)
      }
    }

    if (useTimeout) {
      const tick = () => {
        pollOnce()
        timeoutId = setTimeout(tick, intervalMs)
      }
      timeoutId = setTimeout(tick, 400)
    } else {
      intervalId = setInterval(pollOnce, intervalMs)
      pollOnce()
    }
  }

  onUnmounted(reset)

  return {
    progress,
    status,
    isRunning,
    begin,
    setProgress,
    finish,
    fail,
    startPolling,
    stop,
    reset
  }
}
