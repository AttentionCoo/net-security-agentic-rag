import {
  ShieldAlert, FileCheck2, Code2, Fingerprint, LockKeyhole, Network, BrainCircuit,
  Layers, FileText, BadgeCheck, ServerCog, BookOpenText, ShieldCheck, Radar, Scale,
} from '@lucide/vue'

const topics = {
  应急响应: [ShieldAlert, 'blue'],
  应用安全: [Code2, 'purple'],
  身份与访问: [Fingerprint, 'teal'],
  数据合规: [Scale, 'amber'],
  基础设施: [Network, 'blue'],
  风险治理: [ShieldCheck, 'teal'],
  'AI 安全': [BrainCircuit, 'purple'],
  个人资料: [FileText, 'blue'],
}
export const topic = (name) => topics[name] || [BookOpenText, 'blue']

export const suggestions = [
  [
    ['应急响应', '遭遇勒索软件攻击后，应该如何处置？', ShieldAlert, 'blue'],
    ['应用安全', '如何防止 SQL 注入？', Code2, 'purple'],
    ['身份与访问', '零信任架构的核心原则有哪些？', Fingerprint, 'teal'],
    ['数据合规', '网络安全事件需要在多久内上报？', FileCheck2, 'amber'],
  ],
  [
    ['应用安全', 'XSS 和 CSRF 有什么区别？', Code2, 'purple'],
    ['AI 安全', 'RAG 知识库如何防止文档投毒？', BrainCircuit, 'blue'],
    ['数据合规', '网络日志至少要保留多久？', Scale, 'amber'],
    ['基础设施', 'Docker 容器该如何安全加固？', Layers, 'teal'],
  ],
  [
    ['身份与访问', '多因素认证能用哪几类因素？', LockKeyhole, 'teal'],
    ['应急响应', '收到可疑的钓鱼邮件后怎么办？', Radar, 'blue'],
    ['风险治理', 'NIST CSF 2.0 包含哪六项职能？', BadgeCheck, 'purple'],
    ['基础设施', '如何配置防火墙的出入站规则？', ServerCog, 'amber'],
  ],
  [
    ['检索架构', '什么是 Agentic RAG？', BrainCircuit, 'purple'],
    ['AI 安全', '如何防止知识库投毒和提示注入？', ShieldCheck, 'teal'],
    ['法规原文', '个人信息保护法第十三条有哪些规定？', BookOpenText, 'amber'],
    ['应急响应', '网络安全事件报告时限和内容有哪些？', FileCheck2, 'blue'],
  ],
]

export function scopeInfo(id, documents) {
  const hasPrivate = documents.some(d => d.private)
  if (id === 'all') return { id, title: '全部知识库', available: true, private: hasPrivate }
  if (id === 'public') return { id, title: '仅内置资料', available: true, private: false }
  if (id === 'personal') return { id, title: '仅我的资料', available: hasPrivate, private: true }
  const doc = documents.find(d => d.id === id)
  return doc ? { ...doc, available: true } : { id, title: '请重新选择资料', available: false, private: true }
}

function normalize(text) {
  return text.normalize('NFKC').toLowerCase().replace(/\s+/g, '')
}

export function matchesDocument(doc, query) {
  const fields = [doc.title, doc.publisher, doc.category, doc.id, ...(doc.tags || [])]
  return fields.some(field => field && normalize(field).includes(normalize(query)))
}

function normalizeArticle(text) {
  const digits = '零一二三四五六七八九'
  return normalize(text).replace(/第(\d{1,2})条/g, (_, value) => {
    const tens = Math.floor(Number(value) / 10)
    const ones = Number(value) % 10
    return '第' + (tens > 1 ? digits[tens] : '') + (tens ? '十' : '') +
      (ones || !tens ? digits[ones] : '') + '条'
  })
}

export function matchesPassage(passage, query) {
  if (!query.trim()) return true
  const key = normalizeArticle(query)
  return [passage.location, passage.text, passage.excerpt].some(value => normalizeArticle(value).includes(key))
}

export function findCitation(doc, citation) {
  if (!citation || doc.id !== citation.doc_id || doc.sha256 !== citation.sha256) return null
  return doc.passages.find(p => p.location === citation.location &&
    p.excerpt === citation.excerpt && p.text === citation.summary) || null
}

export function safeLink(link) {
  try {
    const url = new URL(link)
    return url.protocol === 'https:' ? url.href : ''
  } catch {
    return ''
  }
}

export function dateLabel(ts) {
  return new Date(ts).toLocaleString('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  })
}
