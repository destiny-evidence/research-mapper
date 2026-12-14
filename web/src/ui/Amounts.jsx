import { useEffect, useRef, useState } from "preact/hooks";
import * as api from "../api.js";
import { useEdits } from "../history.js";
import { Plus, Remove, Spinner } from "./Icons.jsx";
import { Undo } from "./Undo.jsx";

const fmt = new Intl.NumberFormat();

// Roughly the lines a query takes, for browsers that can't size a box to its text.
export const queryRows = (text) =>
  Math.max(2, Math.ceil((text?.length ?? 0) / 70));

// Enter runs the search, as a query is one line however long; Shift+Enter
// still breaks a line, for laying out a long one.
const onEnter = (run) => (event) => {
  if (event.key !== "Enter" || event.shiftKey) return;
  event.preventDefault();
  run();
};

// What the editor keeps on a row for itself, never sent as part of the answer.
const LOCAL = ["preview", "error", "running", "open"];

/** How many of a row's matches can be retrieved, or null until it has been run. */
export const retrievableOf = (row, max) =>
  row.total == null ? null : Math.min(row.total, max ?? row.total);

/** A typed amount as a whole number between 0 and what the row can reach. */
export function clampAmount(value, row, max) {
  const n = Math.floor(Number(value));
  if (!Number.isFinite(n) || n < 0) return 0;
  const cap = retrievableOf(row, max);
  return cap == null ? n : Math.min(n, cap);
}

/** The rows as the answer sends them: their own fields, none of the editor's. */
export const answerOf = (rows) =>
  rows.map((row) =>
    Object.fromEntries(
      Object.entries(row).filter(([key]) => !LOCAL.includes(key)),
    ),
  );

/** What stops the answer being sent, or null when it can be. */
export function blockedBy(rows, constraints = {}) {
  const min = constraints.min ?? 0;
  const max = constraints.max_amount;
  if (rows.length < min) return `add at least ${min}`;
  if (rows.some((row) => row.running)) return "waiting for a search";
  if (rows.some((row) => row.total == null)) return "run every search first";
  const key = constraints.unique;
  if (key) {
    const values = rows.map((row) => row[key]);
    if (values.some((value, i) => values.indexOf(value) !== i))
      return "a search appears twice";
  }
  if (rows.some((row) => row.amount > retrievableOf(row, max)))
    return "an amount is more than its search can retrieve";
  return null;
}

const requested = (rows) =>
  rows.reduce((sum, row) => sum + (Number(row.amount) || 0), 0);

/**
 * How many of each search's results to take forward. With `allow_new`, searches
 * can be edited, removed and added, and each is run for its total and first page
 * before it can be sent.
 */
export function Amounts({ decision, onAnswer, saving, sessionId, offer }) {
  const constraints = decision.constraints ?? {};
  const max = constraints.max_amount;
  const editable = Boolean(constraints.allow_new);
  const field = constraints.unique ?? constraints.match ?? "query";
  const edits = useEdits(
    () => decision.options.map((option) => ({ ...option.value })),
    answerOf,
  );
  const rows = edits.value;
  // Results and typing land without a step to undo; removing and adding record one.
  const setRows = edits.set;
  const [draft, setDraft] = useState({
    text: editable ? (offer?.query ?? "") : "",
    running: false,
    error: null,
  });
  const addBox = useRef(null);

  // A query picked from the agent's activity goes in the add box, to be run
  // and added like any other. The box is above the activity, so it's brought
  // into view.
  useEffect(() => {
    if (!editable || !offer?.query) return;
    setDraft({ text: offer.query, running: false, error: null });
    addBox.current?.scrollIntoView?.({ block: "center", behavior: "smooth" });
    addBox.current?.focus?.({ preventScroll: true });
  }, [offer?.n]);

  const update = (i, change) =>
    setRows((current) =>
      current.map((row, index) => (index === i ? { ...row, ...change } : row)),
    );

  const run = async (text) => {
    const result = await api.runQuery(sessionId, text);
    return {
      total: result.total,
      preview: result.preview,
      reachable: Math.min(result.total, max ?? result.total),
    };
  };

  const rerun = async (i) => {
    update(i, { running: true, error: null });
    try {
      const { total, preview, reachable } = await run(rows[i][field]);
      setRows((current) =>
        current.map((row, index) =>
          index === i
            ? {
                ...row,
                total,
                preview,
                running: false,
                amount: Math.min(row.amount ?? reachable, reachable),
              }
            : row,
        ),
      );
    } catch (failure) {
      update(i, { running: false, error: failure.message ?? String(failure) });
    }
  };

  const add = async () => {
    const text = draft.text.trim();
    if (!text) return;
    setDraft({ ...draft, running: true, error: null });
    try {
      const { total, preview, reachable } = await run(text);
      edits.change(
        (current) => [
          ...current,
          {
            [field]: text,
            total,
            amount: reachable,
            rationale: "",
            preview,
            open: true,
          },
        ],
        `add “${text}”`,
      );
      setDraft({ text: "", running: false, error: null });
    } catch (failure) {
      setDraft({
        text,
        running: false,
        error: failure.message ?? String(failure),
      });
    }
  };

  const blocked = blockedBy(rows, constraints);
  return (
    <>
      <div class="edit-list">
        {rows.map((row, i) => (
          <AmountRow
            key={i}
            row={row}
            field={field}
            max={max}
            editable={editable}
            onText={(text) =>
              update(i, { [field]: text, total: null, preview: null })
            }
            onRun={() => rerun(i)}
            onAmount={(value) =>
              update(i, { amount: clampAmount(value, row, max) })
            }
            onToggle={() => update(i, { open: !row.open })}
            onRemove={() =>
              edits.change(
                rows.filter((_, index) => index !== i),
                `remove “${row[field]}”`,
              )
            }
          />
        ))}
      </div>
      {editable ? (
        <div class="actions" style="margin-top: 10px;">
          <textarea
            ref={addBox}
            class="field mono query-box"
            rows={queryRows(draft.text)}
            value={draft.text}
            placeholder="add a search, e.g. hpv AND (uptake OR coverage)"
            onInput={(event) =>
              setDraft({ ...draft, text: event.currentTarget.value })
            }
            onKeyDown={onEnter(add)}
          />
          <button
            class="btn plain"
            type="button"
            disabled={draft.running || !draft.text.trim()}
            onClick={add}
          >
            {draft.running ? <Spinner /> : <Plus />} run and add
          </button>
        </div>
      ) : null}
      {draft.error ? <div class="error">{draft.error}</div> : null}
      <div class="actions">
        <button
          class="btn"
          disabled={Boolean(blocked) || saving}
          onClick={() => onAnswer(answerOf(rows))}
        >
          Retrieve up to {fmt.format(requested(rows))}
        </button>
        {/* A search still landing writes back by row: undoing under it could misplace it. */}
        <Undo
          edits={edits}
          busy={draft.running || rows.some((row) => row.running)}
        />
        <span class="hint">
          {blocked ??
            (rows.length > 1
              ? "A reference found by several searches is kept once, so the pool may be smaller."
              : null)}
        </span>
      </div>
    </>
  );
}

function AmountRow({
  row,
  field,
  max,
  editable,
  onText,
  onRun,
  onAmount,
  onToggle,
  onRemove,
}) {
  const reachable = retrievableOf(row, max);
  const capped = row.total != null && max != null && row.total > max;
  return (
    <div class="edit-row amount-row">
      <div class="grow">
        {editable ? (
          <textarea
            class="field mono query-box"
            rows={queryRows(row[field])}
            value={row[field]}
            aria-label="search"
            onInput={(event) => onText(event.currentTarget.value)}
            onKeyDown={onEnter(onRun)}
          />
        ) : (
          <div class="edit-name">{row[field]}</div>
        )}
        {row.rationale ? <div class="edit-why">{row.rationale}</div> : null}
        <div class="amount-total">
          {row.running ? (
            <>
              <Spinner /> searching...
            </>
          ) : row.total == null ? (
            <button type="button" class="btn plain" onClick={onRun}>
              Run to see how many it matches
            </button>
          ) : (
            <>
              Matches {fmt.format(row.total)}
              {capped ? (
                <span class="amount-capped">
                  {" "}
                  · only the first {fmt.format(max)} can be retrieved; a
                  narrower search would reach the rest
                </span>
              ) : null}
              {row.preview?.length ? (
                <button type="button" class="link-button" onClick={onToggle}>
                  {row.open ? "hide first results" : "show first results"}
                </button>
              ) : null}
            </>
          )}
        </div>
        {row.error ? <div class="error">{row.error}</div> : null}
        {row.open && row.preview?.length ? (
          <ol class="amount-preview">
            {row.preview.map((item) => (
              <li key={item.destiny_id}>
                {item.title ?? "Untitled reference"}
                {item.year ? <span class="hint"> · {item.year}</span> : null}
              </li>
            ))}
          </ol>
        ) : null}
      </div>
      <label class="amount-take">
        <span class="lab">take</span>
        <input
          class="field short"
          type="number"
          min="0"
          max={reachable ?? undefined}
          step="1"
          value={row.amount ?? 0}
          disabled={reachable == null}
          onInput={(event) => onAmount(event.currentTarget.value)}
        />
        {reachable != null ? (
          <span class="hint">of {fmt.format(reachable)}</span>
        ) : null}
      </label>
      {editable ? (
        <button
          type="button"
          class="edit-drop"
          aria-label={`remove ${row[field]}`}
          onClick={onRemove}
        >
          <Remove />
        </button>
      ) : null}
    </div>
  );
}
