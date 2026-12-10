// Where tests write: $YTD_TEST_DIR, else the system temp folder (set TEMP to move it off C:).
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export const testDir = (name: string) => join(process.env.YTD_TEST_DIR ?? tmpdir(), 'ytd-test', name);
