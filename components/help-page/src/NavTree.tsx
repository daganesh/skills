// The tree: nested lists of links, each branch opened by its own button. The branch of the current page is open.
import { useState } from 'react';
import { PageLink, useHelp } from './context.tsx';
import { fill } from './strings.ts';
import type { PageNode } from './tree.ts';

export function NavTree(props: { current: string; onChoose: () => void }) {
  const { tree, config } = useHelp();
  const [chosen, setChosen] = useState<Readonly<Record<string, boolean>>>({});

  const list = (nodes: readonly PageNode[], depth: number) => (
    <ul>
      {nodes.map((node) => {
        const within = props.current === node.path || props.current.startsWith(`${node.path}/`);
        // The top branches start open, so the first screen shows where things are.
        const open = chosen[node.path] ?? (within || depth === 0);
        const branch = node.children.length > 0;
        return (
          <li key={node.path}>
            <div className="help-tree-row">
              <PageLink path={node.path} current={props.current === node.path} onClick={props.onChoose}>
                {node.title}
              </PageLink>
              {branch ? (
                <button
                  type="button"
                  className="help-tree-branch"
                  aria-expanded={open}
                  aria-label={fill(open ? config.strings.collapse : config.strings.expand, { title: node.title })}
                  onClick={() => setChosen({ ...chosen, [node.path]: !open })}
                >
                  <span aria-hidden="true" />
                </button>
              ) : null}
            </div>
            {branch && open ? list(node.children, depth + 1) : null}
          </li>
        );
      })}
    </ul>
  );
  return list(tree, 0);
}
