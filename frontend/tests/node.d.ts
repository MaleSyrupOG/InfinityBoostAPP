/** The little of Node that a test needs to read the sources of the web: its types are not installed. */
declare module 'node:fs' {
  export function existsSync(path: string): boolean;
  export function readFileSync(path: string, encoding: 'utf8'): string;
  export function readdirSync(path: string, options: { recursive: true; encoding: 'utf8' }): string[];
}
declare module 'node:path' {
  export function join(...parts: string[]): string;
}
