import { useEffect, useRef, useState } from "preact/hooks";
import * as api from "../api.js";
import { communityName } from "../communities.js";
import { MAP_TAILS, tailOf, titleOf } from "../plan.js";
import {
  steps,
  activeStep,
  hasCounts,
  mapIsReady,
  nextToStart,
  progressText,
  REFERENCE_VIEWS,
  referenceStamp,
  unplacedBecause,
  nudgedFor,
} from "../derive.js";
import { downloadRecord } from "../record.js";
import { usePoll } from "../poll.js";
import { Panel, Toggle, Pip } from "./Panel.jsx";
import { Question } from "./Ask.jsx";
import { EvidenceMap } from "./EvidenceMap.jsx";
import { References, stepReferences } from "./References.jsx";
import {
  Artifact,
  RENDERERS,
  ARTIFACT_FOR_STEP,
  SUGGESTION_FOR_STEP,
  WANTED,
} from "./artifacts/index.jsx";
import { Reasoning } from "./Reasoning.jsx";
import {
  AGENT_STEPS,
  Activity,
  AgentActivity,
  thoughtsByCall,
  useActivity,
} from "./Activity.jsx";
import { Questions } from "./Questions.jsx";
import { ForkButton, ForkConfirm } from "./Fork.jsx";
import { Download, Fork, Spinner } from "./Icons.jsx";
import { CopyLink } from "./CopyLink.jsx";
import { FeedbackTab } from "./Feedback.jsx";
import { Scope } from "./Scope.jsx";

const MOVING = new Set(["pending", "running"]);

async function load(id) {
  const [session, operationIds] = await Promise.all([
    api.getSession(id),
    api.listOperationIds(id),
  ]);
  // Each operation carries its own open questions and answered decisions.
  const operations = await Promise.all(operationIds.map(api.getOperation));
  return { session, operations };
}

/** Artifacts we can render, fetched once per version and cached. */
function useArtifacts(sessionId, versions = {}) {
  const [cache, setCache] = useState({});
  const wanted = Object.keys(versions).filter((type) => WANTED.has(type));
  const stamp = wanted.map((type) => `${type}@${versions[type]}`).join(",");

  useEffect(() => {
    let live = true;
    const missing = wanted.filter(
      (type) => cache[`${type}@${versions[type]}`] === undefined,
    );
    if (!missing.length) return;
    Promise.all(
      missing.map((type) =>
        api.getArtifact(sessionId, type).then(
          (artifact) => [`${type}@${versions[type]}`, artifact.payload],
          () => [`${type}@${versions[type]}`, null],
        ),
      ),
    ).then(
      (entries) =>
        live &&
        setCache((previous) => ({
          ...previous,
          ...Object.fromEntries(entries),
        })),
    );
    return () => {
      live = false;
    };
  }, [sessionId, stamp]);

  return (type) => cache[`${type}@${versions[type]}`] ?? null;
}

export function Session({ id }) {
  const { data, error, refresh } = usePoll(() => load(id), {
    active: ({ operations }) =>
      operations.some((operation) => MOVING.has(operation.status)),
    deps: [id],
  });
  const [overrides, setOverrides] = useState({});
  // The key being answered, so one question's spinner is not every question's.
  const [saving, setSaving] = useState(null);
  const [map, setMap] = useState(null);
  const [cell, setCell] = useState(null);
  const [workflowOpen, setWorkflowOpen] = useState(false);
  const started = useRef(new Set());
  const [problem, setProblem] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const [forking, setForking] = useState(null);
  const [forkBusy, setForkBusy] = useState(false);

  const session = data?.session;
  const artifact = useArtifacts(id, session?.artifacts);
  const rows = data ? steps(data) : [];
  const mapped = mapIsReady(rows);
  const tabled = rows.filter((row) => REFERENCE_VIEWS[row.type]);
  // Each table fetches its own page; these say when there is one to fetch,
  // and when it has to be fetched again because a step moved references.
  const refsEnabled = tabled.some((row) =>
    ["running", "done", "failed"].includes(row.state),
  );
  const refsStamp = referenceStamp(rows);

  useEffect(() => {
    // Counts per coordinate: which references those are is the table's business.
    if (mapped) api.getMap(id).then(setMap, () => setMap(null));
  }, [id, mapped]);

  // Keep the session moving: see nextToStart.
  useEffect(() => {
    if (!data) return;
    const next = nextToStart(rows);
    if (!next || started.current.has(next)) return;
    started.current.add(next);
    setProblem(null);
    api.startOperation(id, next).then(refresh, (failure) => {
      started.current.delete(next);
      setProblem(`Could not start ${titleOf(next)}: ${failure.message}`);
    });
  }, [data]);

  if (error && !data)
    return (
      <div class="page">
        <div class="error">{String(error.message)}</div>
      </div>
    );
  if (!data)
    return (
      <div class="page">
        <div class="note">Loading…</div>
      </div>
    );

  const active = activeStep(rows);
  const isOpen = (row) => overrides[row.type] ?? row === active;
  const toggle = (row) =>
    setOverrides({ ...overrides, [row.type]: !isOpen(row) });

  const answer = async (operationId, key, value) => {
    setSaving(key);
    setProblem(null);
    try {
      await api.respond(operationId, { [key]: value });
      refresh();
    } catch (failure) {
      setProblem(`Could not save your answer: ${failure.message}`);
    } finally {
      setSaving(null);
    }
  };

  const retryStep = async (operationId) => {
    await api.retry(operationId);
    refresh();
  };

  // Starting a step by hand
  const startStep = async (type, params = {}) => {
    started.current.add(type);
    await api.startOperation(id, type, params);
    refresh();
  };

  const fork = async () => {
    setForkBusy(true);
    setProblem(null);
    try {
      const forked = await api.forkSession(id, forking.body);
      setForking(null);
      window.location.hash = `#/session/${forked.id}`;
    } catch (failure) {
      setProblem(`Could not fork: ${failure.message}`);
    } finally {
      setForkBusy(false);
    }
  };

  const download = async () => {
    setDownloading(true);
    setProblem(null);
    try {
      await downloadRecord(id);
    } catch (failure) {
      setProblem(`Could not build the audit record: ${failure.message}`);
    } finally {
      setDownloading(false);
    }
  };

  const included = rows.find((row) => row.type === "screen_evidence")?.operation
    ?.result?.included;

  const refs = {
    sessionId: id,
    community: session.community,
    filterGroups: artifact("concept_filters")?.groups,
    stamp: refsStamp,
    enabled: refsEnabled,
  };

  // Only an answered question can be answered differently.
  const answered = (row) =>
    (row.operation?.decisions ?? []).filter(
      (decision) => decision.answer != null,
    );
  const busy = rows.some((row) => row.state === "running");
  const openFork = (decision) =>
    setForking({
      question: decision.prompt,
      body: { reopen_decision: decision.id },
    });

  // Collapsed, a step's questions are out of sight, so the head carries the
  // fork for the first of them.
  const headFork = (row) => {
    const [first] = answered(row);
    if (isOpen(row) || !first) return null;
    return <ForkButton small disabled={busy} onFork={() => openFork(first)} />;
  };

  const stepList = rows.map((row) => (
    <Panel
      key={row.type}
      state={row.state}
      title={row.title}
      summary={row.summary}
      open={isOpen(row)}
      onToggle={() => toggle(row)}
      action={headFork(row)}
    >
      <Body
        row={row}
        artifact={artifact}
        refs={refs}
        forkable={answered(row)}
        busy={busy}
        onAnswer={answer}
        onFork={openFork}
        onRetry={retryStep}
        onStart={startStep}
        saving={saving}
      />
    </Panel>
  ));

  return (
    <div class="page">
      {forking ? (
        <ForkConfirm
          question={forking.question}
          busy={forkBusy}
          onConfirm={fork}
          onCancel={() => setForking(null)}
        />
      ) : null}
      <div class="session-head">
        <div class="grow">
          <div class="question">{session.question}</div>
          <div class="meta">
            {communityName(session.community)} ·{" "}
            {new Date(session.created_at).toLocaleString()}
          </div>
          {session.forked_from_id ? (
            <div class="lineage">
              <Fork colour="#a09c94" />
              <a href={`#/session/${session.forked_from_id}`}>
                Forked from another session
              </a>
              {session.forked_at_step ? (
                <span>at {titleOf(session.forked_at_step)}</span>
              ) : null}
            </div>
          ) : null}
          <Scope community={session.community} />
        </div>
        <div class="head-actions">
          <CopyLink label="Copy link to this session" />
          <button class="quiet" onClick={download} disabled={downloading}>
            {downloading ? <Spinner colour="#b8b4ac" /> : <Download />} Download
            audit
          </button>
        </div>
      </div>

      {problem ? (
        <div class="error" style="margin-bottom: 16px;">
          {problem}
        </div>
      ) : null}

      {map ? (
        <>
          <div
            class={`workflow ${workflowOpen ? "" : "closed"}`}
            style="margin-top: 22px;"
          >
            <button
              type="button"
              class="workflow-head"
              onClick={() => setWorkflowOpen(!workflowOpen)}
            >
              <Pip state="done" />
              <span class="workflow-title">Workflow</span>
              <span class="step-summary">{overview(rows)}</span>
              <Toggle open={workflowOpen} />
            </button>
            {workflowOpen ? <div class="workflow-steps">{stepList}</div> : null}
          </div>
          <EvidenceMap
            map={map}
            included={included}
            selected={cell?.key ?? null}
            onSelectCell={setCell}
          />
          <References
            sessionId={id}
            view="all"
            community={session.community}
            filterGroups={artifact("concept_filters")?.groups}
            reason={(reference) =>
              unplacedBecause(reference, tailOf(data.operations))
            }
            cell={cell}
            onClearCell={() => setCell(null)}
            stamp={refsStamp}
            enabled={refsEnabled}
          />
        </>
      ) : (
        stepList
      )}
      <FeedbackTab question={session.question} />
    </div>
  );
}

const overview = (rows) =>
  `${rows.filter((row) => row.state === "done").length} steps`;

const PROBLEM = new Set(["failed", "dropped", "errors", "skipped"]);

/** A step's own result, used when no artifact exists. */
function Result({ result }) {
  const entries = Object.entries(result ?? {}).filter(
    ([key]) => key !== "version",
  );
  if (!entries.length) return null;
  const ordered = [
    ...entries.filter(([key]) => !PROBLEM.has(key)),
    ...entries.filter(([key]) => PROBLEM.has(key)),
  ];
  return (
    <div class="counts">
      {ordered.map(([key, value]) => (
        <div key={key} class={PROBLEM.has(key) ? "bad" : undefined}>
          <div class="lab">{key.replace(/_/g, " ")}</div>
          <div class="n">{value}</div>
        </div>
      ))}
    </div>
  );
}

// The unsteered option: no guidance, and nothing carried over from the last
// suggestion, so the agent drafts from scratch.
const START_FRESH = {
  value: null,
  label: "Start fresh",
  detail: "A new suggestion from scratch, without steering and without the last one",
};

/** What a step shows when it is open. */
export function Body({
  row,
  artifact,
  refs,
  forkable = [],
  busy = false,
  onAnswer,
  onFork = () => {},
  onRetry = () => {},
  onStart = () => {},
  saving,
}) {
  const table = stepReferences(row.type, refs, row.state);
  const loop = artifact("concept_filter_loop");
  const turns = useActivity(
    refs?.sessionId,
    row.operation,
    AGENT_STEPS.has(row.type),
  );
  // The thought behind each clarifying question: from the saved turns, or for
  // sessions from before them, the loop the step paused with.
  const trajectory = turns.length ? thoughtsByCall(turns) : loop?.trajectory;
  // A query from the activity, offered to the search editor's add box. `n` makes
  // the same query, picked again, an offer of its own.
  const [offer, setOffer] = useState(null);
  // Which way "Suggest again" steers the next suggestion; null is unsteered.
  const [nudge, setNudge] = useState(null);
  const use = (query) => setOffer((last) => ({ query, n: (last?.n ?? 0) + 1 }));
  // Every turn the agent took, where there are saved turns to show.
  const explained = (text, onUse = null) =>
    turns.length ? (
      <AgentActivity turns={turns} onUse={onUse} />
    ) : (
      <Reasoning text={text} />
    );

  if (row.state === "failed") {
    const other = Object.values(MAP_TAILS).find(
      (tail) =>
        tail.head !== row.type &&
        Object.values(MAP_TAILS).some((t) => t.head === row.type),
    );
    return (
      <>
        <div class="error">
          {row.operation.error?.message ?? JSON.stringify(row.operation.error)}
        </div>
        <div class="actions">
          <button class="btn" onClick={() => onRetry(row.operation.id)}>
            Retry
          </button>
          {other ? (
            <button class="btn plain" onClick={() => onStart(other.head)}>
              {other.label}
            </button>
          ) : null}
        </div>
        {table}
      </>
    );
  }

  if (row.state === "ask") {
    const suggestion = artifact(SUGGESTION_FOR_STEP[row.type]);
    return (
      <>
        {row.questions.map((decision) => (
          <Question
            key={decision.id}
            decision={decision}
            sessionId={refs?.sessionId}
            saving={saving === decision.key}
            offer={offer}
            onAnswer={(value) =>
              onAnswer(row.operation.id, decision.key, value)
            }
          />
        ))}
        {row.operation.decisions.length > 1 ? (
          <div class="hint" style="margin-top: 12px;">
            {row.operation.decisions.filter((d) => d.answer != null).length} of{" "}
            {row.operation.decisions.length} saved
          </div>
        ) : null}
        <Questions
          decisions={forkable}
          trajectory={trajectory}
          busy={busy}
          onFork={onFork}
        />
        {row.regenerate ? (
          <div class="actions">
            {row.nudges ? (
              <div class="nudges" role="group" aria-label="steer the next suggestion">
                {[START_FRESH, ...row.nudges].map(
                  (option) => (
                    <button
                      type="button"
                      key={option.label}
                      class={`nudge ${nudge === option.value ? "on" : ""}`}
                      aria-pressed={nudge === option.value}
                      title={option.detail}
                      onClick={() => setNudge(option.value)}
                    >
                      {option.label}
                    </button>
                  ),
                )}
              </div>
            ) : null}
            <button
              class="btn plain"
              disabled={saving !== null}
              onClick={() =>
                onStart(
                  row.type,
                  nudge ? { regenerate: true, nudge } : { regenerate: true },
                )
              }
            >
              Suggest again
            </button>
            {nudgedFor(row.operation) ? (
              <span class="hint">Suggested {nudgedFor(row.operation)}.</span>
            ) : null}
          </div>
        ) : null}
        {row.regenerate && row.nudges ? (
          // What the chosen option will do, in full, before it's pressed.
          <div class="hint">
            {[START_FRESH, ...row.nudges].find((o) => o.value === nudge)?.detail}.
          </div>
        ) : null}
        {explained(suggestion?.reasoning, use)}
      </>
    );
  }

  if (row.state === "running") {
    const { progress } = row.operation;
    const counted = hasCounts(progress);
    return (
      <>
        <div class={counted ? "bar" : "bar working"}>
          <div
            style={
              counted
                ? `width: ${Math.round((100 * progress.done) / progress.total)}%;`
                : ""
            }
          />
        </div>
        {row.operation.status !== "pending" && turns.length ? (
          <Activity turns={turns} running />
        ) : (
          <div class="note" style="margin-top: 11px;">
            {row.operation.status === "pending"
              ? "Queued"
              : progressText(progress)}
          </div>
        )}
        {table}
      </>
    );
  }

  const type = ARTIFACT_FOR_STEP[row.type];
  const payload = type ? artifact(type) : null;
  const suggestion = artifact(SUGGESTION_FOR_STEP[row.type]);
  const result = row.operation?.result;

  const reasoning = payload?.reasoning || suggestion?.reasoning;

  if (!payload && !result && !reasoning && !forkable.length && !table) {
    return <div class="note">Nothing to show for this step.</div>;
  }
  return (
    <>
      {payload ? (
        <Artifact
          type={type}
          payload={payload}
          suggested={artifact(RENDERERS[type]?.suggests)}
        />
      ) : (
        <Result result={result} />
      )}
      <Questions
        decisions={forkable}
        trajectory={trajectory}
        busy={busy}
        onFork={onFork}
      />
      {explained(reasoning)}
      {table}
    </>
  );
}
