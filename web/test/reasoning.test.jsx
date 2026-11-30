import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { parseReasoning, Reasoning } from '../src/ui/Reasoning.jsx'

const AGENT =
  "1. **Planning Lucene Searches** I need to formulate distinct outcomes.\n" +
  "2. **Refining climate queries** I need to create queries.\nMaybe narrow it to 80."

describe('reasoning', () => {
  it('splits numbered thoughts and their bold titles', () => {
    expect(parseReasoning(AGENT)).toEqual({
      intro: [],
      steps: [
        { title: 'Planning Lucene Searches', lines: ['I need to formulate distinct outcomes.'] },
        { title: 'Refining climate queries', lines: ['I need to create queries.', 'Maybe narrow it to 80.'] },
      ],
    })
  })

  it('takes a thought’s text from the line after a title on its own', () => {
    expect(parseReasoning('1. **Planning**\n\nI need a query.').steps).toEqual([
      { title: 'Planning', lines: ['I need a query.'] },
    ])
  })

  it('keeps plain prose as paragraphs, with no list', () => {
    const html = render(<Reasoning text={'One search per family.\nThen narrow.'} />)
    expect(html).toContain('<p>One search per family.</p><p>Then narrow.</p>')
    expect(html).not.toContain('<ol')
  })

  it('draws the titles in bold instead of showing the asterisks', () => {
    const html = render(<Reasoning text={AGENT} />)
    expect(html).toContain('<ol class="reasoning-steps">')
    expect(html).toContain('<div class="reasoning-title">Planning Lucene Searches</div>')
    expect(html).not.toContain('**')
  })

  it('bolds a phrase inside a line too', () => {
    expect(render(<Reasoning text="Included: **meets** criteria" />)).toContain(
      'Included: <strong>meets</strong> criteria',
    )
  })
})
