import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { Amounts, answerOf, blockedBy, clampAmount, queryRows, retrievableOf } from '../src/ui/Amounts.jsx'
import { amountText } from '../src/ui/artifacts/Queries.jsx'

const SPARSE = { min: 1, unique: 'query', allow_new: true, max_amount: 10000 }
const row = (extra) => ({ query: 'hpv', total: 500, amount: 100, rationale: '', ...extra })

describe('amounts', () => {
  it('can retrieve at most what DESTINY reaches, and nothing before a run', () => {
    expect(retrievableOf(row({ total: 37412 }), 10000)).toBe(10000)
    expect(retrievableOf(row({ total: 40 }), 10000)).toBe(40)
    expect(retrievableOf(row({ total: null }), 10000)).toBeNull()
  })

  it('gives a query at least two lines, and more as it grows', () => {
    expect(queryRows('')).toBe(2)
    expect(queryRows('hpv')).toBe(2)
    expect(queryRows('x'.repeat(300))).toBe(5)
  })

  it('keeps a typed amount whole and within what the row reaches', () => {
    expect(clampAmount('250', row(), 10000)).toBe(250)
    expect(clampAmount('9999', row(), 10000)).toBe(500)
    expect(clampAmount('12.7', row(), 10000)).toBe(12)
    expect(clampAmount('-3', row(), 10000)).toBe(0)
    expect(clampAmount('', row(), 10000)).toBe(0)
  })

  it('sends only the row’s own fields', () => {
    const rows = [row({ preview: [{}], open: true, running: false, error: null })]
    expect(answerOf(rows)).toEqual([{ query: 'hpv', total: 500, amount: 100, rationale: '' }])
  })

  it('says what stops the answer being sent', () => {
    expect(blockedBy([], SPARSE)).toBe('add at least 1')
    expect(blockedBy([row({ total: null })], SPARSE)).toBe('run every search first')
    expect(blockedBy([row({ running: true })], SPARSE)).toBe('waiting for a search')
    expect(blockedBy([row(), row()], SPARSE)).toBe('a search appears twice')
    expect(blockedBy([row({ amount: 900 })], SPARSE)).toMatch('more than its search')
    expect(blockedBy([row(), row({ query: 'hpv AND uptake' })], SPARSE)).toBeNull()
  })

  it('renders each search editable, with its total and what to take', () => {
    const decision = {
      prompt: 'How many?',
      constraints: SPARSE,
      options: [
        { id: '0', value: row({ total: 37412, amount: 10000, rationale: 'broad on purpose' }) },
        { id: '1', value: row({ query: 'hpv AND refusal', total: 30, amount: 30 }) },
      ],
    }
    const html = render(<Amounts decision={decision} onAnswer={() => {}} sessionId="s1" />)
    // The agent's own suggestions can be edited and removed, not only added to.
    expect(html).toMatch(/<textarea[^>]*aria-label="search"[^>]*>hpv<\/textarea>/)
    expect(html).toContain('aria-label="remove hpv"')
    expect(html).toContain('aria-label="remove hpv AND refusal"')
    expect(html).toContain('Matches 37,412')
    expect(html).toContain('only the first 10,000 can be retrieved')
    expect(html).toContain('broad on purpose')
    expect(html).toContain('run and add')
    expect(html).toContain('Retrieve up to 10,030')
    expect(html).toContain('kept once')
  })

  it('starts with nothing to undo or reset', () => {
    const decision = { prompt: 'How many?', constraints: SPARSE, options: [{ id: '0', value: row() }] }
    const html = render(<Amounts decision={decision} onAnswer={() => {}} sessionId="s1" />)
    expect(html).toMatch(/<button[^>]*disabled[^>]*>Undo</)
    expect(html).toMatch(/<button[^>]*disabled[^>]*>Reset to suggested</)
  })

  it('puts a query picked from the activity in the add box', () => {
    const decision = { prompt: 'How many?', constraints: SPARSE, options: [{ id: '0', value: row() }] }
    const offer = { query: 'title:hpv AND abstract:uptake', n: 1 }
    const html = render(<Amounts decision={decision} onAnswer={() => {}} sessionId="s1" offer={offer} />)
    expect(html).toContain('>title:hpv AND abstract:uptake</textarea>')
  })

  it('shows a fixed row, such as concept filters, without editing', () => {
    const decision = {
      prompt: 'How many?',
      constraints: { min: 1, max: 1, match: 'label', max_amount: 10000 },
      options: [{ id: 'filters', value: { label: 'topic: Schools', total: 812, amount: 812 } }],
    }
    const html = render(<Amounts decision={decision} onAnswer={() => {}} sessionId="s1" />)
    expect(html).toContain('topic: Schools')
    expect(html).not.toContain('run and add')
    expect(html).not.toContain('aria-label="remove')
    expect(html).toContain('Retrieve up to 812')
  })

  it('describes a query’s amount in words', () => {
    expect(amountText({ query: 'a', total: 1500, amount: 300 })).toBe('take 300 of 1,500 matches')
    expect(amountText({ query: 'a', total: 1 })).toBe('1 match')
    expect(amountText({ query: 'a' })).toBeNull()
  })
})
