async function request(url, options = {}) {
  const response = await fetch('/api' + url, { cache: 'no-store', ...options })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '服务暂时无法响应，请稍后重试。')
  }
  return response
}

export const fetchKnowledge = async () => (await request('/knowledge')).json()
export const fetchDocument = async (id) => (await request('/knowledge/' + encodeURIComponent(id))).json()
export const removeDocument = async (id) =>
  (await request('/knowledge/' + encodeURIComponent(id), { method: 'DELETE' })).json()
export const uploadDocument = async (file) => (
  await request('/knowledge', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-File-Name': encodeURIComponent(file.name),
    },
    body: file,
  })
).json()

// 处理跨网络包的中文字符及事件分隔符。回答只有在收到完整 result 事件后才写入历史。
export async function ask(payload, onProgress, signal) {
  const response = await request('/ask/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(payload),
    signal,
  })
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      const frames = buffer.split(/\r?\n\r?\n/)
      buffer = frames.pop()
      for (const frame of frames) {
        const type = frame.match(/^event:\s*(\w+)/m)?.[1]
        const raw = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).trimStart()).join('\n')
        if (!raw) continue
        const data = JSON.parse(raw)
        if (type === 'error') throw new Error(data.detail)
        if (type === 'progress') onProgress(data)
        if (type === 'result' && data.answer) return data
      }
      if (done) throw new Error('连接已中断，请重试。')
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
