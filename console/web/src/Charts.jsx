export const ms = (value) => `${value < 10 ? value.toFixed(1) : Math.round(value)} ms`;

export function Tile({ label, value, note }) {
  return (
    <div className="tile">
      <dt>{label}</dt>
      <dd>
        <strong>{value}</strong>
        <span>{note}</span>
      </dd>
    </div>
  );
}

// A real table, so screen readers get every number. The bar only repeats the count.
export function Bars({ title, note, rows }) {
  const most = Math.max(...rows.map((row) => row.count), 1);
  const total = rows.reduce((sum, row) => sum + row.count, 0);
  return (
    <section>
      <h2>{title}</h2>
      {note && <p className="quiet">{note}</p>}
      <table className="bars">
        <tbody>
          {rows.map(({ key, label, count }) => (
            <tr key={key} title={`${count} of ${total}`}>
              <th scope="row">{label}</th>
              <td>
                <div>
                  {count > 0 && <i style={{ width: `${(count / most) * 80}%` }} />}
                  <span>{count}</span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

// One square per case, so "5 of 40" can be seen and not only read. Point at a square for
// its name. Bad ones come first, so the rows can be compared by eye.
export function Squares({ title, rows, cases, most, tone, bad, words }) {
  return (
    <section className="squares">
      <h2>{title}</h2>
      <p className="quiet">
        One square is one case. <i className={tone} /> {words.bad} <i /> {words.good}
      </p>
      <table>
        <tbody>
          {Object.entries(rows).map(([way, label]) => {
            const sorted = cases.toSorted((a, b) => bad(b, way) - bad(a, way));
            const count = cases.filter((item) => bad(item, way)).length;
            return (
              <tr key={way}>
                <th scope="row">{label}</th>
                <td>
                  <div style={{ "--columns": most }}>
                    {sorted.map((item) => (
                      <i
                        key={item.name}
                        className={bad(item, way) ? tone : undefined}
                        title={`${item.name}: ${bad(item, way) ? words.bad : words.good}`}
                      />
                    ))}
                  </div>
                </td>
                <td>
                  <strong>{count}</strong> of {cases.length}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
