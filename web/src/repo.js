/** Links into the evidence repository's web UI. */

const ENV = import.meta.env?.VITE_DESTINY_ENV ?? "production";

const SEGMENT = { production: null, staging: "staging", development: "dev" };
const segment = ENV in SEGMENT ? SEGMENT[ENV] : ENV;

const HOST = segment
  ? `data.${segment}.evidence-repository.org`
  : "data.evidence-repository.org";

export const repoUrl = (...segments) => `https://${HOST}/${segments.join("/")}`;

/**
 * One reference, in the community that gathered it. A search of every community
 * has none to put in the path: the repository has no page for that yet, so this
 * is our own convention, computed here and never stored, so free to change.
 */
export const referenceUrl = (community, destinyId) => {
  const segment = String(community).toLowerCase();
  return segment === "all"
    ? repoUrl("references", destinyId)
    : repoUrl(segment, "references", destinyId);
};
