import { test, vi } from 'vitest'
import assert from 'node:assert/strict'
import { ask } from '../src/api.js'

function mockStream(content) {
  const stream = new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(content)) controller.enqueue(Uint8Array.of(byte))
      controller.close()
    },
  })
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(stream))
}

test('逐字节接收含有中文与 CRLF 的事件流，按顺序呈现进度和完整回答', async () => {
  mockStream(': keepalive\r\n\r\nevent: progress\r\ndata: {"label":"核验"}\r\n\r\n' +
    'event: result\ndata: {"answer":"已核验 [1]"}\n\n')
  const steps = []
  const result = await ask({ question: '测试' }, step => steps.push(step))
  assert.deepEqual(steps, [{ label: '核验' }])
  assert.equal(result.answer, '已核验 [1]')
})

test('截断的结果不能写入历史', async () => {
  mockStream('event: result\ndata: {"answer":"未完成')
  await assert.rejects(ask({}, () => {}), /中断/)
})

test('保留服务端流式错误详情', async () => {
  mockStream('event: error\ndata: {"detail":"服务繁忙"}\n\n')
  await assert.rejects(ask({}, () => {}), /服务繁忙/)
})
