/** What the command line (or a ytdl:// link) asks for: `youtube-downloader <url>... [-p preset]`. */
export interface LaunchRequest { urls: string[]; preset: string }

export function parseLaunchArgs(argv: string[]): LaunchRequest {
  const out: LaunchRequest = { urls: [], preset: '' };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if ((a === '-p' || a === '--preset') && argv[i + 1]) out.preset = argv[++i];
    else if (a.startsWith('--preset=')) out.preset = a.slice('--preset='.length);
    else if (/^https?:\/\//i.test(a)) out.urls.push(a);
    else if (/^ytdl:/i.test(a)) {
      // ytdl://download?url=<encoded>&preset=<id>
      try {
        const u = new URL(a);
        out.urls.push(...u.searchParams.getAll('url').filter(x => /^https?:\/\//i.test(x)));
        out.preset = u.searchParams.get('preset') ?? out.preset;
      } catch { /* not a link we understand */ }
    }
  }
  return out;
}
