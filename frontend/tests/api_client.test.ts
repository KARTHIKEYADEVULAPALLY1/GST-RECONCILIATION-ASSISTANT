import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  buildApiUrl,
  isHtmlResponse,
  validateApiConfig,
} from '../src/api/config.ts';
import {
  ApiError,
  createHttpClient,
  extractErrorMessage,
} from '../src/api/http.ts';

const FRONTEND_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');

test('validateApiConfig rejects missing or invalid VITE_API_URL in production builds', () => {
  const missingProd = validateApiConfig({ VITE_API_URL: '', PROD: true });
  assert.ok(missingProd.error);
  assert.match(missingProd.error, /VITE_API_URL/i);

  const sameOriginProd = validateApiConfig({
    VITE_API_URL: '',
    VITE_ALLOW_SAME_ORIGIN_API: 'true',
    PROD: true,
  });
  assert.equal(sameOriginProd.error, null);
  assert.equal(sameOriginProd.baseUrl, '');

  const invalidProto = validateApiConfig({
    VITE_API_URL: 'ftp://backend.example.com',
    PROD: true,
  });
  assert.ok(invalidProto.error);
  assert.match(invalidProto.error, /http:\/\/ or https:\/\//i);

  const relativeProd = validateApiConfig({
    VITE_API_URL: '/api',
    PROD: true,
  });
  assert.ok(relativeProd.error);

  const validProd = validateApiConfig({
    VITE_API_URL: 'https://gst-reconciliation-assistant.onrender.com/api/',
    PROD: true,
  });
  assert.equal(validProd.error, null);
  assert.equal(validProd.baseUrl, 'https://gst-reconciliation-assistant.onrender.com');
});

test('validateApiConfig permits empty baseUrl in development and buildApiUrl avoids double /api', () => {
  const devCfg = validateApiConfig({ VITE_API_URL: '', PROD: false, DEV: true });
  assert.equal(devCfg.error, null);
  assert.equal(buildApiUrl('/api/auth/login', ''), '/api/auth/login');
  assert.equal(buildApiUrl('clients', ''), '/api/clients');
  assert.equal(
    buildApiUrl('/api/auth/token', 'https://api.example.com/api/'),
    'https://api.example.com/api/auth/token'
  );
});

test('isHtmlResponse detects HTML payloads by header or body prefix', () => {
  assert.equal(isHtmlResponse('text/html; charset=utf-8', '{}'), true);
  assert.equal(isHtmlResponse('application/xhtml+xml', '{}'), true);
  assert.equal(isHtmlResponse('application/json', '  <!doctype html><html></html>'), true);
  assert.equal(isHtmlResponse('', '<HTML><head></head></HTML>'), true);
  assert.equal(isHtmlResponse('application/json', '{"status":"ok"}'), false);
});

test('createHttpClient rejects missing production API config before calling fetch', async () => {
  let fetched = false;
  const http = createHttpClient({
    getEnv: () => ({ PROD: true, VITE_API_URL: '' }),
    getToken: () => null,
    fetchImpl: async () => {
      fetched = true;
      return new Response('{}', { status: 200 });
    },
  });

  await assert.rejects(
    () => http.request('/api/auth/me'),
    (err: unknown) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 0);
      assert.match(err.message, /VITE_API_URL/i);
      return true;
    }
  );
  assert.equal(fetched, false);
});

test('request catches 200 OK HTML fallback without unhandled JSON SyntaxError', async () => {
  const http = createHttpClient({
    getEnv: () => ({ PROD: true, VITE_API_URL: 'https://api.example.com' }),
    getToken: () => 'tok-123',
    fetchImpl: async () =>
      new Response('<!doctype html><html><body>SPA</body></html>', {
        status: 200,
        headers: { 'Content-Type': 'text/html; charset=utf-8' },
      }),
  });

  await assert.rejects(
    () => http.request('/api/auth/me'),
    (err: unknown) => {
      assert.ok(err instanceof ApiError);
      assert.match(err.message, /HTML page instead of JSON/i);
      const extracted = extractErrorMessage(err);
      assert.doesNotMatch(extracted.message, /<!doctype html>/i);
      assert.match(extracted.message, /HTML page instead of JSON/i);
      return true;
    }
  );
});

test('request converts invalid JSON or empty body into understandable ApiError', async () => {
  const badJsonClient = createHttpClient({
    getEnv: () => ({ DEV: true }),
    getToken: () => null,
    fetchImpl: async () =>
      new Response('{truncated', {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
  });

  await assert.rejects(
    () => badJsonClient.request('/api/health'),
    (err: unknown) => {
      assert.ok(err instanceof ApiError);
      assert.match(err.message, /invalid \(non-JSON\) response/i);
      return true;
    }
  );

  const emptyClient = createHttpClient({
    getEnv: () => ({ DEV: true }),
    getToken: () => null,
    fetchImpl: async () => new Response('', { status: 200 }),
  });

  await assert.rejects(
    () => emptyClient.request('/api/health'),
    (err: unknown) => {
      assert.ok(err instanceof ApiError);
      assert.match(err.message, /empty response/i);
      return true;
    }
  );

  const noContentClient = createHttpClient({
    getEnv: () => ({ DEV: true }),
    getToken: () => null,
    fetchImpl: async () => new Response(null, { status: 204 }),
  });
  assert.equal(await noContentClient.request('/api/clients/1', { method: 'DELETE' }), undefined);
});

test('error HTML responses produce clear ApiError without leaking HTML to extractErrorMessage', async () => {
  const http = createHttpClient({
    getEnv: () => ({ PROD: true, VITE_API_URL: 'https://api.example.com' }),
    getToken: () => null,
    fetchImpl: async () =>
      new Response('<!DOCTYPE html><html><body>502 Bad Gateway</body></html>', {
        status: 502,
        headers: { 'Content-Type': 'text/html' },
      }),
  });

  await assert.rejects(
    () => http.request('/api/auth/login', { method: 'POST', body: '{}' }),
    (err: unknown) => {
      assert.ok(err instanceof ApiError);
      const extracted = extractErrorMessage(err);
      assert.equal(extracted.statusCode, 502);
      assert.match(extracted.message, /temporarily unavailable/i);
      assert.doesNotMatch(extracted.message, /<html>/i);
      return true;
    }
  );
});

test('createHttpClient attaches bearer token and triggers onUnauthorized on 401', async () => {
  let seenAuthHeader = '';
  let unauthorizedPath = '';
  const http = createHttpClient({
    getEnv: () => ({ PROD: true, VITE_API_URL: 'https://api.example.com' }),
    getToken: () => 'secret-jwt',
    onUnauthorized: (p) => {
      unauthorizedPath = p;
    },
    fetchImpl: async (_url, init) => {
      const headers = (init?.headers ?? {}) as Record<string, string>;
      seenAuthHeader = headers['Authorization'] || '';
      return new Response(JSON.stringify({ detail: 'Could not validate credentials' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  await assert.rejects(() => http.request('/api/auth/me'));
  assert.equal(seenAuthHeader, 'Bearer secret-jwt');
  assert.equal(unauthorizedPath, '/api/auth/me');
});

test('production environment and vercel.json route traffic to Render backend URL', () => {
  const envProd = readFileSync(resolve(FRONTEND_DIR, '.env.production'), 'utf8');
  assert.match(envProd, /^VITE_API_URL=https:\/\/gst-reconciliation-assistant\.onrender\.com\s*$/m);

  const vercel = JSON.parse(readFileSync(resolve(FRONTEND_DIR, 'vercel.json'), 'utf8'));
  assert.equal(vercel.rewrites.length, 2);
  assert.deepEqual(vercel.rewrites[0], {
    source: '/api/(.*)',
    destination: 'https://gst-reconciliation-assistant.onrender.com/api/$1',
  });
  assert.deepEqual(vercel.rewrites[1], {
    source: '/((?!api/).*)',
    destination: '/index.html',
  });
});
