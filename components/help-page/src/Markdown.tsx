import { Fragment } from 'react';
import { ContentLink } from './context.tsx';
import type { Block, Inline } from './markdown.ts';
import { CodeBlock, Table } from './parts.tsx';

function Text(props: { nodes: readonly Inline[] }) {
  return (
    <>
      {props.nodes.map((node, index) => {
        if (typeof node === 'string') return <Fragment key={index}>{node}</Fragment>;
        if (node.kind === 'code') return <code key={index}>{node.text}</code>;
        const children = <Text nodes={node.children} />;
        if (node.kind === 'link') {
          return (
            <ContentLink key={index} href={node.href}>
              {children}
            </ContentLink>
          );
        }
        return node.kind === 'strong' ? <strong key={index}>{children}</strong> : <em key={index}>{children}</em>;
      })}
    </>
  );
}

/** Parsed Markdown as elements. A list item that is one paragraph is written without it. */
export function Markdown(props: { blocks: readonly Block[] }) {
  return (
    <>
      {props.blocks.map((block, index) => {
        switch (block.kind) {
          case 'heading': {
            const Level = block.level >= 4 ? 'h4' : block.level === 3 ? 'h3' : 'h2';
            return (
              <Level key={index} id={`help-${block.id}`} tabIndex={-1}>
                <Text nodes={block.children} />
              </Level>
            );
          }
          case 'paragraph':
            return (
              <p key={index}>
                <Text nodes={block.children} />
              </p>
            );
          case 'code':
            return <CodeBlock key={index} text={block.text} />;
          case 'quote':
            return (
              <blockquote key={index}>
                <Markdown blocks={block.children} />
              </blockquote>
            );
          case 'rule':
            return <hr key={index} />;
          case 'list': {
            const items = block.items.map((item, i) => {
              const [first, ...rest] = item;
              return (
                <li key={i}>
                  {first?.kind === 'paragraph' ? <Text nodes={first.children} /> : null}
                  <Markdown blocks={first?.kind === 'paragraph' ? rest : item} />
                </li>
              );
            });
            return block.ordered ? (
              <ol key={index} start={block.start}>
                {items}
              </ol>
            ) : (
              <ul key={index}>{items}</ul>
            );
          }
          case 'table':
            return (
              <Table
                key={index}
                head={block.head.map((cell, i) => <Text key={i} nodes={cell} />)}
                rows={block.rows.map((row) => row.map((cell, i) => <Text key={i} nodes={cell} />))}
              />
            );
        }
      })}
    </>
  );
}
