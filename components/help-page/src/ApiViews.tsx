// The centre column of the API reference: everything here is read from the OpenAPI document.
import { PageLink, useHelp } from './context.tsx';
import { authOf, bodySchema, deref, fieldsOf, resolveResponse, rulesOf, successResponse, typeLabel } from './openapi.ts';
import type { Field, OperationEntry } from './openapi.ts';
import { Table } from './parts.tsx';
import { fill } from './strings.ts';
import { TOOLS_SLUG } from './tree.ts';
import type { PageNode } from './tree.ts';
import type { ApiDocument, JsonSchema } from './types.ts';

export function AgentBadge(props: { entry: OperationEntry }) {
  const { strings: s } = useHelp().config;
  const access = props.entry.operation['x-agent']?.access;
  const text = access === undefined ? s.agentNone : access === 'write' ? s.agentWrite : s.agentRead;
  return (
    <span className="help-badge" data-agent={access ?? 'none'}>
      {text}
    </span>
  );
}

function OperationList(props: { nodes: readonly PageNode[] }) {
  return (
    <ul className="help-cards">
      {props.nodes.map((node) =>
        node.kind !== 'operation' ? null : (
          <li key={node.path}>
            <PageLink path={node.path} className="help-card">
              <span className="help-card-title">{node.title}</span>
              <span className="help-request">
                <span className="help-method">{node.entry.method}</span> <code>{node.entry.path}</code>
              </span>
              <AgentBadge entry={node.entry} />
            </PageLink>
          </li>
        ),
      )}
    </ul>
  );
}

export function ApiOverview(props: { node: PageNode }) {
  const { strings: s } = useHelp().config;
  return (
    <>
      <p>{s.apiIntro}</p>
      {props.node.children.map((group) => (
        <section key={group.path}>
          <h2>
            <PageLink path={group.path}>{group.title}</PageLink>
          </h2>
          <OperationList nodes={group.children} />
        </section>
      ))}
    </>
  );
}

export const GroupView = (props: { node: PageNode }) => <OperationList nodes={props.node.children} />;

function Fields(props: { fields: readonly Field[] }) {
  const { strings: s } = useHelp().config;
  return (
    <Table
      head={[s.columnName, s.columnType, s.columnRequired, s.columnDetails]}
      rows={props.fields.map((field) => [
        <code key="n">{field.name}</code>,
        field.type,
        field.required ? s.yes : s.no,
        <>
          {field.description === undefined ? null : <p>{field.description}</p>}
          {field.rules.map((rule) => (
            <p key={rule}>{rule}</p>
          ))}
        </>,
      ])}
    />
  );
}

function SchemaView(props: { doc: ApiDocument; schema: JsonSchema }) {
  const { strings: s } = useHelp().config;
  const { doc, schema } = props;
  const fields = fieldsOf(doc, schema, s);
  const description = deref(doc, schema).schema.description;
  return (
    <>
      <p>
        <code>{typeLabel(doc, schema, s)}</code>
      </p>
      {description === undefined ? null : <p>{description}</p>}
      {fields.length === 0 ? null : <Fields fields={fields} />}
    </>
  );
}

export function OperationView(props: { doc: ApiDocument; entry: OperationEntry }) {
  const { config, apiPath } = useHelp();
  const s = config.strings;
  const { doc, entry } = props;
  const { operation } = entry;
  const agent = operation['x-agent'];
  const tool = operation['x-mcp-tool'];
  const body = bodySchema(entry);
  const success = successResponse(entry);
  const parameters = operation.parameters ?? [];
  const auth = authOf(operation);
  return (
    <>
      <p className="help-request">
        <span className="help-method">{entry.method}</span> <code>{entry.path}</code>
      </p>
      {operation.description === undefined ? null : <p>{operation.description}</p>}
      <h2>{s.rulesTitle}</h2>
      <ul className="help-rules">
        <li>{s.auth[auth] ?? auth}</li>
        <li data-agent={agent?.access ?? 'none'}>{agent === undefined ? s.agentForbidden : s.agentAllowed[agent.access]}</li>
        {agent?.scope === undefined || s.scopes[agent.scope] === undefined ? null : <li>{s.scopes[agent.scope]}</li>}
        {agent?.omit === undefined ? null : <li>{fill(s.agentOmits, { fields: agent.omit.join(', ') })}</li>}
        {tool === undefined || apiPath === null ? null : (
          <li>
            {s.mcpTool}: <PageLink path={`${apiPath}/${TOOLS_SLUG}`}>{tool.name}</PageLink>
          </li>
        )}
      </ul>
      {parameters.length === 0 ? null : (
        <>
          <h2>{s.parametersTitle}</h2>
          <Fields
            fields={parameters.map((p) => ({
              name: p.name,
              type: `${typeLabel(doc, p.schema ?? {}, s)} (${p.in})`,
              required: p.required === true,
              rules: rulesOf(doc, p.schema ?? {}, s),
              description: p.description,
            }))}
          />
        </>
      )}
      {body === undefined ? null : (
        <>
          <h2>{s.requestBodyTitle}</h2>
          <SchemaView doc={doc} schema={body} />
        </>
      )}
      <h2>{s.responsesTitle}</h2>
      <ul>
        {Object.entries(operation.responses ?? {}).map(([status, response]) => (
          <li key={status}>
            <code>{status}</code> {resolveResponse(doc, response).description}
          </li>
        ))}
      </ul>
      {success === null ? null : <SchemaView doc={doc} schema={success.schema} />}
    </>
  );
}

/** Every MCP tool the document names, with its inputs. */
export function ToolsView(props: { doc: ApiDocument; node: PageNode }) {
  const { tree, config } = useHelp();
  const s = config.strings;
  const operations: { node: PageNode; entry: OperationEntry }[] = [];
  const collect = (nodes: readonly PageNode[]): void => {
    for (const node of nodes) {
      if (node.kind === 'operation' && node.entry.operation['x-mcp-tool'] !== undefined) operations.push({ node, entry: node.entry });
      collect(node.children);
    }
  };
  collect(tree);
  return (
    <>
      <p>{s.toolsIntro}</p>
      {operations.map(({ node, entry }) => {
        const tool = entry.operation['x-mcp-tool'];
        if (tool === undefined) return null;
        const inputs = fieldsOf(props.doc, tool.inputSchema ?? {}, s);
        return (
          <section key={tool.name}>
            <h2>
              <code>{tool.name}</code>
            </h2>
            <p>
              <AgentBadge entry={entry} />
            </p>
            {tool.description === undefined ? null : <p>{tool.description}</p>}
            {inputs.length === 0 ? null : <Fields fields={inputs} />}
            <p>
              <PageLink path={node.path} className="help-block-link">
                {s.reference}: {node.title}
              </PageLink>
            </p>
          </section>
        );
      })}
    </>
  );
}
