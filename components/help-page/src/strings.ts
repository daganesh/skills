/** Every text the help centre shows around the host's content. `{name}` placeholders are filled by the component. */
export interface HelpStrings {
  readonly title: string;
  readonly treeLabel: string;
  readonly showTree: string;
  readonly hideTree: string;
  readonly expand: string; // {title}
  readonly collapse: string; // {title}
  readonly loading: string;
  readonly loadFailed: string;
  readonly retry: string;
  readonly notFoundTitle: string;
  readonly notFoundBody: string;
  readonly backHome: string;
  readonly asideLabel: string;
  readonly apiIntro: string;
  readonly toolsTitle: string;
  readonly toolsIntro: string;
  readonly agentRead: string; // short marks in lists
  readonly agentWrite: string;
  readonly agentNone: string;
  readonly rulesTitle: string;
  readonly auth: Readonly<Record<string, string>>; // by `x-auth`
  readonly agentAllowed: Readonly<Record<'read' | 'write', string>>;
  readonly agentForbidden: string;
  readonly scopes: Readonly<Record<string, string>>; // by `x-agent.scope`
  readonly agentOmits: string; // {fields}
  readonly mcpTool: string;
  readonly reference: string;
  readonly parametersTitle: string;
  readonly requestBodyTitle: string;
  readonly responsesTitle: string;
  readonly columnName: string;
  readonly columnType: string;
  readonly columnRequired: string;
  readonly columnDetails: string;
  readonly yes: string;
  readonly no: string;
  readonly typeOr: string;
  readonly typeList: string; // {type}
  readonly typeMap: string; // {type}
  readonly allowedValues: string; // {values}
  readonly pattern: string; // {value}
  readonly format: string; // {value}
  readonly length: string; // {min} {max}
  readonly range: string; // {min} {max}
  readonly itemCount: string; // {min} {max}
  readonly exampleTitle: string;
  readonly variant: string; // {number} {count}
  readonly responseExample: string; // {status}
  readonly sessionOnly: string;
  readonly explorerTitle: string;
  readonly run: string;
  readonly running: string;
  readonly status: string; // {status}
  readonly notRunWrite: string;
  readonly notRunRead: string;
  readonly invalidValue: string;
  readonly requestFailed: string;
  readonly truncated: string;
  readonly outputLabel: string;
}

export function fill(template: string, values: Readonly<Record<string, string | number>>): string {
  return template.replace(/\{(\w+)\}/g, (whole, name: string) => String(values[name] ?? whole));
}
