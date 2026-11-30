import { useState } from "preact/hooks";
import { hasTaxonomy } from "../plan.js";

const COMMUNITIES = ["destiny", "hpv", "esea", "all"];

const MODES = [
  { value: "both", label: "by query and concept", concept: true },
  { value: "sparse", label: "by query only", concept: false },
  { value: "taxonomy", label: "by concept only", concept: true },
];

/** Search modes a community offers: concepts need its taxonomy. */
export const modesFor = (community) =>
  MODES.filter((mode) => !mode.concept || hasTaxonomy(community));

/** The mode to keep on switching community, falling back to the first it offers. */
export const modeFor = (community, mode) => {
  const offered = modesFor(community);
  return offered.some((option) => option.value === mode)
    ? mode
    : offered[0].value;
};

/** Question, community, and which retrieval paths to run. */
export function NewSession({ onCreate, onCancel, busy }) {
  const [question, setQuestion] = useState("");
  const [community, setCommunity] = useState(COMMUNITIES[0]);
  const [mode, setMode] = useState("both");

  return (
    <>
      <div class="list-head">
        <span class="list-title">Ask a question</span>
        <span class="grow" />
        <button class="quiet" onClick={onCancel}>
          Cancel
        </button>
      </div>
      <textarea
        value={question}
        placeholder="Ask your research question here..."
        onInput={(event) => setQuestion(event.currentTarget.value)}
        rows={3}
        class="field block"
      />
      <div class="actions">
        <label class="hint">
          Community{" "}
          <select
            class="field"
            value={community}
            onInput={(event) => {
              const next = event.currentTarget.value;
              setCommunity(next);
              setMode((current) => modeFor(next, current));
            }}
          >
            {COMMUNITIES.map((option) => (
              <option key={option} value={option}>
                {option === "all"
                  ? "ALL (every community)"
                  : option.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
        <label class="hint">
          Search{" "}
          <select
            class="field"
            value={mode}
            onInput={(event) => setMode(event.currentTarget.value)}
          >
            {modesFor(community).map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div class="actions">
        <button
          class="btn"
          disabled={!question.trim() || busy}
          onClick={() =>
            onCreate({
              workflow: "evidence_map",
              question: question.trim(),
              community,
              params: { mode },
            })
          }
        >
          Start
        </button>
      </div>
    </>
  );
}
