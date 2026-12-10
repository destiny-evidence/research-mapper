import { useState } from "preact/hooks";
import { useEdits } from "../history.js";
import { Tick, Remove, Plus } from "./Icons.jsx";
import { Amounts } from "./Amounts.jsx";
import { Undo } from "./Undo.jsx";

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Values of `field` that more than one item shares, sorted. The API refuses an
// answer with any (the `unique` constraint), so the form says so first.
export const repeated = (items, field) => {
  const values = items.map((item) => item?.[field]).filter((v) => v != null);
  return [...new Set(values.filter((v, i) => values.indexOf(v) !== i))]
    .map(String)
    .sort();
};
const label = (option) =>
  option.label ?? option.value?.name ?? JSON.stringify(option.value);

const BODIES = { edit_list: EditList, select_one: SelectOne, amounts: Amounts };

export function Question({ decision, onAnswer, saving, sessionId, offer }) {
  const Body = BODIES[decision.type] ?? SelectMany;
  return (
    <div class="decision">
      <div class="decision-prompt">{decision.prompt}</div>
      <Body
        decision={decision}
        onAnswer={onAnswer}
        saving={saving}
        sessionId={sessionId}
        offer={offer}
      />
    </div>
  );
}

function SelectOne({ decision, onAnswer, saving }) {
  const [picked, setPicked] = useState(null);
  return (
    <>
      <div class="choices">
        {decision.options.map((option) => {
          const on = picked !== null && same(picked, option.value);
          return (
            <button
              type="button"
              class={`choice ${on ? "on" : ""}`}
              key={option.id}
              onClick={() => setPicked(option.value)}
            >
              <span class="choice-label">{label(option)}</span>
              {option.detail ? (
                <span class="choice-detail">{option.detail}</span>
              ) : null}
            </button>
          );
        })}
      </div>
      <div class="actions">
        <button
          class="btn"
          disabled={picked === null || saving}
          onClick={() => onAnswer([picked])}
        >
          Answer
        </button>
      </div>
    </>
  );
}

function SelectMany({ decision, onAnswer, saving }) {
  const [picked, setPicked] = useState([]);
  const exclusive = decision.constraints?.exclusive ?? [];
  const min = decision.constraints?.min ?? 0;
  const max = decision.constraints?.max;

  const toggle = (value) => {
    const on = picked.some((item) => same(item, value));
    if (on) return setPicked(picked.filter((item) => !same(item, value)));
    // An exclusive option cannot be combined with anything else
    if (exclusive.some((item) => same(item, value))) return setPicked([value]);
    const rest = picked.filter(
      (item) => !exclusive.some((ex) => same(ex, item)),
    );
    return setPicked([...rest, value]);
  };

  const ready = picked.length >= min && (!max || picked.length <= max);
  return (
    <>
      <div class="options">
        {decision.options.map((option) => {
          const on = picked.some((item) => same(item, option.value));
          return (
            <button
              type="button"
              class={`option ${on ? "on" : ""}`}
              key={option.id}
              onClick={() => toggle(option.value)}
            >
              <span class={`box ${on ? "on" : ""}`}>
                {on ? <Tick colour="#fff" size={11} /> : null}
              </span>
              <span class="option-label">{label(option)}</span>
            </button>
          );
        })}
      </div>
      <div class="actions">
        <button
          class="btn"
          disabled={!ready || saving}
          onClick={() => onAnswer(picked)}
        >
          Answer
        </button>
        <span class="hint">{constraintHint(min, max)}</span>
      </div>
    </>
  );
}

const constraintHint = (min, max) => {
  if (max && min === max) return `pick ${min}`;
  if (max) return `pick ${min} to ${max}`;
  return min > 1 ? `pick at least ${min}` : "pick one or more";
};

const trimmed = (item) =>
  Object.fromEntries(
    Object.entries(item).map(([key, value]) => [
      key,
      typeof value === "string" ? value.trim() : value,
    ]),
  );

// Roughly the lines a text takes, for browsers that can't size a box to its text.
const rowsFor = (text) => Math.max(1, Math.ceil((text?.length ?? 0) / 60));

/** What a person can change about one item: its choices, then its text. */
function ItemFields({ item, choices, placeholders = {}, onChange }) {
  const set = (key) => (event) =>
    onChange({ ...item, [key]: event.currentTarget.value });
  return (
    <div class="edit-fields">
      {Object.entries(choices).map(([key, values]) => (
        <select
          key={key}
          class="field"
          aria-label={key.replace(/_/g, " ")}
          value={item[key]}
          onInput={set(key)}
        >
          {values.map((value) => (
            <option key={value} value={value} selected={value === item[key]}>
              {value}
            </option>
          ))}
        </select>
      ))}
      {"name" in item ? (
        <input
          class="field edit-title"
          aria-label="name"
          placeholder={placeholders.name}
          value={item.name}
          onInput={set("name")}
        />
      ) : null}
      {"description" in item ? (
        <textarea
          class="field edit-text"
          aria-label="description"
          placeholder={placeholders.description}
          rows={rowsFor(item.description)}
          value={item.description}
          onInput={set("description")}
        />
      ) : null}
    </div>
  );
}

export function EditList({ decision, onAnswer, saving }) {
  const suggested = decision.options.map((option) => option.value);
  const edits = useEdits(suggested);
  const items = edits.value;
  const allowNew = Boolean(decision.constraints?.allow_new);
  const min = decision.constraints?.min ?? 0;
  const max = decision.constraints?.max;
  const unique = decision.constraints?.unique;
  const choices = decision.constraints?.choices ?? {};

  // New entries take their shape from what was suggested, so this keeps
  // working if the item model gains a field.
  const blank = Object.fromEntries(
    Object.keys(suggested[0] ?? { name: "" }).map((key) => [
      key,
      choices[key]?.[0] ?? "",
    ]),
  );
  const [draft, setDraft] = useState(blank);
  // The field an item can't do without.
  const main = "name" in blank ? "name" : "description";

  const untouched = same(items, suggested);
  const answer = untouched ? items : items.map(trimmed);
  const clashes = unique ? repeated(answer, unique) : [];
  const unfinished = answer.some((item) => !item[main]);
  // At the most the question takes: adding waits on a removal.
  const full = max != null && items.length >= max;
  const over = max != null && items.length > max;

  const add = () => {
    if (!draft[main]?.trim()) return;
    edits.change([...items, trimmed(draft)], `add “${draft[main].trim()}”`);
    setDraft(blank);
  };

  return (
    <>
      <div class="edit-list">
        {items.map((item, i) => (
          <div class="edit-row" key={i}>
            <ItemFields
              item={item}
              choices={choices}
              onChange={(next) => {
                const all = items.map((old, index) => (index === i ? next : old));
                // Switching a choice is a step worth undoing; typing isn't.
                const switched = Object.keys(choices).find(
                  (key) => next[key] !== item[key],
                );
                if (switched)
                  edits.change(all, `“${item[main]}” to ${next[switched]}`);
                else edits.set(all);
              }}
            />
            <button
              type="button"
              class="edit-drop"
              aria-label={`remove ${item[main]}`}
              onClick={() =>
                edits.change(
                  items.filter((_, index) => index !== i),
                  `remove “${item[main]}”`,
                )
              }
            >
              <Remove />
            </button>
          </div>
        ))}
      </div>
      {allowNew && full ? (
        <div class="hint edit-full">
          At most {max}: remove one before adding another.
        </div>
      ) : allowNew ? (
        <div class="edit-row edit-new">
          <ItemFields
            item={draft}
            choices={choices}
            placeholders={
              main === "name"
                ? { name: "add one", description: "what it covers" }
                : { description: "add one" }
            }
            onChange={setDraft}
          />
          <button class="btn plain" type="button" onClick={add}>
            <Plus /> add
          </button>
        </div>
      ) : null}
      <div class="actions">
        {/* Taking the model's list untouched is a decision. */}
        <button
          class="btn"
          disabled={
            items.length < min ||
            over ||
            unfinished ||
            clashes.length > 0 ||
            saving
          }
          onClick={() => onAnswer(answer)}
        >
          {!items.length && decision.constraints?.empty
            ? decision.constraints.empty
            : untouched
              ? `Accept all ${items.length}`
              : `Save ${items.length}`}
        </button>
        {/* The same answer as removing every item, in one click. */}
        {items.length && decision.constraints?.empty ? (
          <button
            type="button"
            class="btn plain"
            disabled={saving}
            onClick={() => onAnswer([])}
          >
            {decision.constraints.empty}
          </button>
        ) : null}
        <Undo edits={edits} />
        <span class="hint">
          {items.length < min
            ? `at least ${min}`
            : over
              ? `at most ${max}`
              : unfinished
                ? `fill in or remove the blank ${main}`
                : clashes.length
                  ? `${unique}s must be unique: ${clashes.join(", ")}`
                  : ""}
        </span>
      </div>
    </>
  );
}
