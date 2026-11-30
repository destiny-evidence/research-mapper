/**
 * What was searched, stated wherever an output is shown.
 */
export function Scope({ community }) {
  return (
    <div class="scope">
      Searched{" "}
      {community.toLowerCase() === "all"
        ? "every community"
        : `the ${community.toUpperCase()} community`}{" "}
      in the evidence repository across titles and abstracts.
    </div>
  );
}
