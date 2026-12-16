import type { ReactNode } from 'react';

/** A code block scrolls within itself, and can be focused so a keyboard can scroll it. */
export function CodeBlock(props: { text: string; label?: string }) {
  return (
    <pre className="help-code" tabIndex={0} aria-label={props.label}>
      <code>{props.text}</code>
    </pre>
  );
}

export function Table(props: { head: readonly ReactNode[]; rows: readonly (readonly ReactNode[])[] }) {
  return (
    <div className="help-table" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {props.head.map((cell, i) => (
              <th key={i} scope="col">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.rows.map((row, r) => (
            <tr key={r}>
              {row.map((cell, i) => (
                <td key={i}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
