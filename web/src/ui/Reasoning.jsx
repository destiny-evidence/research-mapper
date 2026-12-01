/**
 * Model-authored prose.
 *
 * Agents' reasoning arrives as numbered thoughts, one a line ("1. **Planning** I
 * need to..."), and models mark headings in **bold**. Those two bits of markdown
 * are drawn; everything else stays the model's text.
 */
export function Reasoning({ text, label = "Model reasoning" }) {
  if (!text) return null;
  const { intro, steps } = parseReasoning(text);
  return (
    <div class="reasoning">
      <div class="reasoning-head lab">{label}</div>
      <div class="reasoning-text">
        {intro.map((line, i) => (
          <p key={i}>{inline(line)}</p>
        ))}
        {steps.length ? (
          <ol class="reasoning-steps">
            {steps.map((step, i) => (
              <li key={i}>
                {step.title ? (
                  <div class="reasoning-title">{inline(step.title)}</div>
                ) : null}
                {step.lines.map((line, j) => (
                  <p key={j}>{inline(line)}</p>
                ))}
              </li>
            ))}
          </ol>
        ) : null}
      </div>
    </div>
  );
}

const NUMBERED = /^\d+\.\s+(.*)$/;
const HEADED = /^\*\*(.+?)\*\*\s*(.*)$/;

/**
 * Lines before the first numbered one, then each numbered thought with its title
 * (a leading bold phrase) split from its text. Lines after a numbered one, up to
 * the next, belong to it.
 */
export function parseReasoning(text) {
  const intro = [];
  const steps = [];
  for (const raw of String(text).split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const numbered = line.match(NUMBERED);
    if (numbered) {
      steps.push(headed(numbered[1]));
    } else if (steps.length) {
      const step = steps[steps.length - 1];
      // A thought that is only a bold heading so far takes its text from the next line.
      if (!step.title && !step.lines.length) Object.assign(step, headed(line));
      else step.lines.push(line);
    } else {
      intro.push(line);
    }
  }
  return { intro, steps };
}

export function headed(line) {
  const match = line.match(HEADED);
  if (!match) return { title: null, lines: [line] };
  return { title: match[1], lines: match[2] ? [match[2]] : [] };
}

/** **bold** spans as <strong>, the rest as text. */
export function inline(text) {
  return String(text)
    .split(/\*\*(.+?)\*\*/)
    .map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}
