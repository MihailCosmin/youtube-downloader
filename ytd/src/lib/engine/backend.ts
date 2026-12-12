// The only door to the operating system. Tauri implements it in tauri.ts, tests in node.

export type Tool = 'yt-dlp' | 'ffmpeg' | 'deno';

export interface RunResult { code: number | null; stdout: string; stderr: string }

export interface Backend {
  /** Start a program and stream its lines; resolves with the exit code when it ends. */
  spawn(id: string, tool: Tool, args: string[], onLine: (stream: 'out' | 'err', line: string) => void): Promise<number | null>;
  /** Kill the process tree started under this id. */
  kill(id: string): Promise<void>;
  /** Run a program to the end and collect its output. */
  run(tool: Tool, args: string[]): Promise<RunResult>;
  /** Changes when the program behind a tool is replaced. */
  toolStamp(tool: Tool): Promise<string>;
  readState(name: string): Promise<string | null>;
  writeState(name: string, content: string): Promise<void>;
  /** Folder for downloads when the user has not chosen one. */
  defaultFolder(): Promise<string>;
  /** Absolute path of the archive file for a scope (global or one subscription). */
  archivePath(scope: string): Promise<string>;
  readText(path: string): Promise<string | null>;
  writeText(path: string, content: string): Promise<void>;
  openFolder(path: string): Promise<void>;
  showFile(path: string): Promise<void>;
  openUrl(url: string): Promise<void>;
  pickFolder(): Promise<string | null>;
  pickFile(): Promise<string | null>;
  pickSaveFile(name: string): Promise<string | null>;
  readClipboard(): Promise<string>;
  /** Where the engine binaries were found (for the settings page). */
  toolInfo(): Promise<Record<Tool, string>>;
}

let current: Backend | null = null;
export const setBackend = (b: Backend) => { current = b; };
export function backend(): Backend {
  if (!current) throw new Error('backend not set');
  return current;
}
