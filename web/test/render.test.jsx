import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { Panel } from '../src/ui/Panel.jsx'
import { Reasoning } from '../src/ui/Reasoning.jsx'
import { Tick, Info } from '../src/ui/Icons.jsx'
import { Disclaimer, Link } from '../src/ui/Disclaimer.jsx'
import { Privacy } from '../src/ui/Privacy.jsx'
import { Breakable } from '../src/ui/text.jsx'
import { Chrome } from '../src/ui/Chrome.jsx'
import { Body } from '../src/ui/Session.jsx'
import { ForkButton, ForkConfirm } from '../src/ui/Fork.jsx'
import { Questions } from '../src/ui/Questions.jsx'
import { Sessions } from '../src/ui/Sessions.jsx'
import { pager, ReferenceTable, stepReferences, Why } from '../src/ui/References.jsx'
import { CopyLink } from '../src/ui/CopyLink.jsx'
import { UNPLACED, unplacedBecause } from '../src/derive.js'
import { useAdapter } from '../src/auth.js'

describe('Panel', () => {
  it('shows its summary and hides its body when collapsed', () => {
    const html = render(
      <Panel state="done" title="Screen the evidence" summary="94 included" open={false}>
        <p>the body</p>
      </Panel>,
    )
    expect(html).toContain('94 included')
    expect(html).not.toContain('the body')
  })

  it('shows the body when open', () => {
    const html = render(
      <Panel state="done" title="Screen the evidence" summary="94 included" open>
        <p>the body</p>
      </Panel>,
    )
    expect(html).toContain('the body')
  })

  it('gives a todo step no control to press', () => {
    const html = render(<Panel state="todo" title="Place evidence" summary="" open={false} />)
    expect(html).not.toContain('<button')
  })

  it('carries an action beside the head without nesting it in the head button', () => {
    const html = render(
      <Panel
        state="done"
        title="Screen the evidence"
        summary="94 included"
        open={false}
        action={<ForkButton small onFork={() => {}} />}
      >
        <p>the body</p>
      </Panel>,
    )
    expect(html).toContain('Answer differently')
    // A button inside a button is invalid, and browsers drop the inner one.
    expect(html).not.toMatch(/<button[^>]*>(?:(?!<\/button>)[\s\S])*<button/)
  })
})

describe('Reasoning', () => {
  it('labels model prose so it cannot be read as ours', () => {
    const html = render(<Reasoning text="One search per barrier family." />)
    expect(html).toContain('Model reasoning')
    expect(html).toContain('One search per barrier family.')
  })

  it('renders nothing when there is no reasoning', () => {
    expect(render(<Reasoning text="" />)).toBe('')
  })

  it('names which decision it explains, where a view shows more than one', () => {
    const html = render(
      <Reasoning label="Model reasoning: mapping" text="Urban cohort." />,
    )
    expect(html).toContain('Model reasoning: mapping')
  })
})

// Pairs, not an object: engine.views.Ordered serialises it this way so jsonb
// keeps the order.
describe('Breakable', () => {
  it('gives a compound label a break opportunity after each slash', () => {
    const html = render(<Breakable>Channel/Medium/Platform</Breakable>)
    expect(html).toBe('Channel/<wbr/>Medium/<wbr/>Platform')
  })

  it('leaves an ordinary label alone', () => {
    expect(render(<Breakable>Vaccine hesitancy</Breakable>)).toBe('Vaccine hesitancy')
  })
})

describe('icons', () => {
  // Preact passes camelCase props through verbatim on an <svg> root, so
  // strokeLinecap there is dropped without an error and every icon quietly
  // loses its round caps and its stroke width.
  it('kebab-cases stroke attributes on the svg root so they survive', () => {
    const html = render(<Tick />)
    expect(html).toContain('stroke-linecap="round"')
    expect(html).toContain('stroke-width="1.7"')
    expect(html).not.toContain('strokeLinecap')
  })

  it('draws icon dots as circles, not zero-length paths that need a round cap', () => {
    // The ring and the bang's dot. Coordinates are free to move; what must not
    // come back is a dot drawn as a degenerate path, which renders as nothing
    // the moment a round cap is missing.
    const html = render(<Info />)
    expect(html.match(/<circle/g)).toHaveLength(2)
    expect(html).not.toMatch(/d="M([\d.]+) ([\d.]+) L\1 \2"/)
  })
})

describe('Chrome', () => {
  const signedInAs = (tokenParsed) => useAdapter({ tokenParsed })

  it('shows nobody when Keycloak is off, as in development', () => {
    useAdapter(null)
    expect(render(<Chrome />)).not.toContain('Sign out')
  })

  it('names the signed-in user and offers a way out', () => {
    signedInAs({ name: 'Adam Hamilton', email: 'adam@futureevidence.org' })
    const html = render(<Chrome />)
    expect(html).toContain('Adam Hamilton')
    expect(html).toContain('Sign out')
    // The email is the tooltip, not a second line of chrome.
    expect(html).toContain('title="adam@futureevidence.org"')
  })

  it('falls back to the username, then to the email', () => {
    signedInAs({ preferred_username: 'ahamilton' })
    expect(render(<Chrome />)).toContain('ahamilton')
    signedInAs({ email: 'adam@futureevidence.org' })
    expect(render(<Chrome />)).toContain('adam@futureevidence.org')
  })

  it('does not repeat the email as its own tooltip', () => {
    signedInAs({ email: 'adam@futureevidence.org' })
    expect(render(<Chrome />)).not.toContain('title="adam@futureevidence.org"')
  })

  it('stays out of the way when the token names nobody', () => {
    signedInAs({ sub: 'abc' })
    expect(render(<Chrome />)).not.toContain('Sign out')
  })

  it('offers a new question where a view asks for it', () => {
    useAdapter(null)
    expect(render(<Chrome onNewQuestion={() => {}} />)).toContain('Ask a new question')
  })

  // The session list already has the button in its own head, so the topbar
  // would be showing it twice.
  it('leaves the topbar alone where a view does not', () => {
    useAdapter(null)
    expect(render(<Chrome />)).not.toContain('Ask a new question')
  })
})

describe('disclaimer', () => {
  it('has copy in every section', () => {
    expect(render(<Disclaimer mode="review" />)).not.toContain('terms-todo')
  })

  it('names no community, being shown before one has been chosen', () => {
    // The per-session claim belongs to Scope, which knows which one was searched.
    const html = render(<Disclaimer mode="review" />)
    expect(html).toContain('One community within the broader evidence repository')
    expect(html).toContain('evidence-repository.org/"')
  })

  it('sends the reader to the policy for anything it does not summarise', () => {
    const html = render(<Disclaimer mode="review" />)
    expect(html).toContain('What we do with your data')
    expect(html).toContain('href="#/privacy"')
    // The surprising one: it leaves the building.
    expect(html).toContain('sent to an AI provider')
  })

  it('marks an unwritten destination rather than linking nowhere', () => {
    // A gap must read as a gap, not as text that happens to look ordinary.
    // Whether the feedback form is configured is a build input, so this covers
    // both shapes rather than whichever one this environment produces.
    const unset = render(<Link to={null}>Tell us</Link>)
    expect(unset).toContain('terms-unset')
    expect(unset).not.toContain('href')

    expect(render(<Link to="https://forms.example/x">Tell us</Link>)).toContain(
      'href="https://forms.example/x"',
    )
  })
})

describe('References', () => {
  const rows = [
    {
      destiny_id: 'aaa',
      stage: 'excluded',
      provenance: [{ mode: 'sparse', query: 'hpv uptake' }],
      screening: { include: false, reasoning: 'high-income only' },
      coordinate: null,
      mapping: null,
      evidence: { title: 'Barriers in Kenya', authors: ['Smith', 'Jones'], year: 2019 },
    },
    {
      destiny_id: 'bbb',
      stage: 'mapped',
      provenance: [],
      screening: { include: true, reasoning: 'reports uptake' },
      coordinate: { Setting: ['Urban'] },
      mapping: { dimensions_version: 1, reasoning: 'urban cohort' },
      evidence: null,
    },
  ]
  const page = (extra = {}) => ({
    items: rows,
    next: null,
    total: 2,
    matched: 2,
    buckets: [],
    decided: [],
    ...extra,
  })
  const table = (props = {}) =>
    render(<ReferenceTable page={page()} community="hpv" {...props} />)

  it('waits on a spinner rather than an empty table', () => {
    const html = render(<ReferenceTable page={null} community="hpv" loading />)
    expect(html).toContain('spinner')
    expect(html).not.toContain('ref-list')
  })

  it('swaps the rows for a spinner while the next page is on its way', () => {
    const html = table({
      page: page({ matched: 120, total: 120 }),
      pending: 'page',
      start: 100,
      hasPrevious: true,
    })
    expect(html).toContain('Fetching references')
    expect(html).not.toContain('ref-row')
    expect(html).toContain('101–120 of 120.')
    expect(html).toContain('Previous')
  })

  it('leaves the count blank while a new filter is on its way', () => {
    const html = table({ pending: 'filter' })
    expect(html).toContain('spinner')
    expect(html).not.toContain('ref-row')
    expect(html).not.toContain('All 2.')
  })

  it('shows a failed page turn in place of the rows', () => {
    const html = table({ pending: 'page', error: new Error('offline') })
    expect(html).toContain('offline')
    expect(html).not.toContain('ref-row')
  })

  it('keeps the reasoning behind the row, not in the collapsed list', () => {
    const html = table()
    expect(html).toContain('ref-list')
    expect(html).not.toContain('high-income only')
  })

  it('lists the page, with each title, authors and year', () => {
    const html = table()
    expect(html).toContain('Barriers in Kenya')
    expect(html).toContain('Smith et al.')
    expect(html).toContain('2019')
    expect(html).toContain('excluded')
    expect(html).toContain('mapped')
  })

  it('links each reference into the repository under its community', () => {
    expect(table({ community: 'ESEA' })).toContain('/esea/references/aaa')
  })

  it('names a reference the repository dropped rather than printing its id', () => {
    const html = table()
    expect(html).toContain('Untitled reference')
    expect(html).not.toContain('>bbb<')
  })

  it('reads a placed reference as included when the view is screening', () => {
    const html = table({
      view: 'screening',
      page: page({ buckets: [{ bucket: 'included', count: 1 }, { bucket: 'excluded', count: 1 }] }),
    })
    expect(html).toContain('Screening')
    expect(html).toContain('included')
    expect(html).not.toContain('>mapped<')
  })

  it('offers the server’s buckets with their counts', () => {
    const html = table({
      view: 'screening',
      page: page({ total: 4210, buckets: [{ bucket: 'included', count: 1032 }] }),
    })
    expect(html).toContain('>All<')
    expect(html).toContain('4210')
    expect(html).toContain('1032')
  })

  it('sits inside a step without a section rule of its own', () => {
    expect(table({ inset: true })).toContain('refs inset')
  })

  it('says what a cell selection narrowed the list to', () => {
    const html = table({
      page: page({ items: [rows[1]], matched: 1 }),
      cell: { key: 'k', label: 'Urban × Mortality', terms: [['Setting', 'Urban']] },
    })
    expect(html).toContain('1 of 2')
    expect(html).toContain('Urban × Mortality')
  })

  it('says where in a long list the page is, and offers the way on', () => {
    const html = table({
      page: page({ total: 4210, matched: 4210, next: 'bbb' }),
      start: 50,
      hasPrevious: true,
      hasNext: true,
    })
    expect(html).toContain('51–52 of 4,210.')
    expect(html).toContain('Previous')
    expect(html).toContain('Next')
    expect(html).not.toMatch(/disabled[^>]*>‹ Previous/)
  })

  it('offers no way back from the first page', () => {
    const html = table({ page: page({ total: 120, matched: 120, next: 'bbb' }), hasNext: true })
    expect(html).toContain('1–2 of 120.')
    expect(html).toMatch(/disabled[^>]*>‹ Previous/)
  })

  it('has no pager when everything fits on one page', () => {
    const html = table()
    expect(html).toContain('All 2.')
    expect(html).not.toContain('pager')
  })

  it('says which model decided the view, and whether it was a dedicated one', () => {
    const html = table({
      page: page({ decided: [{ model: 'gpt-6-luna', dedicated: true }] }),
    })
    expect(html).toContain('Decided by gpt-6-luna · dedicated decision model')
    expect(html).not.toContain('fallback')
  })

  it('flags the chat model standing in for a decision model', () => {
    const html = table({ page: page({ decided: [{ model: 'gpt-chat', dedicated: false }] }) })
    expect(html).toContain('Decided by gpt-chat · chat model (no decision model configured')
    expect(html).toContain('refs-decided fallback')
  })

  describe('a row’s detail', () => {
    const reference = {
      destiny_id: 'bbb',
      provenance: [{ mode: 'sparse', query: 'hpv uptake' }],
      screening: { include: true, reasoning: 'reports uptake' },
      coordinate: { Setting: ['Urban'] },
      mapping: { reasoning: 'urban cohort' },
      evidence: { title: 'Uptake in Nairobi' },
    }

    it('keeps to the reasoning the view is about', () => {
      const screening = render(
        <Why reference={reference} shows={['screening', 'found']} />,
      )
      expect(screening).toContain('reports uptake')
      expect(screening).not.toContain('urban cohort')
      expect(screening).toContain('hpv uptake')

      const mapping = render(
        <Why reference={reference} shows={['mapping', 'coordinate']} />,
      )
      expect(mapping).toContain('urban cohort')
      expect(mapping).toContain('Urban')
      expect(mapping).not.toContain('reports uptake')
    })

    it('names the model behind each reasoning, and its kind', () => {
      const html = render(
        <Why
          reference={{
            ...reference,
            screening: { ...reference.screening, model: 'gpt-6-luna', dedicated: true },
            mapping: { ...reference.mapping, model: 'gpt-chat', dedicated: false },
          }}
        />,
      )
      expect(html).toContain('Model reasoning: inclusion · gpt-6-luna (decision model)')
      expect(html).toContain('Model reasoning: mapping · gpt-chat (chat model)')
    })

    it('claims no model reasoning where screening was skipped', () => {
      const skipped = { ...reference, screening: { include: true, by: 'user', reasoning: 'no criteria' } }
      const html = render(<Why reference={skipped} shows={['screening']} />)
      expect(html).toContain('Not screened')
      expect(html).not.toContain('Model reasoning')
    })

    it('names no model on a record that never stored one', () => {
      const html = render(<Why reference={reference} shows={['screening']} />)
      expect(html).toContain('Model reasoning: inclusion<')
    })

    it('shows the lot where the whole pipeline is on display', () => {
      const html = render(<Why reference={reference} />)
      expect(html).toContain('reports uptake')
      expect(html).toContain('urban cohort')
      expect(html).toContain('hpv uptake')
    })
  })

  describe('a step’s own table', () => {
    const refs = { sessionId: 's1', community: 'hpv', stamp: '', enabled: true }

    it('reads each step through its own server view', () => {
      expect(stepReferences('screen_evidence', refs).props.view).toBe('screening')
      expect(stepReferences('generate_map', refs).props.view).toBe('mapping')
      expect(stepReferences('retrieve_concept_evidence', refs).props.view).toBe('taxonomy')
    })

    it('waits for the step to finish before offering a reason for a gap', () => {
      expect(stepReferences('generate_map', refs, 'running').props.reason).toBe(null)
      expect(stepReferences('generate_map', refs, 'done').props.reason).toBeTypeOf('function')
    })

    it('gives a step with no table nothing, and hides an empty one once it loads', () => {
      expect(stepReferences('enhance_sparse_query', refs)).toBeNull()
      expect(stepReferences('screen_evidence', refs).props.hideEmpty).toBe(true)
    })

    it('says the references are coming before the first page arrives', () => {
      const html = render(stepReferences('screen_evidence', refs))
      expect(html).toContain('spinner')
    })
  })
})

describe('paging', () => {
  it('pushes the page’s next on the way forward, and pops it on the way back', () => {
    const first = pager([null], { next: 'id-50' }, 50)
    expect(first).toMatchObject({ start: 0, hasPrevious: false, hasNext: true })
    const stack = first.forward()
    expect(stack).toEqual([null, 'id-50'])

    const second = pager(stack, { next: null }, 50)
    expect(second).toMatchObject({ start: 50, hasPrevious: true, hasNext: false })
    expect(second.forward()).toEqual(stack)
    expect(second.back()).toEqual([null])
  })

  it('cannot move on from a page that has not arrived', () => {
    expect(pager([null], null).hasNext).toBe(false)
    expect(pager([null], null).forward()).toEqual([null])
  })
})

describe('Fork', () => {
  it('says it makes a new session, not that it edits this one', () => {
    const html = render(<ForkButton onFork={() => {}} />)
    expect(html).toContain('Answer differently in a new session')
  })

  it('offers a fork per question when a step asked several', () => {
    const html = render(
      <Questions
        onFork={() => {}}
        decisions={[
          { id: 'a', key: 'clarify:2', prompt: 'first?', options: [], answer: [] },
          { id: 'b', key: 'clarify:4', prompt: 'second?', options: [], answer: [] },
        ]}
      />,
    )
    expect(html.match(/Answer differently in a new session/g)).toHaveLength(2)
    expect(html).toContain('>none<')
  })

  it('says what it will do before it does it', () => {
    const html = render(
      <ForkConfirm
        question="Which of these criteria should we apply?"
        onConfirm={() => {}}
        onCancel={() => {}}
      />,
    )
    expect(html).toContain('creates a new session from this point')
    // Names the question, so forking the second of several is unambiguous.
    expect(html).toContain('Which of these criteria should we apply?')
    expect(html).toContain('Cancel')
  })
})

describe('Sessions', () => {
  const session = (extra = {}) => ({
    id: 'a',
    question: 'Does X affect Y?',
    community: 'hpv',
    created_at: '2026-09-02T00:00:00Z',
    forked_from_id: null,
    ...extra,
  })

  it('marks forks and leaves originals alone', () => {
    const plain = render(<Sessions sessions={[session()]} onOpen={() => {}} onNew={() => {}} />)
    const forked = render(
      <Sessions sessions={[session({ forked_from_id: 'b' })]} onOpen={() => {}} onNew={() => {}} />,
    )
    expect(plain).not.toContain('fork-mark')
    expect(forked).toContain('fork-mark')
  })
})

describe('Suggest again', () => {
  const row = (extra = {}) => ({
    type: 'enhance_sparse_query',
    title: 'Draft search queries',
    state: 'ask',
    questions: [],
    operation: { id: 'op', decisions: [], pending_questions: [] },
    ...extra,
  })

  it('offers regeneration on a step that suggests', () => {
    const html = render(
      <Body row={row({ regenerate: true })} artifact={() => null} refs={{}} onAnswer={() => {}} />,
    )
    expect(html).toContain('Suggest again')
  })

  it('lets the query step steer its next suggestion', () => {
    const nudges = [
      { value: 'recall', label: 'Higher recall' },
      { value: 'precision', label: 'Higher precision' },
    ]
    const html = render(
      <Body row={row({ regenerate: true, nudges })} artifact={() => null} refs={{}} onAnswer={() => {}} />,
    )
    expect(html).toContain('Higher recall')
    expect(html).toContain('Higher precision')
    expect(html).toMatch(/aria-pressed="true"[^>]*>Start fresh</)
    expect(html).toContain('title="A new suggestion from scratch')
    // Said in full, not only on hover.
    expect(html).toContain('>A new suggestion from scratch, without steering and without the last one.<')

    const steered = row({
      regenerate: true,
      nudges,
      operation: { id: 'op', decisions: [], pending_questions: [], params: { regenerate: true, nudge: 'recall' } },
    })
    expect(render(<Body row={steered} artifact={() => null} refs={{}} onAnswer={() => {}} />)).toContain(
      'Suggested for higher recall.',
    )
  })

  it('offers no steer on a step without one', () => {
    const html = render(
      <Body row={row({ type: 'generate_screening_criteria', regenerate: true })} artifact={() => null} refs={{}} onAnswer={() => {}} />,
    )
    expect(html).toContain('Suggest again')
    expect(html).not.toContain('Higher recall')
  })

  it('does not offer it on a step that does not', () => {
    const html = render(<Body row={row()} artifact={() => null} refs={{}} onAnswer={() => {}} />)
    expect(html).not.toContain('Suggest again')
  })
})

describe('Questions', () => {
  const decision = (key, prompt, chosen) => ({
    id: key,
    key,
    prompt,
    options: [
      { id: '0', label: 'Detection', value: { option: 'Detection' } },
      { id: '1', label: 'None of these', value: { option: 'None of these' } },
    ],
    answer: chosen,
  })

  const two = [
    decision('clarify:2', 'Which strategies?', [{ option: 'None of these' }]),
    decision('clarify:4', 'Which aspects?', [{ option: 'Detection' }]),
  ]

  it('shows each question, what was chosen, and why it was asked', () => {
    const html = render(
      <Questions decisions={two} trajectory={[['thought_2', 'narrowing the scheme']]} onFork={() => {}} />,
    )
    expect(html).toContain('Which strategies?')
    expect(html).toContain('None of these')
    // The thought behind the question, read out of the trajectory by its key.
    expect(html).toContain('narrowing the scheme')
  })

  it('has nothing to say about a step that answered nothing', () => {
    expect(render(<Questions decisions={[]} onFork={() => {}} />)).toBe('')
  })
})

describe('CopyLink', () => {
  it('names the address it would copy, so the click is not a guess', () => {
    const html = render(<CopyLink href="https://mapper.example/#/session/abc" />)
    expect(html).toContain('Copy link')
    expect(html).toContain('https://mapper.example/#/session/abc')
  })
})


describe('why a reference is not on the map', () => {
  const included = {
    destiny_id: 'c',
    stage: 'included',
    provenance: [],
    screening: { include: true },
    coordinate: null,
    mapping: null,
    evidence: { title: 'A trial' },
  }

  it('tells the reference why it is not there', () => {
    const html = render(
      <Why
        reference={included}
        filterGroups={[]}
        shows={['mapping', 'coordinate']}
        reason={(reference) => unplacedBecause(reference, 'suggested')}
      />,
    )
    expect(html).toContain('Not on the map')
    expect(html).toContain(UNPLACED.unplaced)
  })

  it('says nothing about a reference that was placed', () => {
    const mapped = { ...included, stage: 'mapped', coordinate: { Setting: ['Urban'] } }
    const html = render(
      <Why
        reference={mapped}
        filterGroups={[]}
        shows={['mapping', 'coordinate']}
        reason={(reference) => unplacedBecause(reference, 'suggested')}
      />,
    )
    expect(html).not.toContain('Not on the map')
  })
})

describe('Privacy', () => {
  const html = () => render(<Privacy onBack={() => {}} />)

  it('carries the parts a reader has to be able to find', () => {
    const page = html()
    expect(page).toContain('Veritas Health Innovation Ltd')
    expect(page).toContain('privacy@futureevidence.org')
    // Section 4 is a table; the others are prose we would not notice losing.
    expect(page).toContain('Legal basis (GDPR)')
    expect(page).toContain('Legitimate interests')
    for (const n of [1, 5, 9, 13]) expect(page).toContain(`${n}. `)
  })

  it('is dated, rather than carrying the placeholder from the source', () => {
    expect(html()).not.toContain('[DATE]')
    expect(html()).toContain('8 September 2026')
  })
})
