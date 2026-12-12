import { Channel, invoke } from '@tauri-apps/api/core';
import { open, save } from '@tauri-apps/plugin-dialog';
import { readText } from '@tauri-apps/plugin-clipboard-manager';
import { openUrl } from '@tauri-apps/plugin-opener';
import type { Backend, RunResult, Tool } from './engine/backend';

type EngineEvent =
  | { kind: 'line'; stream: 'out' | 'err'; line: string }
  | { kind: 'exit'; code: number | null };

/** `overrides` returns the program paths the user set in the settings ('' = automatic). */
export function tauriBackend(overrides: () => Partial<Record<Tool, string>>): Backend {
  const path = (tool: Tool) => overrides()[tool] || null;
  return {
    spawn(id, tool, args, onLine) {
      return new Promise((resolve, reject) => {
        const channel = new Channel<EngineEvent>();
        channel.onmessage = e => (e.kind === 'line' ? onLine(e.stream, e.line) : resolve(e.code));
        invoke('engine_spawn', { id, tool, path: path(tool), args, onEvent: channel }).catch(reject);
      });
    },
    kill: id => invoke('engine_kill', { id }),
    run: (tool, args) => invoke<RunResult>('engine_run', { tool, path: path(tool), args }),
    toolStamp: tool => invoke<string>('tool_stamp', { tool, path: path(tool) }),
    readState: name => invoke<string | null>('state_read', { name }),
    writeState: (name, content) => invoke('state_write', { name, content }),
    defaultFolder: () => invoke<string>('default_folder'),
    archivePath: scope => invoke<string>('archive_path', { scope }),
    readText: p => invoke<string | null>('read_text', { path: p }),
    writeText: (p, content) => invoke('write_text', { path: p, content }),
    openFolder: p => invoke('open_path', { path: p }),
    showFile: p => invoke('show_file', { path: p }),
    openUrl: url => openUrl(url),
    pickFolder: async () => (await open({ directory: true })) as string | null,
    pickFile: async () => (await open({ multiple: false })) as string | null,
    pickSaveFile: name => save({ defaultPath: name }),
    readClipboard: async () => { try { return (await readText()) ?? ''; } catch { return ''; } },
    toolInfo: () => invoke<Record<Tool, string>>('tool_info')
  };
}
