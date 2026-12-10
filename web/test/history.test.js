import { describe, expect, it } from 'vitest'
import { lastStep, record, replace, reset, start, undo } from '../src/history.js'

describe('edit history', () => {
  const suggested = ['a', 'b', 'c']

  it('undoes a recorded change back to the value before it', () => {
    const removed = record(start(suggested), ['a', 'c'], 'remove “b”')
    expect(removed.value).toEqual(['a', 'c'])
    expect(undo(removed).value).toEqual(suggested)
  })

  it('names the change undo would undo', () => {
    expect(lastStep(start(suggested))).toBeNull()
    expect(lastStep(record(start(suggested), ['a'], 'remove “b”'))).toBe('remove “b”')
  })

  it('does nothing to undo when nothing was recorded', () => {
    const history = start(suggested)
    expect(undo(history)).toBe(history)
  })

  it('keeps typing out of the steps, but in what undo brings back', () => {
    const typed = replace(start(suggested), (items) => ['A', ...items.slice(1)])
    expect(typed.past).toEqual([])
    const removed = record(typed, (items) => items.slice(0, 2), 'remove “c”')
    expect(undo(removed).value).toEqual(['A', 'b', 'c'])
  })

  it('resets as a step of its own, which can be undone', () => {
    const edited = record(start(suggested), ['a'], 'remove “b”')
    const back = reset(edited, suggested)
    expect(back.value).toEqual(suggested)
    expect(lastStep(back)).toBe('reset')
    expect(undo(back).value).toEqual(['a'])
  })

  it('records no reset when nothing has changed', () => {
    const history = start(suggested)
    expect(reset(history, suggested)).toBe(history)
  })
})
