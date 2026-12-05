import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  ALL_AUDIT_ACTIONS,
  buildAuditLogsPath,
  buildReportDownloadPath,
} from '../src/api/config.ts';

const FRONTEND_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const REPO_ROOT = resolve(FRONTEND_DIR, '..');

test('buildReportDownloadPath distinguishes omitted sections from explicitly empty Deselect All', () => {
  const sid = '11111111-1111-1111-1111-111111111111';

  const omitted = buildReportDownloadPath(sid, undefined);
  assert.equal(omitted, `/api/reports/sessions/${sid}/download`);

  const deselectedAll = buildReportDownloadPath(sid, []);
  assert.equal(deselectedAll, `/api/reports/sessions/${sid}/download?include_sections=false`);
  assert.notEqual(deselectedAll, omitted);

  const subset = buildReportDownloadPath(sid, ['pr_only', 'audit_log']);
  assert.equal(subset, `/api/reports/sessions/${sid}/download?sections=pr_only&sections=audit_log`);
});

test('buildAuditLogsPath sends pagination and backend action filter cleanly', () => {
  const sid = '22222222-2222-2222-2222-222222222222';

  assert.equal(
    buildAuditLogsPath(sid, { page: 1, pageSize: 50, action: 'all' }),
    `/api/audit/sessions/${sid}/logs?page=1&page_size=50`
  );
  assert.equal(
    buildAuditLogsPath(sid, { page: 3, pageSize: 50, action: 'legal_hold_set' }),
    `/api/audit/sessions/${sid}/logs?page=3&page_size=50&action=legal_hold_set`
  );
});

test('frontend audit filter covers every backend AuditAction and AuditLogPage fixes pagination controls', () => {
  const auditModelPy = readFileSync(resolve(REPO_ROOT, 'backend/app/models/audit.py'), 'utf8');
  const enumMatches = [...auditModelPy.matchAll(/^\s+[A-Z0-9_]+\s*=\s*"([a-z0-9_]+)"/gm)].map((m) => m[1]);
  assert.ok(enumMatches.length >= 20);

  for (const backendAction of enumMatches) {
    assert.ok(
      ALL_AUDIT_ACTIONS.includes(backendAction),
      `Frontend AuditLogPage filter missing backend AuditAction: ${backendAction}`
    );
  }

  const auditPage = readFileSync(resolve(FRONTEND_DIR, 'src/pages/AuditLogPage.tsx'), 'utf8');
  assert.match(auditPage, /disabled=\{currentPage >= totalPages \|\| isFetching\}/);
  assert.match(auditPage, /Page \{currentPage\} of \{totalPages\}/);
  assert.match(auditPage, /setCurrentPage\(1\)/);
  assert.doesNotMatch(auditPage, /logsData\.total > 20/);
});
