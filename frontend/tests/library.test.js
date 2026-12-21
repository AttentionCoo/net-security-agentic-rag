import { test } from 'vitest'
import assert from 'node:assert/strict'
import { findCitation, matchesDocument, matchesPassage, scopeInfo } from '../src/utils/library.js'

test('同名章节按引文、来源版本定位，文档变更时不误选', () => {
  const doc = { id: 'guide', sha256: 'v1', passages: [
    { location: 'Do', text: '第一段', excerpt: 'First' },
    { location: 'Do', text: '第二段', excerpt: 'Second' },
  ] }
  const citation = { doc_id: 'guide', location: 'Do', excerpt: 'Second', summary: '第二段', sha256: 'v1' }
  assert.equal(findCitation(doc, citation), doc.passages[1])
  assert.equal(findCitation(doc, { ...citation, sha256: 'v0' }), null)
  assert.equal(findCitation(doc, { ...citation, doc_id: 'other' }), null)
  assert.equal(findCitation(doc, { ...citation, excerpt: 'Third' }), null)
})

test('资料搜索支持别名和半角、全角的中英文条号', () => {
  assert.ok(matchesDocument({ title: '多因素认证', tags: ['MFA'] }, 'm fa'))
  const p = { location: '第二十三条', text: '网络安全', excerpt: '网络安全' }
  assert.ok(matchesPassage(p, '第 ２３ 条'))
  assert.ok(matchesPassage({ ...p, location: '第10条' }, '第十条'))
  assert.equal(matchesPassage(p, '第三条'), false)
  assert.ok(matchesPassage(p, '网络 安全'))
})

test('失效资料不能自动扩大查询范围，混合范围内的私人资料不能使用模型', () => {
  const docs = [{ id: 'local-one', private: true, title: '个人文件' }, { id: 'guide', title: '指南' }]
  assert.equal(scopeInfo('personal', []).available, false)
  assert.equal(scopeInfo('local-missing', docs).available, false)
  assert.equal(scopeInfo('all', docs).private, true)
  assert.equal(scopeInfo('public', docs).private, false)
  assert.equal(scopeInfo('guide', docs).title, '指南')
})
