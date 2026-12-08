import { describe, expect, it } from 'vitest'
import {
  answerLabels,
  buildGrid,
  byType,
  diffChoice,
  mapIsReady,
  nextToStart,
  stateOf,
  steps,
  family,
  summarise,
} from '../src/derive.js'

const operation = (type, extra = {}) => ({
  id: `op-${type}`,
  type,
  status: 'complete',
  attempt: 1,
  progress: {},
  decisions: [],
  ...extra,
})

describe('summarise', () => {
  it('reads the screening result the way the step reports it', () => {
    const result = { screened: 530, included: 94, failed: 3 }
    expect(summarise(operation('screen_evidence', { result }))).toBe(
      '94 included · 433 excluded · 3 failed',
    )
  })

  it('leaves out counts the step did not report', () => {
    const result = { queries: 4, references: 412, failed: 0 }
    expect(summarise(operation('retrieve_sparse_evidence', { result }))).toBe('412 references')
  })

  it('counts the searches kept and requested, and retrieval’s duplicates', () => {
    const drafted = { suggested: 3, chosen: 2, skipped: 0, requested: 900 }
    expect(summarise(operation('enhance_sparse_query', { result: drafted }))).toBe(
      '2 of 3 searches · 900 requested',
    )
    const retrieved = { queries: 3, references: 850, duplicates: 40, failed: 1 }
    expect(summarise(operation('retrieve_sparse_evidence', { result: retrieved }))).toBe(
      '850 references · 40 duplicates kept once · 1 queries failed',
    )
  })

  it('still reads query drafting from before it asked for amounts', () => {
    const old = { suggested: 5, selected: 2, version: 1 }
    expect(summarise(operation('enhance_sparse_query', { result: old }))).toBe('selected 2 of 5')
  })

  it('counts the criteria kept, which can be more than were suggested', () => {
    const result = { suggested: 5, selected: 6, version: 1 }
    expect(summarise(operation('generate_screening_criteria', { result }))).toBe('6 criteria')
  })

  it('says which way a query suggestion was steered', () => {
    const result = { suggested: 3, chosen: 2, requested: 500, version: 1 }
    const steered = operation('enhance_sparse_query', { result, params: { regenerate: true, nudge: 'precision' } })
    expect(summarise(steered)).toBe('2 of 3 searches · 500 requested · for higher precision')
  })

  it('says when screening was skipped', () => {
    const none = { suggested: 5, selected: 0 }
    expect(summarise(operation('generate_screening_criteria', { result: none }))).toBe('no criteria')
    const result = { screened: 2114, included: 2114, failed: 0, skipped: true }
    expect(summarise(operation('screen_evidence', { result }))).toBe(
      '2,114 included without screening',
    )
  })

  it('names an edited criterion by its text', () => {
    const value = { criterion_type: 'inclusion', description: 'trials only' }
    expect(answerLabels({ options: [], answer: [value] })).toEqual(['trials only'])
  })

  it('says a step failed and leaves the detail to the panel', () => {
    expect(summarise(operation('generate_concept_filters', { status: 'failed', attempt: 2 }))).toBe(
      'Failed',
    )
  })

  it('falls back to the raw result for a step it has no formatter for', () => {
    const result = { some_count: 7, version: 2 }
    expect(summarise(operation('brand_new_step', { result }))).toBe('some count 7')
  })

  it('shows progress while running', () => {
    const progress = { done: 254, total: 530, failed: 0 }
    expect(summarise(operation('screen_evidence', { status: 'running', progress }))).toBe('254 of 530')
  })

  it('says what it is doing when a step has nothing to count', () => {
    // A single model call reports {done: 0, total: null}, which is not "0".
    const progress = { done: 0, total: null, failed: 0, note: '' }
    expect(summarise(operation('enhance_sparse_query', { status: 'running', progress }))).toBe('Thinking')
  })

  it('prefers the step’s own note over the generic one', () => {
    const progress = { done: 0, total: null, failed: 0, note: 'screening evidence' }
    expect(summarise(operation('screen_evidence', { status: 'running', progress }))).toBe('screening evidence')
  })

  it('distinguishes queued from running', () => {
    expect(summarise(operation('enhance_sparse_query', { status: 'pending', progress: {} }))).toBe('Queued')
  })
})

describe('byType', () => {
  it('keeps the newest operation of a type, since the list is oldest first', () => {
    const older = operation('screen_evidence', { id: 'old' })
    const newer = operation('screen_evidence', { id: 'new' })
    expect(byType([older, newer]).screen_evidence.id).toBe('new')
  })
})

describe('stateOf', () => {
  it('treats a queued operation as running and a missing one as todo', () => {
    expect(stateOf({ status: 'pending' })).toBe('running')
    expect(stateOf({ status: 'awaiting_input' })).toBe('ask')
    expect(stateOf(undefined)).toBe('todo')
  })
})

describe('steps', () => {
  it('carries every open question on an operation, not just the first', () => {
    const asking = operation('generate_map_subtopics', {
      status: 'awaiting_input',
      pending_questions: [
        { id: 1, key: 'first' },
        { id: 2, key: 'second' },
      ],
      decisions: [{ id: 1 }, { id: 2 }, { id: 3, answer: [{ name: 'done' }] }],
    })
    const rows = steps({ session: { params: {} }, operations: [asking] })
    const row = rows.find((entry) => entry.type === 'generate_map_subtopics')
    expect(row.state).toBe('ask')
    expect(row.questions).toHaveLength(2)
  })
})

describe('diffChoice', () => {
  it('separates what was kept, added and removed', () => {
    const suggested = [{ query: 'a' }, { query: 'b' }]
    const chosen = [{ query: 'a' }, { query: 'c' }]
    const diff = diffChoice(suggested, chosen, (item) => item.query)
    expect(diff.kept).toEqual([{ query: 'a' }])
    expect(diff.added).toEqual([{ query: 'c' }])
    expect(diff.removed).toEqual([{ query: 'b' }])
  })
})

const dimension = (name, subtopics) => ({ name, description: '', subtopics: subtopics.map((s) => ({ name: s, description: '' })) })

const MAP = {
  dimensions: [
    dimension('Barrier', ['Cost', 'Hesitancy']),
    dimension('Setting', ['School', 'Facility']),
    dimension('Design', ['Trial', 'Qualitative']),
  ],
  cells: [
    { coordinate: { Barrier: ['Cost'], Setting: ['School'], Design: ['Trial'] }, count: 1 },
    { coordinate: { Barrier: ['Cost'], Setting: ['School'], Design: ['Qualitative'] }, count: 1 },
    // Annotated with two subtopics in one dimension, which the model allows.
    { coordinate: { Barrier: ['Cost', 'Hesitancy'], Setting: ['Facility'], Design: ['Trial'] }, count: 1 },
  ],
}

describe('buildGrid', () => {
  it('counts evidence into cells, and lets one item land in two of them', () => {
    const grid = buildGrid(MAP)
    expect(grid.rows).toEqual(['Cost', 'Hesitancy'])
    expect(grid.cells).toEqual([
      [2, 1],
      [0, 1],
    ])
    expect(grid.placed).toBe(3)
  })

  it('adds up the references that share a coordinate', () => {
    const map = {
      ...MAP,
      cells: [
        { coordinate: { Barrier: ['Cost'], Setting: ['School'], Design: ['Trial'] }, count: 40 },
        { coordinate: { Barrier: ['Cost'], Setting: ['Facility'], Design: ['Qualitative'] }, count: 2 },
      ],
    }
    const grid = buildGrid(map)
    expect(grid.cells).toEqual([
      [40, 2],
      [0, 0],
    ])
    expect(grid.placed).toBe(42)
    expect(grid.total).toBe(42)
    expect(buildGrid(map, { facet: 'Trial' }).placed).toBe(40)
    expect(buildGrid(map).facets).toEqual([
      { name: 'Trial', count: 40 },
      { name: 'Qualitative', count: 2 },
    ])
  })

  it('filters by the third dimension without changing the facet counts', () => {
    const grid = buildGrid(MAP, { facet: 'Trial' })
    expect(grid.cells).toEqual([
      [1, 1],
      [0, 1],
    ])
    expect(grid.facets).toEqual([
      { name: 'Trial', count: 2 },
      { name: 'Qualitative', count: 1 },
    ])
  })

  it('reports the busiest cell, so bubbles can be sized against it', () => {
    expect(buildGrid(MAP).maxCount).toBe(2)
    expect(buildGrid(MAP, { facet: 'Qualitative' }).maxCount).toBe(1)
  })

  it('draws a repeated subtopic name once', () => {
    const map = {
      ...MAP,
      dimensions: [dimension('Barrier', ['Cost', 'Hesitancy', 'Cost']), ...MAP.dimensions.slice(1)],
    }
    const grid = buildGrid(map)
    expect(grid.rows).toEqual(['Cost', 'Hesitancy'])
    expect(grid.cells).toHaveLength(2)
  })

  it('returns nothing rather than throwing when there is no map', () => {
    expect(buildGrid(null)).toBeNull()
  })

  it('lets any two dimensions be the axes, and makes the third the facet', () => {
    const grid = buildGrid(MAP, { row: 2, col: 0 })
    expect(grid.rowDim.name).toBe('Design')
    expect(grid.colDim.name).toBe('Barrier')
    expect(grid.facetDim.name).toBe('Setting')
    expect(grid.rows).toEqual(['Trial', 'Qualitative'])
    // Trial: two items, both Cost; one of them is also Hesitancy.
    expect(grid.cells).toEqual([
      [2, 1],
      [1, 0],
    ])
  })

  it('refuses to put the same dimension on both axes', () => {
    expect(buildGrid(MAP, { row: 1, col: 1 })).toBeNull()
  })

  it('reports the whole placed total separately from the filtered one', () => {
    const grid = buildGrid(MAP, { facet: 'Trial' })
    expect(grid.placed).toBe(2)
    expect(grid.total).toBe(3)
  })
})

describe('nextToStart', () => {
  const rows = (states) =>
    states.map(([type, state, hasOperation]) => ({
      type,
      state,
      operation: hasOperation ? { id: `op-${type}` } : undefined,
    }))

  it('queues the first step of a session where nothing has run', () => {
    expect(nextToStart(rows([['enhance_sparse_query', 'todo', false], ['retrieve_sparse_evidence', 'todo', false]])))
      .toBe('enhance_sparse_query')
  })

  it('queues the next step once the one before it finishes', () => {
    expect(nextToStart(rows([['enhance_sparse_query', 'done', true], ['retrieve_sparse_evidence', 'todo', false]])))
      .toBe('retrieve_sparse_evidence')
  })

  it('starts nothing while a step is running or waiting on an answer', () => {
    expect(nextToStart(rows([['enhance_sparse_query', 'running', true], ['retrieve_sparse_evidence', 'todo', false]]))).toBeNull()
    expect(nextToStart(rows([['enhance_sparse_query', 'ask', true], ['retrieve_sparse_evidence', 'todo', false]]))).toBeNull()
  })

  it('leaves a failed step alone, because retrying is the user’s call', () => {
    expect(nextToStart(rows([['enhance_sparse_query', 'failed', true], ['retrieve_sparse_evidence', 'todo', false]]))).toBeNull()
  })

  it('starts nothing once every step is done', () => {
    expect(nextToStart(rows([['enhance_sparse_query', 'done', true]]))).toBeNull()
  })
})


describe('mapIsReady', () => {
  const rows = (entries) => entries.map(([type, state]) => ({ type, state }))

  it('is ready when the agreed-dimensions mapping finishes', () => {
    expect(mapIsReady(rows([['generate_map', 'done']]))).toBe(true)
  })

  it('is ready when the taxonomy mapping finishes instead', () => {
    // Different step, same artifact and coordinates — the map view is agnostic.
    expect(mapIsReady(rows([['generate_taxonomy_map', 'done']]))).toBe(true)
  })

  it('is not ready while mapping is still running', () => {
    expect(mapIsReady(rows([['generate_map', 'running']]))).toBe(false)
  })
})


const BEFORE = [
  'enhance_sparse_query',
  'retrieve_sparse_evidence',
  'generate_concept_filters',
  'retrieve_concept_evidence',
  'generate_screening_criteria',
  'screen_evidence',
]

describe('the mapping choice', () => {
  const session = { params: {} }
  const done = (type) => operation(type, { status: 'complete', result: {} })
  const chose = (style) =>
    operation('choose_map_style', {
      status: 'complete',
      result: { style },
      decisions: [{ id: 'd1', key: 'map_style', prompt: 'How?', answer: [{ style }] }],
    })

  it('ends the thread on the choice until it is answered', () => {
    const rows = steps({ session, operations: BEFORE.map(done) })
    const last = rows[rows.length - 1]
    expect(last.type).toBe('choose_map_style')
    expect(rows.some((row) => row.map)).toBe(false)
  })

  it('will not queue anything past the choice while it is unanswered', () => {
    const rows = steps({
      session,
      operations: [...BEFORE.map(done), operation('choose_map_style', { status: 'awaiting_input' })],
    })
    expect(nextToStart(rows)).toBeNull()
  })

  it('queues the chosen tail once the choice is settled', () => {
    const rows = steps({ session, operations: [...BEFORE.map(done), chose('taxonomy')] })
    expect(rows[rows.length - 1].type).toBe('generate_taxonomy_map')
    expect(rows.some((row) => row.type === 'generate_map_dimensions')).toBe(false)
    expect(nextToStart(rows)).toBe('generate_taxonomy_map')
  })

  it('leaves the choice out of a session that mapped before it existed', () => {
    const rows = steps({
      session,
      operations: [...BEFORE.map(done), done('generate_map_dimensions')],
    })
    expect(rows.some((row) => row.type === 'choose_map_style')).toBe(false)
    // Without this it would try to start a step the session has already answered by doing.
    expect(nextToStart(rows)).toBe('generate_map_subtopics')
  })

  it('skips the choice for every community, going straight to the suggested map', () => {
    const all = { community: 'all', params: { mode: 'sparse' } }
    const sparse = BEFORE.filter((type) => !type.includes('concept'))
    const rows = steps({ session: all, operations: sparse.map(done) })
    expect(rows.map((row) => row.type)).toEqual([
      ...sparse,
      'generate_map_dimensions',
      'generate_map_subtopics',
      'generate_map',
    ])
    expect(nextToStart(rows)).toBe('generate_map_dimensions')
  })

  it('summarises the choice by the map it picked', () => {
    expect(summarise(chose('taxonomy'))).toBe("Use the taxonomy's own schemes")
  })
})


describe('family', () => {
  const at = (id, day, forked_from_id = null) => ({
    id,
    forked_from_id,
    created_at: `2026-09-0${day}T00:00:00Z`,
  })
  const shape = (rows) => rows.map(({ session, depth }) => [session.id, depth])

  it('puts forks under their root, oldest first', () => {
    const rows = family([at('fork', 3, 'root'), at('root', 1), at('other', 2)])
    expect(shape(rows)).toEqual([
      ['root', 0],
      ['fork', 1],
      ['other', 0],
    ])
  })

  it('indents a fork of a fork one level deeper', () => {
    const rows = family([at('root', 1), at('child', 2, 'root'), at('grandchild', 3, 'child')])
    expect(shape(rows)).toEqual([
      ['root', 0],
      ['child', 1],
      ['grandchild', 2],
    ])
  })

  it('stands a fork of an unlisted session on its own', () => {
    const rows = family([at('mine', 2, 'someone-elses'), at('other', 1)])
    expect(shape(rows)).toEqual([['mine', 0], ['other', 0]])
  })

  it('orders families by their most recent session', () => {
    const rows = family([at('old-root', 1), at('fresh-fork', 4, 'old-root'), at('newer', 3)])
    expect(shape(rows)).toEqual([
      ['old-root', 0],
      ['fresh-fork', 1],
      ['newer', 0],
    ])
  })
})
