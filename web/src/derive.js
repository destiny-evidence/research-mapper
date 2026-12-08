// Pure functions over API payloads.

import {
  MAP_STYLE_STEP,
  MAP_TAILS,
  hasTaxonomy,
  planFor,
  tailOf,
} from "./plan.js";

/** Newest operation per step type. */
export function byType(operations) {
  const newest = {};
  for (const operation of operations) {
    if (operation?.type) newest[operation.type] = operation;
  }
  return newest;
}

const STATE = {
  pending: "running",
  running: "running",
  awaiting_input: "ask",
  complete: "done",
  failed: "failed",
};

/** The UI state of a step, given its operation (or none). */
export const stateOf = (operation) =>
  operation ? (STATE[operation.status] ?? "todo") : "todo";

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const count = new Intl.NumberFormat("en");

// One formatter per step type, with a generic fallback.
const RESULT = {
  enhance_sparse_query: (r, operation) =>
    r.chosen == null
      ? `selected ${r.selected} of ${r.suggested}`
      : join([
          `${r.chosen} of ${plural(r.suggested, "search", "searches")}`,
          `${count.format(r.requested ?? 0)} requested`,
          r.skipped ? `${r.skipped} skipped` : null,
          nudgedFor(operation),
        ]),
  generate_screening_criteria: (r) =>
    r.selected ? plural(r.selected, "criterion", "criteria") : "no criteria",
  retrieve_sparse_evidence: (r) =>
    join([
      plural(r.references, "reference"),
      r.duplicates ? `${count.format(r.duplicates)} duplicates kept once` : null,
      r.failed ? `${r.failed} queries failed` : null,
    ]),
  retrieve_concept_evidence: (r) => plural(r.references, "reference"),
  generate_concept_filters: (r, operation) =>
    join([
      plural(r.filter_groups, "group"),
      operation?.decisions?.length
        ? plural(operation.decisions.length, "question")
        : null,
    ]),
  screen_evidence: (r) =>
    r.skipped
      ? `${count.format(r.included)} included without screening`
      : join([
          `${r.included} included`,
          `${r.screened - r.included - (r.failed ?? 0)} excluded`,
          r.failed ? `${r.failed} failed` : null,
        ]),
  generate_map_dimensions: (r) => plural(r.dimensions, "dimension"),
  generate_map_subtopics: (r) =>
    join([plural(r.dimensions, "dimension"), plural(r.subtopics, "subtopic")]),
  choose_map_style: (r) => MAP_TAILS[r.style]?.label ?? r.style,
  generate_map: (r) =>
    join([`${r.mapped} placed`, r.failed ? `${r.failed} failed` : null]),
  generate_taxonomy_map: (r) =>
    join([`${r.mapped} placed`, r.dropped ? `${r.dropped} dropped` : null]),
};

/** "for higher recall", where a suggestion was steered; null otherwise. */
export const nudgedFor = (operation) => {
  const nudge = operation?.params?.nudge;
  return nudge ? `for higher ${nudge}` : null;
};

const join = (parts) => parts.filter(Boolean).join(" · ");

const genericResult = (result) =>
  Object.entries(result)
    .filter(([key]) => key !== "version")
    .map(([key, value]) => `${key.replace(/_/g, " ")} ${value}`)
    .join(" · ");

/** Progress of a running operation, e.g. "254 of 530". */
export function progressText(progress) {
  if (!progress?.total) return progress?.note || "Thinking";
  return join([
    `${progress.done} of ${progress.total}`,
    progress.failed ? `${progress.failed} failed` : null,
  ]);
}

export const hasCounts = (progress) => Boolean(progress?.total);

export function summarise(operation) {
  if (!operation) return "";
  if (operation.status === "failed") return "Failed";
  if (operation.status === "awaiting_input") return "";
  if (operation.status === "pending") return "Queued";
  if (operation.status === "complete" && operation.result) {
    const format = RESULT[operation.type];
    try {
      return format
        ? format(operation.result, operation)
        : genericResult(operation.result);
    } catch {
      return genericResult(operation.result);
    }
  }
  return progressText(operation.progress);
}

export function steps({ session, operations = [] }) {
  const newest = byType(operations);
  // Without a taxonomy there is only the suggested map, so nothing to ask.
  const taxonomy = !session || hasTaxonomy(session.community);
  const tail = taxonomy ? tailOf(operations) : "suggested";
  const asked = taxonomy && (Boolean(newest[MAP_STYLE_STEP]) || !tail);
  return planFor(session?.params, tail, asked).map((step) => {
    const operation = newest[step.type];
    const questions = operation?.pending_questions ?? [];
    return {
      ...step,
      operation,
      state: stateOf(operation),
      summary: summarise(operation),
      questions,
    };
  });
}

/** The step the client should queue next, or null. */
export function nextToStart(rows) {
  const next = rows.find((row) => row.state !== "done");
  if (!next) return null;
  return next.operation ? null : next.type;
}

export const mapIsReady = (rows) =>
  rows.some(
    (row) =>
      ["generate_map", "generate_taxonomy_map"].includes(row.type) &&
      row.state === "done",
  );

const startedAt = (row) => new Date(row.session.created_at).getTime();

/**
 * Sessions as {session, depth}, each grouped under the oldest ancestor still in
 * the list, oldest first. A fork of someone else's session has no ancestor here,
 * so it stands as its own root.
 */
export function family(sessions = []) {
  const byId = new Map(sessions.map((session) => [session.id, session]));
  const rootOf = (session) => {
    let depth = 0;
    let current = session;
    while (byId.has(current.forked_from_id) && depth < sessions.length) {
      current = byId.get(current.forked_from_id);
      depth += 1;
    }
    return [current.id, depth];
  };

  const groups = new Map();
  for (const session of sessions) {
    const [rootId, depth] = rootOf(session);
    groups.set(rootId, [...(groups.get(rootId) ?? []), { session, depth }]);
  }
  return [...groups.values()]
    .map((rows) => rows.sort((a, b) => startedAt(a) - startedAt(b)))
    .sort((a, b) => startedAt(b.at(-1)) - startedAt(a.at(-1)))
    .flat();
}

/** The step a session is currently sitting on, if any. */
export const activeStep = (rows) =>
  rows.find((row) => row.state === "ask") ??
  rows.find((row) => row.state === "failed") ??
  rows.find((row) => row.state === "running");

/** jsonb drops key order, so a trajectory is stored as [key, value] pairs. */
export const asTrajectory = (value) =>
  Array.isArray(value) ? Object.fromEntries(value) : (value ?? {});

/** What was chosen for a decision, by the labels it was offered under. */
export function answerLabels(decision) {
  const options = decision?.options ?? [];
  const named = (value) =>
    options.find(
      (option) => JSON.stringify(option.value) === JSON.stringify(value),
    )?.label;
  return (decision?.answer ?? []).map(
    (value) =>
      named(value) ??
      value?.label ??
      value?.name ??
      value?.option ??
      value?.query ??
      value?.description ??
      JSON.stringify(value),
  );
}

/** What changed between a suggested artifact and the chosen one. */
export function diffChoice(suggested = [], chosen = [], key = JSON.stringify) {
  const suggestedKeys = suggested.map(key);
  const chosenKeys = chosen.map(key);
  return {
    kept: chosen.filter((item) => suggestedKeys.includes(key(item))),
    added: chosen.filter((item) => !suggestedKeys.includes(key(item))),
    removed: suggested.filter((item) => !chosenKeys.includes(key(item))),
  };
}

/* references ------------------------------------------------------------- */

/**
 * Screening's verdict on a reference.
 */
export function verdictOf(reference) {
  if (reference?.screening)
    return reference.screening.include ? "included" : "excluded";
  if (reference?.stage === "mapped") return "included";
  if (["included", "excluded", "failed"].includes(reference?.stage))
    return reference.stage;
  return "not screened";
}

/** Whether mapping has placed a reference yet. */
export const placementOf = (reference) =>
  reference?.stage === "mapped"
    ? "mapped"
    : reference?.stage === "failed"
      ? "failed"
      : "not mapped";

/**
 * A decision's model as words: in full for a step's summary, or `short` beside one
 * reference's reasoning. Says outright when the chat model stood in.
 */
export function decisionLabel({ model, dedicated }, { short = false } = {}) {
  if (dedicated === true)
    return short ? `${model} (decision model)` : `${model} · dedicated decision model`;
  if (dedicated === false)
    return short
      ? `${model} (chat model)`
      : `${model} · chat model (no decision model configured, probabilities self-reported)`;
  return model;
}

/**
 * How a view's buckets are named, and which one a single row sits in. The
 * server counts and filters the buckets (the views live in
 * research_mapper/workflows/evidence_map/references.py); a row only labels itself.
 */
export const VIEW_SLICES = {
  all: { label: "Stage", of: (reference) => reference.stage },
  screening: { label: "Screening", of: verdictOf },
  mapping: { label: "Mapping", of: placementOf },
};

/** Why a screened-in reference has no place on the map. */
export const UNPLACED = {
  failed: "The run could not process this reference at all.",
  missing: "The repository could not find this reference.",
  unplaced: "The model could not place this reference.",
  unannotated:
    "This reference does not have any coded concepts in the repository.",
  partial:
    "This reference does not have a coded concept in all of the mapped schemes, so cannot be placed.",
};

export function unplacedBecause(reference, tail = "suggested") {
  if (reference?.stage === "failed") return UNPLACED.failed;
  if (placementOf(reference) === "mapped") return null;
  // Anything screening left out was never a candidate to be placed.
  if (verdictOf(reference) !== "included") return null;
  if (!reference?.evidence) return UNPLACED.missing;
  if (tail !== "taxonomy") return UNPLACED.unplaced;
  return reference.evidence.known_concepts?.length
    ? UNPLACED.partial
    : UNPLACED.unannotated;
}

/**
 * The references table each step shows: the server view it reads, which parts
 * of a reference's story it tells, and for a map, which tail placed it.
 */
export const REFERENCE_VIEWS = {
  retrieve_sparse_evidence: { view: "sparse", shows: ["found"] },
  retrieve_concept_evidence: { view: "taxonomy", shows: ["found"] },
  screen_evidence: { view: "screening", shows: ["screening", "found"] },
  generate_map: {
    view: "mapping",
    shows: ["mapping", "coordinate"],
    tail: "suggested",
  },
  generate_taxonomy_map: {
    view: "mapping",
    shows: ["mapping", "coordinate"],
    tail: "taxonomy",
  },
};

export const referenceStamp = (rows = []) =>
  rows
    .filter((row) => REFERENCE_VIEWS[row.type])
    .map(
      (row) =>
        `${row.type}:${row.state}:${row.operation?.progress?.done ?? ""}`,
    )
    .join(",");

/**
 * A cell selection as dimension/subtopic pairs, all of which a reference's
 * coordinate has to satisfy.
 */
export const cellKey = (terms = []) =>
  terms
    .map(([dimension, subtopic]) => `${dimension}=${subtopic}`)
    .sort()
    .join("&");

export function authorLine(evidence) {
  const authors = evidence?.authors ?? [];
  if (!authors.length) return "";
  return authors.length > 1 ? `${authors[0]} et al.` : authors[0];
}

/** A whole filter group, for when the reference's own concepts are unknown. */
const wholeGroup = ({ scheme, labels = [] }) =>
  scheme && labels.length
    ? `${scheme} · ${plural(labels.length, "concept")}`
    : (scheme ?? "");

/**
 * Which of a filter group's concepts this reference is annotated with. A group
 * is a whole-run set, but a reference came back for its own subset of it, and
 * `labels` and `concepts` are index-aligned (both are built by mapping over
 * concept_local_refs in generate_concept_filters).
 */
const matched = (group, known) =>
  (group?.concepts ?? []).flatMap((iri, index) =>
    known.has(iri) ? [group.labels?.[index] ?? iri] : [],
  );

/**
 * What found this reference, split by retrieval mode — a session can run both,
 * and a reference the two modes agree on is worth being able to see.
 *
 * `concepts` names the concepts the reference is actually annotated with out of
 * each filter group, which needs the concept_filters groups: they carry the IRIs
 * provenance does not record. Without them, or without hydrated evidence, it
 * falls back to naming the group as a whole.
 */
export function foundBy(reference, filterGroups = []) {
  const known = new Set(reference?.evidence?.known_concepts ?? []);
  const byScheme = new Map(filterGroups.map((group) => [group.scheme, group]));
  const queries = [];
  const concepts = [];

  for (const entry of reference?.provenance ?? []) {
    if (entry.mode !== "taxonomy") {
      if (entry.query) queries.push(entry.query);
      continue;
    }
    for (const filter of entry.filters ?? []) {
      const hits = known.size
        ? matched(byScheme.get(filter.scheme), known)
        : [];
      const label = hits.length
        ? `${filter.scheme}: ${hits.join(", ")}`
        : wholeGroup(filter);
      if (label) concepts.push(label);
    }
  }

  return { queries: [...new Set(queries)], concepts: [...new Set(concepts)] };
}

/**
 * A map payload as a grid. Any two dimensions can be the axes; the third
 * becomes the facet. The map arrives as coordinates with how many references
 * share each, so every count here is a sum of those.
 */
export function buildGrid(map, { row = 0, col = 1, facet = null } = {}) {
  if (map?.dimensions?.length !== 3 || row === col) return null;
  const facetIndex = [0, 1, 2].find((index) => index !== row && index !== col);
  const rowDim = map.dimensions[row];
  const colDim = map.dimensions[col];
  const facetDim = map.dimensions[facetIndex];

  const within = (coordinate, dimension, name) =>
    (coordinate?.[dimension.name] ?? []).includes(name);
  const all = map.cells ?? [];
  const evidence = all.filter(
    (cell) => !facet || within(cell.coordinate, facetDim, facet),
  );
  const sum = (cells) => cells.reduce((total, cell) => total + cell.count, 0);

  const names = (dimension) => [
    ...new Set(dimension.subtopics.map((s) => s.name)),
  ];
  const rows = names(rowDim);
  const cols = names(colDim);
  const cells = rows.map((name) =>
    cols.map((other) =>
      sum(
        evidence.filter(
          (cell) =>
            within(cell.coordinate, rowDim, name) &&
            within(cell.coordinate, colDim, other),
        ),
      ),
    ),
  );

  return {
    rowDim,
    colDim,
    facetDim,
    rowIndex: row,
    colIndex: col,
    facetIndex,
    rows,
    cols,
    cells,
    maxCount: Math.max(0, ...cells.flat()),
    placed: sum(evidence),
    total: sum(all),
    facets: facetDim.subtopics.map((subtopic) => ({
      name: subtopic.name,
      count: sum(
        all.filter((cell) => within(cell.coordinate, facetDim, subtopic.name)),
      ),
    })),
  };
}
