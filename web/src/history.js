import { useState } from "preact/hooks";

/**
 * An editor's value with the steps that led to it, so a person can undo a
 * change or return to what they started from.
 *
 * Only changes worth undoing are recorded: removing, adding, switching a
 * choice, resetting. Typing isn't, as a text box undoes its own typing and
 * undo would otherwise step back a character at a time. Each step keeps the
 * value as it stood, typing included, so undoing a removal brings the row
 * back as it was.
 */

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

export const start = (value) => ({ value, past: [] });

/** Replace the value, without a step to undo. */
export const replace = (history, next) => ({
  ...history,
  value: typeof next === "function" ? next(history.value) : next,
});

/** Replace the value, keeping the one it replaces under `label`. */
export const record = (history, next, label) => ({
  value: typeof next === "function" ? next(history.value) : next,
  past: [...history.past, { value: history.value, label }],
});

/** Back one recorded step; nothing to undo leaves it as it is. */
export const undo = (history) =>
  history.past.length
    ? { value: history.past.at(-1).value, past: history.past.slice(0, -1) }
    : history;

/** Back to `original`, as a step of its own so it too can be undone. */
export const reset = (history, original) =>
  same(history.value, original) ? history : record(history, original, "reset");

export const lastStep = (history) => history.past.at(-1)?.label ?? null;

/**
 * `initial` is what the step suggested, taken once. `compare` picks what
 * counts as a change, for editors that keep display state on their rows.
 */
export function useEdits(initial, compare = (value) => value) {
  const [original] = useState(initial);
  const [history, setHistory] = useState(() => start(original));
  return {
    value: history.value,
    original,
    set: (next) => setHistory((current) => replace(current, next)),
    change: (next, label) =>
      setHistory((current) => record(current, next, label)),
    undo: () => setHistory(undo),
    reset: () => setHistory((current) => reset(current, original)),
    canUndo: history.past.length > 0,
    undoLabel: lastStep(history),
    changed: !same(compare(history.value), compare(original)),
  };
}
