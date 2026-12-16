// The help centre's interface. Everything a host gives the component is declared here.
import type { HelpStrings } from './strings.ts';

/** A node of the navigation tree. `slug` is one URL segment; the node's page is `basePath/<slugs>`. */
export type HelpNavNode = {
  readonly slug: string;
  readonly title: string;
  readonly summary?: string;
} & (
  | { readonly children: readonly HelpNavNode[] } // a section
  | {
      /** A Markdown page. The function is called when the page is opened; keep its identity stable. */
      readonly markdown: () => Promise<string>;
      /** Operation ids whose examples (and explorer) are shown beside the page. */
      readonly operations?: readonly string[];
    }
  | { readonly api: true } // the API reference, generated from the OpenAPI document
);

export interface HelpLink {
  readonly href: string;
  /** Shown after the link, for example why it leads somewhere else than expected. */
  readonly note?: string | undefined;
}

export interface HelpRequest {
  readonly method: 'GET';
  /** Starts with a single `/`: the server URL of the document, then the filled operation path. */
  readonly path: string;
}
export interface HelpResponse {
  readonly status: number;
  readonly body: string;
}
export interface HelpExplorer {
  /** The only operations that can be run, and then only if they are `GET` operations. List safe reads only. */
  readonly allow: readonly string[];
  readonly send: (request: HelpRequest) => Promise<HelpResponse>;
  /** Parameter name to the value its field starts with. */
  readonly initialValues?: Readonly<Record<string, string>> | undefined;
}

export interface HelpConfig {
  /** Where the help centre is mounted, without a trailing slash, for example `/help`. */
  readonly basePath: string;
  readonly nav: readonly HelpNavNode[];
  /** Keep the function's identity stable: a new one loads the document again. */
  readonly loadDocument: () => Promise<ApiDocument>;
  readonly strings: HelpStrings;
  /** In-app navigation to a path that starts with `/`. */
  readonly navigate: (href: string) => void;
  /**
   * Links in Markdown that the component does not know. Return the target, `null` to show plain text, or `undefined`
   * to apply the default (`http`, `https` and `mailto` links stay; anything else is shown as text).
   */
  readonly resolveLink?: (href: string) => HelpLink | null | undefined;
  /** Put before the document's server URL in example requests, for example `https://example.com`. */
  readonly publicUrl: string;
  /** Absent: no request can be run. */
  readonly explorer?: HelpExplorer | undefined;
}

// The part of an OpenAPI 3 document the reference reads, with two optional extensions: `x-agent` marks what an agent
// token may call and `x-mcp-tool` the MCP tool over an operation.
export interface JsonSchema {
  readonly $ref?: string;
  readonly type?: string | readonly string[];
  readonly enum?: readonly unknown[];
  readonly const?: unknown;
  readonly properties?: Readonly<Record<string, JsonSchema>>;
  readonly required?: readonly string[];
  readonly additionalProperties?: boolean | JsonSchema;
  readonly items?: JsonSchema;
  readonly oneOf?: readonly JsonSchema[];
  readonly anyOf?: readonly JsonSchema[];
  readonly allOf?: readonly JsonSchema[];
  readonly format?: string;
  readonly pattern?: string;
  readonly minLength?: number;
  readonly maxLength?: number;
  readonly minimum?: number;
  readonly maximum?: number;
  readonly minItems?: number;
  readonly maxItems?: number;
  readonly description?: string;
}
export interface ApiContent {
  readonly 'application/json'?: { readonly schema?: JsonSchema };
}
export interface ApiParameter {
  readonly name: string;
  readonly in: string;
  readonly required?: boolean;
  readonly schema?: JsonSchema;
  readonly description?: string;
}
export interface ApiResponse {
  readonly $ref?: string;
  readonly description?: string;
  readonly content?: ApiContent;
}
export interface ApiOperation {
  readonly operationId: string;
  readonly summary?: string;
  readonly description?: string;
  readonly tags?: readonly string[];
  readonly security?: readonly unknown[];
  readonly parameters?: readonly ApiParameter[];
  readonly requestBody?: { readonly content?: ApiContent };
  readonly responses?: Readonly<Record<string, ApiResponse>>;
  /** A key of `strings.auth`; absent: `public` when `security` is empty, otherwise `session`. */
  readonly 'x-auth'?: string;
  readonly 'x-agent'?: {
    readonly access: 'read' | 'write';
    /** A key of `strings.scopes`. */
    readonly scope?: string;
    /** Request body fields an agent cannot use. */
    readonly omit?: readonly string[];
  };
  readonly 'x-mcp-tool'?: {
    readonly name: string;
    readonly title?: string;
    readonly description?: string;
    readonly inputSchema?: JsonSchema;
  };
}
export interface ApiDocument {
  readonly servers?: readonly { readonly url: string }[];
  readonly tags?: readonly { readonly name: string }[];
  readonly paths: Readonly<Record<string, Readonly<Record<string, ApiOperation>>>>;
  readonly components?: {
    readonly schemas?: Readonly<Record<string, JsonSchema>>;
    readonly responses?: Readonly<Record<string, ApiResponse>>;
  };
}
