import { diffChoice } from "../../derive.js";

const key = (item) => item.query;
const fmt = new Intl.NumberFormat();

/** "take 200 of 1,500 matches", as far as the query says. */
export function amountText(item) {
  if (item.total == null) return null;
  const matches = `${fmt.format(item.total)} ${item.total === 1 ? "match" : "matches"}`;
  return item.amount == null
    ? matches
    : `take ${fmt.format(item.amount)} of ${matches}`;
}

/**
 * Search queries, with how many each matches and how many of those to take. Shown
 * against `suggested`, the queries the user edited, added or dropped are marked.
 */
export function Queries({ payload, suggested }) {
  const { removed, added } = diffChoice(
    suggested?.queries,
    payload.queries,
    key,
  );
  const suggestion = (item) =>
    suggested?.queries?.find((other) => key(other) === key(item));
  return (
    <div>
      {payload.queries.map((item) => {
        const before = suggestion(item);
        const changed =
          before && before.amount != null && before.amount !== item.amount;
        return (
          <div class="query-row" key={item.query}>
            <div class="query-head">
              <span class="mono query-text">{item.query}</span>
              {added.includes(item) && suggested ? (
                <span class="lab">you added</span>
              ) : null}
            </div>
            {amountText(item) ? (
              <div class="query-amount">
                {amountText(item)}
                {changed ? (
                  <span class="hint">
                    {" "}
                    · suggested {fmt.format(before.amount)}
                  </span>
                ) : null}
              </div>
            ) : null}
            {item.rationale ? (
              <div class="edit-why">{item.rationale}</div>
            ) : null}
          </div>
        );
      })}
      {removed.map((item) => (
        <div class="query-row" key={item.query}>
          <div class="query-head">
            <span class="mono query-text removed">{item.query}</span>
            <span class="lab">you removed</span>
          </div>
        </div>
      ))}
    </div>
  );
}
