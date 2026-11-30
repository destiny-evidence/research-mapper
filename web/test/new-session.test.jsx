import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { NewSession, modeFor, modesFor } from '../src/ui/NewSession.jsx'
import { Scope } from '../src/ui/Scope.jsx'

const values = (community) => modesFor(community).map((mode) => mode.value)

describe('new session', () => {
  it('offers concept search only where there is a taxonomy', () => {
    expect(values('hpv')).toEqual(['both', 'sparse', 'taxonomy'])
    expect(values('all')).toEqual(['sparse'])
  })

  it('falls back to query search on switching to every community', () => {
    expect(modeFor('all', 'both')).toBe('sparse')
    expect(modeFor('all', 'taxonomy')).toBe('sparse')
    expect(modeFor('esea', 'taxonomy')).toBe('taxonomy')
    expect(modeFor('esea', 'sparse')).toBe('sparse')
  })

  it('lists every community as an option', () => {
    const html = render(<NewSession onCreate={() => {}} onCancel={() => {}} />)
    expect(html).toContain('value="all"')
    expect(html).toContain('ALL (every community)')
  })

  it('states what was searched', () => {
    expect(render(<Scope community="all" />)).toContain('Searched every community')
    expect(render(<Scope community="hpv" />)).toContain('Searched the HPV community')
  })
})
