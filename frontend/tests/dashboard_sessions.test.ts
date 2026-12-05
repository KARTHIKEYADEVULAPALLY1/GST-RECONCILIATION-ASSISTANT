import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  buildSessionStatsPath,
  buildSessionsListPath,
} from '../src/api/config.ts';

const FRONTEND_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');

test('buildSessionsListPath and buildSessionStatsPath build backend pagination/filter URLs', () => {
  assert.equal(
    buildSessionsListPath({ page: 2, pageSize: 20 }),
    '/api/reconciliations/sessions?page=2&page_size=20'
  );
  assert.equal(
    buildSessionsListPath({ page: 3, pageSize: 20, clientId: 'cid-1', search: 'Acme' }),
    '/api/reconciliations/sessions?page=3&page_size=20&client_id=cid-1&search=Acme'
  );
  assert.equal(buildSessionStatsPath(), '/api/reconciliations/sessions/stats');
  assert.equal(buildSessionStatsPath('cid-1'), '/api/reconciliations/sessions/stats?client_id=cid-1');
});

test('DashboardPage uses backend aggregate stats and pagination instead of page-1 100-item slice math', () => {
  const pageSrc = readFileSync(resolve(FRONTEND_DIR, 'src/pages/DashboardPage.tsx'), 'utf8');

  assert.match(pageSrc, /useSessionDashboardStats/);
  assert.match(pageSrc, /stats \? stats\.total : 0/);
  assert.match(pageSrc, /stats \? stats\.review_pending : 0/);
  assert.match(pageSrc, /stats \? stats\.completed : 0/);
  assert.match(pageSrc, /stats \? stats\.ready_to_match : 0/);
  assert.match(pageSrc, /Page \{currentPage\} of \{totalPages\}/);
  assert.match(pageSrc, /disabled=\{currentPage >= totalPages \|\| isFetching\}/);
  assert.doesNotMatch(pageSrc, /useSessionsList\(1,\s*100/);
  assert.doesNotMatch(pageSrc, /sessions\.filter\(\(s\)\s*=>\s*s\?\.status === 'completed'\)\.length/);
});
