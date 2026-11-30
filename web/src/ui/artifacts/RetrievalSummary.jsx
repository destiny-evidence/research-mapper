const fmt = new Intl.NumberFormat();
const n = (value) => (value == null ? "–" : fmt.format(value));

/** The totals line: what was asked for, and what is left once overlaps go. */
export function totalsText(payload) {
  return [
    `${n(payload.requested)} requested`,
    payload.retrieved !== payload.requested
      ? `${n(payload.retrieved)} returned`
      : null,
    payload.duplicates
      ? `${n(payload.duplicates)} found by more than one search, kept once`
      : null,
    `${n(payload.distinct)} distinct`,
    payload.new !== payload.distinct ? `${n(payload.new)} new to the session` : null,
    payload.failed
      ? `${payload.failed} ${payload.failed === 1 ? "search" : "searches"} failed`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/**
 * What each search brought in: its matches, how many were asked for and returned,
 * and how many no other search found, then the totals once overlaps are kept once.
 */
export function RetrievalSummary({ payload }) {
  return (
    <div>
      <div class="summary-scroll">
        <table class="summary-table">
          <thead>
            <tr>
              <th>Search</th>
              <th class="num">Matches</th>
              <th class="num">Requested</th>
              <th class="num">Retrieved</th>
              <th class="num" title="Retrieved by this search and no other">
                Only this search
              </th>
            </tr>
          </thead>
          <tbody>
            {payload.queries.map((item, i) => (
              <tr key={i}>
                <td class="mono">
                  {item.query}
                  {item.failed ? <span class="lab warn"> failed</span> : null}
                </td>
                <td class="num">{n(item.total)}</td>
                <td class="num">{n(item.amount)}</td>
                <td class="num">{item.failed ? "–" : n(item.retrieved)}</td>
                <td class="num">{item.failed ? "–" : n(item.unique)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div class="query-amount">{totalsText(payload)}</div>
    </div>
  );
}
