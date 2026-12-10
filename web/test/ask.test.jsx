import { describe, expect, it } from 'vitest'
import render from 'preact-render-to-string'
import { EditList, repeated } from '../src/ui/Ask.jsx'

const noop = () => {}

const subtopics = (...names) =>
  names.map((name) => ({ id: name, label: name, value: { name, description: '' } }))

describe('repeated', () => {
  it('lists the values more than one item shares, once each, sorted', () => {
    const items = [{ name: 'School' }, { name: 'Clinic' }, { name: 'School' }, { name: 'Clinic' }]
    expect(repeated(items, 'name')).toEqual(['Clinic', 'School'])
  })

  it('is empty when every value differs', () => {
    expect(repeated([{ name: 'School' }, { name: 'Clinic' }], 'name')).toEqual([])
  })
})

describe('EditList', () => {
  const decision = (options) => ({
    type: 'edit_list',
    options,
    constraints: { min: 2, allow_new: true, unique: 'name' },
  })

  it('starts with nothing to undo or reset', () => {
    const html = render(<EditList decision={decision(subtopics('A', 'B'))} onAnswer={noop} saving={false} />)
    expect(html).toMatch(/<button[^>]*disabled[^>]*>Undo</)
    expect(html).toMatch(/<button[^>]*disabled[^>]*>Reset to suggested</)
  })

  it('offers no add row once the list holds its most, and says why', () => {
    const capped = { ...decision(subtopics('A', 'B', 'C')), constraints: { min: 3, max: 3, allow_new: true } }
    const html = render(<EditList decision={capped} onAnswer={noop} saving={false} />)
    expect(html).not.toContain('edit-new')
    expect(html).toContain('At most 3: remove one before adding another.')
  })

  it('offers the add row below its most, and always without one', () => {
    const below = { ...decision(subtopics('A', 'B')), constraints: { min: 2, max: 3, allow_new: true } }
    const html = render(<EditList decision={below} onAnswer={noop} saving={false} />)
    expect(html).toContain('edit-new')
    expect(html).not.toContain('At most')
    const uncapped = render(<EditList decision={decision(subtopics('A', 'B', 'C', 'D'))} onAnswer={noop} saving={false} />)
    expect(uncapped).toContain('edit-new')
  })

  it('refuses to save names that repeat, and says which', () => {
    const html = render(
      <EditList decision={decision(subtopics('School', 'Clinic', 'School'))} onAnswer={noop} saving={false} />,
    )
    expect(html).toContain('names must be unique: School')
    expect(html).toMatch(/<button class="btn" disabled/)
  })

  it('saves distinct names', () => {
    const html = render(
      <EditList decision={decision(subtopics('School', 'Clinic'))} onAnswer={noop} saving={false} />,
    )
    expect(html).not.toContain('must be unique')
    expect(html).not.toMatch(/<button class="btn" disabled/)
  })

  it('edits each item in place, not only adding and removing', () => {
    const html = render(
      <EditList decision={decision(subtopics('School', 'Clinic'))} onAnswer={noop} saving={false} />,
    )
    expect(html).toContain('value="School"')
    expect(html).toContain('aria-label="remove School"')
    expect(html).toContain('Accept all 2')
  })

  const criteria = (...items) => ({
    type: 'edit_list',
    options: items.map(([criterion_type, description], i) => ({
      id: String(i),
      label: description,
      value: { criterion_type, description },
    })),
    constraints: {
      min: 1,
      allow_new: true,
      unique: 'description',
      choices: { criterion_type: ['inclusion', 'exclusion'] },
    },
  })

  it('edits screening criteria, which have a type and no name', () => {
    const html = render(
      <EditList
        decision={criteria(['inclusion', 'peer reviewed'], ['exclusion', 'animal studies'])}
        onAnswer={noop}
        saving={false}
      />,
    )
    expect(html).toMatch(/<textarea[^>]*>peer reviewed<\/textarea>/)
    expect(html).toContain('aria-label="criterion type"')
    expect(html).toMatch(/<option selected[^>]*value="exclusion"|<option value="exclusion"[^>]*selected/)
    expect(html).toContain('aria-label="remove animal studies"')
    expect(html).not.toContain('aria-label="name"')
    expect(html).not.toMatch(/<button class="btn" disabled/)
  })

  it('says what saving no criteria does', () => {
    const none = criteria()
    none.constraints = { ...none.constraints, min: 0, empty: 'Include all 12 references without screening' }
    const html = render(<EditList decision={none} onAnswer={noop} saving={false} />)
    expect(html).toContain('Include all 12 references without screening')
    expect(html).not.toMatch(/<button class="btn" disabled/)
  })

  it('offers to skip in one click, only where an empty list means something', () => {
    const some = criteria(['inclusion', 'peer reviewed'])
    const skip = 'Include all 12 references without screening'
    const without = render(<EditList decision={some} onAnswer={noop} saving={false} />)
    expect(without).not.toContain(skip)

    some.constraints = { ...some.constraints, min: 0, empty: skip }
    const html = render(<EditList decision={some} onAnswer={noop} saving={false} />)
    expect(html).toContain('Accept all 1')
    expect(html).toContain(skip)
  })

  it('will not save a criterion left blank', () => {
    const html = render(
      <EditList decision={criteria(['inclusion', ''])} onAnswer={noop} saving={false} />,
    )
    expect(html).toContain('fill in or remove the blank description')
    expect(html).toMatch(/<button class="btn" disabled/)
  })
})
