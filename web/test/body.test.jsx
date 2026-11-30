import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { Body } from '../src/ui/Session.jsx'

const noop = () => {}
const row = (extra) => ({ type: 'screen_evidence', state: 'done', questions: [], ...extra })

describe('step body', () => {
  it('offers a retry and shows the error a failed operation carries', () => {
    const html = render(
      <Body
        row={row({
          state: 'failed',
          operation: { id: 'o1', error: { message: 'vocabulary fetch returned 503' } },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('vocabulary fetch returned 503')
    expect(html).toContain('Retry')
  })

  it('asks every open question, not just the first', () => {
    const questions = [
      { id: 1, key: 'barrier', type: 'edit_list', prompt: 'Edit the subtopics of Barrier.', options: [], constraints: { min: 1, allow_new: true } },
      { id: 2, key: 'setting', type: 'edit_list', prompt: 'Edit the subtopics of Setting.', options: [], constraints: { min: 1, allow_new: true } },
    ]
    const html = render(
      <Body
        row={row({
          type: 'generate_map_subtopics',
          state: 'ask',
          questions,
          operation: { id: 'o2', decisions: [...questions, { id: 3, answer: [{}] }] },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Edit the subtopics of Barrier.')
    expect(html).toContain('Edit the subtopics of Setting.')
    expect(html).toContain('1 of 3 saved')
  })

  it('keeps an answered question forkable while the step asks the next one', () => {
    const answered = { id: 3, key: 'clarify:2', prompt: 'Which strategies?', options: [], answer: [{ option: 'Detection' }] }
    const open = { id: 4, key: 'clarify:5', type: 'select_many', prompt: 'Which aspects?', options: [], constraints: {} }
    const html = render(
      <Body
        row={row({
          type: 'generate_concept_filters',
          state: 'ask',
          questions: [open],
          operation: { id: 'o9', decisions: [answered, open] },
        })}
        artifact={() => null}
        forkable={[answered]}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Which aspects?')
    // Changing a settled answer is a fork, so the question has to stay in view.
    expect(html).toContain('Which strategies?')
    expect(html).toContain('Answer differently in a new session')
  })

  it('numbers nothing when a step only ever asked one thing', () => {
    const answered = { id: 5, key: 'select_queries', prompt: 'Which searches?', options: [], answer: [{ query: 'a' }] }
    const html = render(
      <Body
        row={row({ type: 'enhance_sparse_query', operation: { id: 'o10', decisions: [answered] } })}
        artifact={() => null}
        forkable={[answered]}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Which searches?')
    expect(html).toContain('Answer differently in a new session')
    expect(html).not.toContain('question-n')
  })

  it('shows the suggestions’ reasoning while the amounts are being chosen', () => {
    const questions = [
      {
        id: 1,
        key: 'choose_amounts',
        type: 'amounts',
        prompt: 'How many of each search’s results?',
        options: [{ id: '0', label: 'hpv', value: { query: 'hpv', total: 900, amount: 200, rationale: 'core' } }],
        constraints: { min: 1, unique: 'query', allow_new: true, max_amount: 10000 },
      },
    ]
    const html = render(
      <Body
        row={row({
          type: 'enhance_sparse_query',
          state: 'ask',
          questions,
          operation: { id: 'o7', decisions: questions },
        })}
        refs={{ sessionId: 's1' }}
        artifact={(type) =>
          type === 'suggested_search_queries' ? { reasoning: 'One search per barrier family.' } : null
        }
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Matches 900')
    expect(html).toContain('Retrieve up to 200')
    expect(html).toContain('One search per barrier family.')
  })

  it('shows the kept searches against the suggestions once drafting is done', () => {
    const suggested = {
      queries: [
        { query: 'a', total: 50, amount: 20 },
        { query: 'b', total: 9, amount: 9 },
      ],
      reasoning: 'One search per family.',
    }
    const chosen = { queries: [{ query: 'a', total: 1500, amount: 300 }, { query: 'c', total: 4, amount: 4 }] }
    const html = render(
      <Body
        row={row({ type: 'enhance_sparse_query', operation: { id: 'o3' } })}
        artifact={(type) => ({ suggested_search_queries: suggested, search_queries: chosen })[type] ?? null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('take 300 of 1,500 matches')
    expect(html).toContain('suggested 20')
    expect(html).toContain('you added')
    expect(html).toContain('you removed')
    expect(html).toContain('Model reasoning')
  })

  it('shows what each search brought in once retrieval is done', () => {
    const summary = {
      queries: [
        { query: 'hpv AND uptake', total: 1500, amount: 300, retrieved: 300, unique: 260, failed: false },
        { query: 'hpv AND refusal', total: 90, amount: 90, retrieved: 0, unique: 0, failed: true },
      ],
      requested: 390,
      retrieved: 300,
      distinct: 300,
      duplicates: 0,
      new: 300,
      failed: 1,
    }
    const html = render(
      <Body
        row={row({ type: 'retrieve_sparse_evidence', operation: { id: 'o4', result: { references: 300 } } })}
        artifact={(type) => (type === 'retrieval_summary' ? summary : null)}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Only this search')
    expect(html).toContain('260')
    expect(html).toContain('failed')
    expect(html).toContain('390 requested · 300 returned · 300 distinct · 1 search failed')
  })

  it('shows a working bar and no counter when a step has nothing to count', () => {
    const html = render(
      <Body
        row={row({
          type: 'enhance_sparse_query',
          state: 'running',
          operation: { id: 'o5', status: 'running', progress: { done: 0, total: null, failed: 0 } },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('bar working')
    expect(html).toContain('Thinking')
    expect(html).not.toContain('class="counts"')
  })

  it('counts only once there is a total to count against', () => {
    const html = render(
      <Body
        row={row({
          state: 'running',
          operation: { id: 'o6', status: 'running', progress: { done: 254, total: 530, failed: 3 } },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('254 of 530')
    expect(html).toContain('3 failed')
    expect(html).not.toContain('bar working')
  })

  it('shows what a step produced even when it has no artifact to render', () => {
    const html = render(
      <Body
        row={row({
          type: 'screen_evidence',
          operation: { id: 'o8', result: { screened: 530, included: 94, failed: 3, version: 2 } },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('screened')
    expect(html).toContain('530')
    // version is plumbing, not a result
    expect(html).not.toContain('version')
  })

  it('falls back to the suggestion when the step never captured its reasoning', () => {
    // generate_map_subtopics writes Dimensions without a reasoning field.
    const html = render(
      <Body
        row={row({ type: 'generate_map_subtopics', operation: { id: 'o9', result: {} } })}
        artifact={(type) =>
          type === 'dimensions'
            ? { dimensions: [{ name: 'Barrier', description: '', subtopics: [] }], reasoning: '' }
            : type === 'suggested_dimension_subtopics'
              ? { reasoning: 'Three dimensions that cut across each other.' }
              : null
        }
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Three dimensions that cut across each other.')
  })

  it('offers both ways to build the map, each with why you would pick it', () => {
    const decision = {
      id: 1,
      key: 'map_style',
      type: 'select_one',
      prompt: 'How should the map be built?',
      options: [
        {
          id: 'suggested',
          label: 'Let it suggest dimensions',
          detail: 'The agent proposes three novel axes.',
          value: { style: 'suggested' },
        },
        {
          id: 'taxonomy',
          label: "Use the taxonomy's own schemes",
          detail: 'References are placed by their existing coded values.',
          value: { style: 'taxonomy' },
        },
      ],
      constraints: { min: 1, max: 1 },
    }
    const html = render(
      <Body
        row={row({
          type: 'choose_map_style',
          state: 'ask',
          questions: [decision],
          operation: { id: 'o1', decisions: [decision] },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Let it suggest dimensions')
    expect(html).toContain('The agent proposes three novel axes.')
    expect(html).toContain('Use the taxonomy')
    expect(html).toContain('References are placed by their existing coded values.')
  })

  it('offers the other approach when a mapping step fails, since retrying will not help', () => {
    const html = render(
      <Body
        row={row({
          type: 'generate_taxonomy_map',
          state: 'failed',
          operation: { id: 'o10', error: { message: 'annotated against 1 taxonomy scheme(s)' } },
        })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('annotated against 1 taxonomy scheme(s)')
    expect(html).toContain('Retry')
    expect(html).toContain('Let it suggest dimensions')
  })

  it('offers no such switch when an ordinary step fails', () => {
    const html = render(
      <Body
        row={row({ state: 'failed', operation: { id: 'o11', error: { message: 'boom' } } })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )
    expect(html).toContain('Retry')
    expect(html).not.toContain('taxonomy')
  })

  it('gives a step that moves references its table while it is still moving them', () => {
    const html = render(
      <Body
        row={row({
          state: 'running',
          operation: { id: 'o12', status: 'running', progress: { done: 1, total: 2 } },
        })}
        artifact={() => null}
        refs={{ sessionId: 's1', community: 'hpv', stamp: 'screen_evidence:running:1', enabled: true }}
        onAnswer={noop}
      />,
    )
    // Its first page is fetched once it mounts; until then it says it's coming.
    expect(html).toContain('Fetching references')
  })

  it('says so plainly when a completed step has nothing to show', () => {
    const html = render(
      <Body row={row({ type: 'retrieve_sparse_evidence', operation: { id: 'o4' } })} artifact={() => null} onAnswer={noop} />,
    )
    expect(html).toContain('Nothing to show')
  })
})

describe('edit list', () => {
  const decision = (options) => ({
    id: 1,
    key: 'dimensions',
    type: 'edit_list',
    prompt: 'Edit the dimensions.',
    options,
    constraints: { min: 1, allow_new: true },
  })

  const untouched = (options) =>
    render(
      <Body
        row={row({ state: 'ask', type: 'generate_map_dimensions', operation: { id: 'o1', decisions: [] }, questions: [decision(options)] })}
        artifact={() => null}
        onAnswer={noop}
      />,
    )

  it('names accepting the model list as its own act rather than calling it a save', () => {
    const html = untouched([{ id: 'a', value: { name: 'Setting' } }, { id: 'b', value: { name: 'Channel' } }])
    expect(html).toContain('Accept all 2')
    expect(html).not.toContain('>Save<')
  })
})

describe('edit list rationale', () => {
  const withDescriptions = render(
    <Body
      row={row({
        state: 'ask',
        type: 'generate_map_dimensions',
        operation: { id: 'o1', decisions: [] },
        questions: [{
          id: 1,
          key: 'dimensions',
          type: 'edit_list',
          prompt: 'Edit the dimensions.',
          options: [{ id: 'a', value: { name: 'Setting', description: 'Where the study took place.' } }],
          constraints: { min: 1, allow_new: true },
        }],
      })}
      artifact={() => null}
      onAnswer={noop}
    />,
  )

  it("shows each item's own rationale where the choice is made", () => {
    expect(withDescriptions).toContain('Setting')
    expect(withDescriptions).toContain('Where the study took place.')
  })
})

describe('result counts', () => {
  const html = render(
    <Body
      row={row({ state: 'done', type: 'retrieve_sparse_evidence', operation: { result: { queries: 4, failed: 1, references: 212 } } })}
      artifact={() => null}
      onAnswer={noop}
    />,
  )

  it('reads what the step produced before what went wrong with it', () => {
    expect(html.indexOf('references')).toBeLessThan(html.indexOf('failed'))
  })

  it('marks the failure count as a problem rather than a plain number', () => {
    expect(html).toContain('class="bad"')
  })
})
