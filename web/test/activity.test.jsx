import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { Activity, AgentActivity, reusableQuery, thoughtsByCall } from '../src/ui/Activity.jsx'

const call = (index, extra) => ({
  index,
  tool: 'run_query',
  summary: `Ran q${index}`,
  outcome: `${index * 10} matches`,
  failed: false,
  ...extra,
})

const TURNS = [
  { turn: 0, thought: '**Planning**\nI will try two queries.', calls: [call(0), call(1)] },
  { turn: 1, thought: 'Narrowing.', calls: [call(2, { outcome: 'unbalanced (', failed: true })] },
]

describe('activity', () => {
  it('shows each turn with its thought, calls and what came back', () => {
    const html = render(<Activity turns={TURNS} />)
    expect(html).toContain('<div class="reasoning-title">Planning</div>')
    expect(html).toContain('I will try two queries.')
    expect(html).toContain('Ran q1')
    expect(html).toContain('→ 10 matches')
    expect(html).toContain('activity-call failed')
    expect(html).not.toContain('Working on turn')
  })

  it('while running, stands a row in for the turn the model is on', () => {
    expect(render(<Activity turns={TURNS} running />)).toContain('Working on turn 3')
    expect(render(<Activity turns={[]} running />)).toContain('Starting')
  })

  it('shows a call still running instead of a row for the next turn', () => {
    const running = [{ turn: 0, thought: '', calls: [call(0, { outcome: null })] }]
    const html = render(<Activity turns={running} running />)
    expect(html).toContain('class="spinner"')
    expect(html).not.toContain('Working on turn')
  })

  it('folds a finished run away behind its turn count', () => {
    const html = render(<AgentActivity turns={TURNS} />)
    expect(html).toContain('Agent activity · 2 turns')
    expect(html).not.toContain('Ran q0')
    expect(render(<AgentActivity turns={[]} />)).toBe('')
  })

  it('finds the thought a call was made from, by the call’s index', () => {
    expect(thoughtsByCall(TURNS)).toEqual({
      thought_0: TURNS[0].thought,
      thought_1: TURNS[0].thought,
      thought_2: 'Narrowing.',
    })
  })
})

describe('using a query from the activity', () => {
  const ran = (extra) => ({
    index: 0,
    tool: 'run_query',
    args: { query: 'title:vaccine AND abstract:uptake', page: 1 },
    summary: 'Ran title:vaccine AND abstract:uptake',
    outcome: '371 matches',
    failed: false,
    ...extra,
  })

  it('offers a query the agent ran, and nothing else', () => {
    expect(reusableQuery(ran())).toBe('title:vaccine AND abstract:uptake')
    expect(reusableQuery(ran({ failed: true, outcome: 'refused' }))).toBeNull()
    expect(reusableQuery(ran({ outcome: null }))).toBeNull()
    expect(reusableQuery(ran({ tool: 'lookup_concepts' }))).toBeNull()
    expect(reusableQuery(ran({ args: {} }))).toBeNull()
  })

  it('shows the button only where a query can be used', () => {
    const turns = [{ turn: 0, thought: '', calls: [ran()] }]
    expect(render(<Activity turns={turns} onUse={() => {}} />)).toContain('>use</button>')
    // A finished step has nowhere to add it, so no handler and no button.
    expect(render(<Activity turns={turns} />)).not.toContain('>use</button>')
  })
})
