import { useState } from "preact/hooks";
import { getActivity } from "../api.js";
import { usePoll } from "../poll.js";
import { Spinner } from "./Icons.jsx";
import { Toggle } from "./Panel.jsx";
import { headed, inline } from "./Reasoning.jsx";

/** Steps run by an agent, whose turns are saved as they go. */
export const AGENT_STEPS = new Set([
  "enhance_sparse_query",
  "generate_concept_filters",
]);

const RUNNING = new Set(["pending", "running"]);

/**
 * An agent step's turns: polled while it runs, read once when it has stopped.
 * Nothing for a step no agent runs.
 */
export function useActivity(sessionId, operation, enabled) {
  const running = RUNNING.has(operation?.status);
  const { data } = usePoll(() => getActivity(sessionId, operation.id), {
    active: () => running,
    deps: [sessionId, operation?.id, operation?.status],
    skip: !enabled || !sessionId || !operation?.id,
  });
  return enabled ? (data ?? []) : [];
}

/**
 * The thoughts behind the calls, keyed as a trajectory keys them, so the
 * question a call asked can show the thought it was asked from.
 */
export const thoughtsByCall = (turns = []) =>
  Object.fromEntries(
    turns.flatMap((turn) =>
      turn.calls.map((call) => [`thought_${call.index}`, turn.thought]),
    ),
  );

/** One turn's thought: its bold heading drawn as a title, the rest as text. */
function Thought({ text }) {
  if (!text) return null;
  const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
  const { title, lines: rest } = headed(lines[0]);
  return (
    <div class="activity-thought">
      {title ? <div class="reasoning-title">{inline(title)}</div> : null}
      {[...rest, ...lines.slice(1)].map((line, i) => (
        <p key={i}>{inline(line)}</p>
      ))}
    </div>
  );
}

// The agent's search tool: a query it ran can be taken into the user's list.
const RUN_QUERY = "run_query";

/** A query from this call the user can reuse, or null. */
export const reusableQuery = (call) =>
  call.tool === RUN_QUERY && !call.failed && call.outcome != null
    ? (call.args?.query ?? null)
    : null;

function Call({ call, onUse }) {
  const running = call.outcome == null;
  const query = onUse ? reusableQuery(call) : null;
  return (
    <li class={call.failed ? "activity-call failed" : "activity-call"}>
      <span class="activity-summary">{call.summary}</span>
      {query ? (
        <button
          type="button"
          class="link-button activity-use"
          title="Put this search in the add box, to run and add it"
          onClick={() => onUse(query)}
        >
          use
        </button>
      ) : null}
      {running ? (
        <span class="activity-outcome">
          <Spinner size={11} />
        </span>
      ) : call.outcome ? (
        <span class="activity-outcome">→ {call.outcome}</span>
      ) : null}
    </li>
  );
}

/**
 * What an agent did, turn by turn: what it thought, the calls it made and
 * what came back. While it runs, a last row stands for the turn it is on.
 */
export function Activity({ turns = [], running = false, onUse = null }) {
  if (!turns.length && !running) return null;
  const waiting =
    running && turns.every((turn) => turn.calls.every((c) => c.outcome != null));
  return (
    <ol class="activity">
      {turns.map((turn) => (
        <li key={turn.turn} class="activity-turn">
          <Thought text={turn.thought} />
          <ul class="activity-calls">
            {turn.calls.map((call) => (
              <Call key={call.index} call={call} onUse={onUse} />
            ))}
          </ul>
        </li>
      ))}
      {waiting ? (
        <li class="activity-turn activity-next">
          <Spinner size={11} />{" "}
          {turns.length ? `Working on turn ${turns.length + 1}` : "Starting"}…
        </li>
      ) : null}
    </ol>
  );
}

/** A finished agent step's turns, folded away until asked for. */
export function AgentActivity({ turns = [], onUse = null }) {
  const [open, setOpen] = useState(false);
  if (!turns.length) return null;
  return (
    <div class="reasoning">
      <button
        type="button"
        class="reasoning-head lab activity-head"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span>
          Agent activity · {turns.length} turn{turns.length === 1 ? "" : "s"}
        </span>
        <Toggle open={open} />
      </button>
      {open ? (
        <div class="reasoning-text">
          <Activity turns={turns} onUse={onUse} />
        </div>
      ) : null}
    </div>
  );
}
