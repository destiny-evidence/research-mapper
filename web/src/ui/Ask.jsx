import { useState } from "preact/hooks";
import { Tick, Remove, Plus } from "./Icons.jsx";
import { Amounts } from "./Amounts.jsx";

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

export function Question({ decision, onAnswer, saving, sessionId }) {
  const Body = BODIES[decision.type] ?? SelectMany;
  return (
    <div class="decision">
      <div class="decision-prompt">{decision.prompt}</div>
      <Body
        decision={decision}
        onAnswer={onAnswer}
        saving={saving}
        sessionId={sessionId}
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

export function EditList({ decision, onAnswer, saving }) {
  const suggested = decision.options.map((option) => option.value);
  const [items, setItems] = useState(suggested);
  const [draft, setDraft] = useState({ name: "", description: "" });
  const allowNew = Boolean(decision.constraints?.allow_new);
  const min = decision.constraints?.min ?? 0;
  const unique = decision.constraints?.unique;
  const clashes = unique ? repeated(items, unique) : [];

  // New entries take their shape from what is already there, so this keeps
  // working if the item model gains a field.
  const template = Object.fromEntries(
    Object.keys(items[0] ?? { name: "" }).map((key) => [key, ""]),
  );
  const add = () => {
    if (!draft.name.trim()) return;
    setItems([...items, { ...template, ...draft, name: draft.name.trim() }]);
    setDraft({ name: "", description: "" });
  };

  return (
    <>
      <div class="edit-list">
        {items.map((item, i) => (
          <div class="edit-row" key={i}>
            <div class="grow">
              <div class="edit-name">{item.name ?? JSON.stringify(item)}</div>
              {item.description ? (
                <div class="edit-why">{item.description}</div>
              ) : null}
            </div>
            <button
              type="button"
              class="edit-drop"
              aria-label={`remove ${item.name}`}
              onClick={() => setItems(items.filter((_, index) => index !== i))}
            >
              <Remove />
            </button>
          </div>
        ))}
      </div>
      {allowNew ? (
        <div class="actions" style="margin-top: 10px;">
          <input
            value={draft.name}
            placeholder="add one"
            onInput={(event) =>
              setDraft({ ...draft, name: event.currentTarget.value })
            }
            class="field"
          />
          {"description" in template ? (
            <input
              value={draft.description}
              placeholder="what it covers"
              onInput={(event) =>
                setDraft({ ...draft, description: event.currentTarget.value })
              }
              class="field grow"
            />
          ) : null}
          <button class="btn plain" type="button" onClick={add}>
            <Plus /> add
          </button>
        </div>
      ) : null}
      <div class="actions">
        {/* Taking the model's list untouched is a decision. */}
        <button
          class="btn"
          disabled={items.length < min || clashes.length > 0 || saving}
          onClick={() => onAnswer(items)}
        >
          {same(items, suggested)
            ? `Accept all ${items.length}`
            : `Save ${items.length}`}
        </button>
        <span class="hint">
          {items.length < min
            ? `at least ${min}`
            : clashes.length
              ? `${unique}s must be unique: ${clashes.join(", ")}`
              : ""}
        </span>
      </div>
    </>
  );
}
