import { communityName } from "../communities.js";

/**
 * What was searched, stated wherever an output is shown.
 */
export function Scope({ community }) {
  return (
    <div class="scope">
      Searched{" "}
      {community.toLowerCase() === "all"
        ? "every community"
        : `the ${communityName(community)} community`}{" "}
      in the evidence repository across titles and abstracts.
    </div>
  );
}
