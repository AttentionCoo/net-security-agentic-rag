// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import App from '../src/App.vue'

const CACHE_KEY = 'anzhi.conversations.v1'
const citation = {
  number: 1, doc_id: 'guide', title: '安全指南', publisher: '资料发布者', category: '应用安全',
  location: '防护建议', summary: '使用参数化查询。', excerpt: 'Use parameterized queries.', sha256: 'version-1',
  url: 'https://example.com/guide',
}
const document = {
  id: 'guide', title: citation.title, publisher: citation.publisher, category: citation.category,
  sha256: citation.sha256, url: citation.url, count: 2,
  passages: [
    { location: citation.location, text: '其他建议。', excerpt: 'Other advice.' },
    { location: citation.location, text: citation.summary, excerpt: citation.excerpt },
  ],
}
const answer = {
  answer: '使用参数化查询。 [1]', status: 'answered', mode: 'local', citations: [citation], rounds: 1,
  elapsed_ms: 50, trace: [{ stage: 'judge', label: '证据核验', detail: '已匹配原文' }],
}
let wrapper
let catalog
let fetchMock
let respond

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}
function result(data = answer) {
  return new Response('event: progress\ndata: {"label":"证据核验"}\n\n' +
    'event: result\ndata: ' + JSON.stringify(data) + '\n\n',
  { headers: { 'Content-Type': 'text/event-stream' } })
}
function asks() {
  return fetchMock.mock.calls.filter(([url]) => url === '/api/ask/stream')
}
function button(text) {
  const found = wrapper.findAll('button').find(item => item.text() === text)
  expect(found, '应显示按钮：' + text).toBeDefined()
  return found
}
async function start() {
  wrapper = mount(App, { attachTo: globalThis.document.body })
  await flushPromises()
}
async function send(question = '如何防护数据库？') {
  await wrapper.get('textarea').setValue(question)
  await wrapper.get('[aria-label="发送问题"]').trigger('click')
  await flushPromises()
}
async function choose(title) {
  await wrapper.get('[aria-label="选择知识库范围"]').trigger('click')
  const option = wrapper.findAll('.scope-options button').find(item => item.text() === title)
  expect(option).toBeDefined()
  await option.trigger('click')
}

beforeEach(() => {
  localStorage.clear()
  catalog = { count: 1, chunks: 2, retrieval: 'hybrid', model_enabled: false, model_local: false, documents: [document] }
  respond = async url => {
    if (url === '/api/knowledge') return json({ ...catalog, count: catalog.documents.length })
    if (url === '/api/knowledge/guide') return json(document)
    if (url === '/api/ask/stream') return result()
    throw new Error('未预期的请求：' + url)
  }
  fetchMock = vi.fn((...args) => respond(...args))
  vi.stubGlobal('fetch', fetchMock)
  // jsdom 不计算布局；此处仅补足原生弹窗和滚动接口，不模拟组件行为。
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true, value: function () { this.open = true },
  })
  Object.defineProperty(Element.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  globalThis.document.body.innerHTML = ''
})

test('提问后查看引用与同名章节原文，并在重新打开页面后恢复历史和收藏', async () => {
  await start()
  await send()
  expect(wrapper.get('.answer-text').text()).toContain('使用参数化查询')
  await wrapper.get('[aria-label="查看引用 1"]').trigger('click')
  expect(wrapper.get('dialog[open]').text()).toContain(citation.excerpt)
  await button('库内查看').trigger('click')
  await flushPromises()
  expect(wrapper.findAll('.passage.cited')).toHaveLength(1)
  expect(wrapper.get('.passage.cited').text()).toContain(citation.summary)
  expect(Element.prototype.scrollIntoView).toHaveBeenCalledWith({ block: 'center' })
  await wrapper.get('[aria-label="关闭"]').trigger('click')
  await wrapper.get('[aria-label="收藏回答"]').trigger('click')
  wrapper.unmount()
  await start()
  await wrapper.get('.history-item > button').trigger('click')
  expect(wrapper.get('.answer-text').text()).toContain('使用参数化查询')
  expect(wrapper.get('[aria-label="取消收藏"]').attributes('aria-pressed')).toBe('true')
  expect(asks()).toHaveLength(1)
})

test('重新回答失败保留原回答、收藏与历史，不留下待生成记录', async () => {
  await start()
  await send()
  await wrapper.get('[aria-label="收藏回答"]').trigger('click')
  respond = async () => json({ detail: '服务繁忙' }, 503)
  await button('重新回答').trigger('click')
  await flushPromises()
  expect(wrapper.findAll('.turn')).toHaveLength(1)
  expect(wrapper.get('.answer-text').text()).toContain('使用参数化查询')
  expect(wrapper.get('.toast').text()).toBe('服务繁忙')
  const [session] = JSON.parse(localStorage.getItem(CACHE_KEY))
  expect(session.turns).toHaveLength(1)
  expect(session.turns[0]).toMatchObject({ starred: true, pending: false, result: answer })
})

test('停止生成后允许重试，并且只保存完整回答', async () => {
  await start()
  respond = (_url, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('已停止', 'AbortError')), { once: true })
  })
  await send()
  expect(wrapper.get('.trace-head').text()).toContain('正在规划检索')
  await wrapper.get('[aria-label="停止生成"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('已停止生成')
  expect(JSON.parse(localStorage.getItem(CACHE_KEY))[0].turns[0].result).toBeUndefined()
  respond = async () => result()
  await button('重试').trigger('click')
  await flushPromises()
  expect(wrapper.findAll('.turn')).toHaveLength(1)
  expect(wrapper.get('.answer-text').text()).toContain('使用参数化查询')
})

test('范围含个人资料时关闭模型，切到内置范围后按所选范围发送追问', async () => {
  catalog.model_enabled = true
  catalog.model_local = true
  catalog.documents.push({ id: 'local-one', title: '个人制度', private: true })
  await start()
  await send()
  expect(JSON.parse(asks()[0][1].body)).toMatchObject({ scope: 'all', allow_model: false })
  await choose('仅内置资料')
  await send('如何配置访问控制？')
  expect(JSON.parse(asks()[1][1].body)).toMatchObject({ scope: 'public', allow_model: true, previous_question: '' })
  await send('还有哪些注意事项？')
  expect(JSON.parse(asks()[2][1].body)).toMatchObject({ scope: 'public', previous_question: '如何配置访问控制？' })
})

test('删除资料后，历史问题不能自动扩大范围重试', async () => {
  catalog.documents.push({ id: 'local-one', title: '个人制度', private: true })
  await start()
  await choose('个人制度')
  await send()
  await wrapper.get('nav').findAll('button').find(item => item.text().startsWith('知识库')).trigger('click')
  await wrapper.get('[aria-label="移除资料"]').trigger('click')
  respond = async (url, options) => {
    if (url === '/api/knowledge/local-one' && options.method === 'DELETE') {
      catalog.documents.pop()
      return json({ deleted: true })
    }
    if (url === '/api/knowledge') return json(catalog)
    throw new Error('不应发起新提问')
  }
  await button('确认删除').trigger('click')
  await flushPromises()
  await wrapper.get('.history-item > button').trigger('click')
  await button('重新回答').trigger('click')
  expect(asks()).toHaveLength(1)
  expect(wrapper.get('.toast').text()).toContain('原资料已不可用')
})

test('导入失败显示服务错误并允许重试，成功后选中新资料', async () => {
  await start()
  await wrapper.get('[aria-label="导入资料"]').trigger('click')
  const picker = wrapper.get('input[type="file"]')
  Object.defineProperty(picker.element, 'files', { configurable: true, value: [new File(['制度'], '制度.md')] })
  await picker.trigger('change')
  respond = async () => json({ detail: '暂时无法建立索引' }, 503)
  await button('确认导入').trigger('click')
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toBe('暂时无法建立索引')
  const personal = { id: 'local-new', title: '制度.md', private: true }
  respond = async (url, options) => {
    if (options.method === 'POST') {
      catalog.documents.push(personal)
      return json({ created: true, document: personal })
    }
    return json(catalog)
  }
  await button('确认导入').trigger('click')
  await flushPromises()
  expect(wrapper.find('dialog').exists()).toBe(false)
  expect(wrapper.get('[aria-label="选择知识库范围"]').text()).toContain('制度.md')
})

test('中文输入法确认和 Shift Enter 不提交，普通 Enter 只提交一次', async () => {
  await start()
  const input = wrapper.get('textarea')
  await input.setValue('如何防护数据库？')
  await input.trigger('keydown', { key: 'Enter', isComposing: true })
  await input.trigger('keydown', { key: 'Enter', shiftKey: true })
  expect(asks()).toHaveLength(0)
  await input.trigger('keydown', { key: 'Enter' })
  await flushPromises()
  expect(asks()).toHaveLength(1)
})
