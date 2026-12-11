import { describe, expect, it } from 'vitest';
import { addressOf, classifyPage, cleanTitle, videoId } from '../src/lib/engine/page';

describe('browse page', () => {
  it('finds the video id of every kind of YouTube link', () => {
    for (const url of [
      'https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42',
      'https://m.youtube.com/watch?v=dQw4w9WgXcQ',
      'https://music.youtube.com/watch?v=dQw4w9WgXcQ&list=RDAMVM',
      'https://youtu.be/dQw4w9WgXcQ?si=x',
      'https://www.youtube.com/shorts/dQw4w9WgXcQ',
      'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ',
      'https://www.youtube.com/live/dQw4w9WgXcQ'
    ]) expect(videoId(url), url).toBe('dQw4w9WgXcQ');
    expect(videoId('https://www.youtube.com/watch?v=short')).toBe('');
    expect(videoId('https://example.com/watch?v=dQw4w9WgXcQ')).toBe('');
  });

  it('classifies what the browser shows', () => {
    const v = classifyPage('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42', '(3) Never Gonna Give You Up - YouTube');
    expect(v).toMatchObject({ kind: 'video', title: 'Never Gonna Give You Up', videoUrl: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', playlistUrl: '' });

    const vp = classifyPage('https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&index=2');
    expect(vp.kind).toBe('videoInPlaylist');
    expect(vp.videoUrl).toBe('https://www.youtube.com/watch?v=dQw4w9WgXcQ');
    expect(vp.playlistUrl).toBe('https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&index=2');

    expect(classifyPage('https://www.youtube.com/playlist?list=PL123', 'Mix - YouTube')).toMatchObject({ kind: 'playlist', title: 'Mix' });
    expect(classifyPage('https://www.youtube.com/', 'YouTube').kind).toBe('other');
    expect(classifyPage('https://www.youtube.com/@channel/videos').kind).toBe('other');
    expect(classifyPage('https://example.com/watch?v=dQw4w9WgXcQ').kind).toBe('other');
    expect(classifyPage('').kind).toBe('blank');
    expect(classifyPage('about:blank').kind).toBe('blank');
  });

  it('cleans page titles', () => {
    expect(cleanTitle('(12+) Song - YouTube Music')).toBe('Song');
    expect(cleanTitle('A - B - YouTube')).toBe('A - B');
  });

  it('reads the address box', () => {
    expect(addressOf('https://youtu.be/x')).toBe('https://youtu.be/x');
    expect(addressOf('youtube.com/feed/subscriptions')).toBe('https://youtube.com/feed/subscriptions');
    expect(addressOf('lofi hip hop')).toBe('https://www.youtube.com/results?search_query=lofi%20hip%20hop');
    expect(addressOf('  ')).toBe('');
  });
});
