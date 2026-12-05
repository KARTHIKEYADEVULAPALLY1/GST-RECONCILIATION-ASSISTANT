import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const FRONTEND_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function parseCspDirectives(csp: string): Map<string, string[]> {
  const directives = new Map<string, string[]>();
  for (const part of csp.split(';')) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const [name, ...values] = trimmed.split(/\s+/);
    directives.set(name.toLowerCase(), values);
  }
  return directives;
}

test('vercel.json configures hardened security headers and Render connect-src CSP', () => {
  const vercel = JSON.parse(readFileSync(resolve(FRONTEND_DIR, 'vercel.json'), 'utf8'));
  assert.ok(Array.isArray(vercel.headers));

  const rootRule = vercel.headers.find((h: { source: string }) => h.source === '/(.*)');
  assert.ok(rootRule, 'Expected catch-all security headers rule for /(.*)');

  const headerMap = new Map<string, string>(
    rootRule.headers.map((h: { key: string; value: string }) => [h.key.toLowerCase(), h.value])
  );

  assert.equal(headerMap.get('x-frame-options'), 'DENY');
  assert.equal(headerMap.get('x-content-type-options'), 'nosniff');
  assert.equal(headerMap.get('referrer-policy'), 'no-referrer');
  assert.equal(headerMap.get('permissions-policy'), 'camera=(), microphone=(), geolocation=()');
  assert.match(headerMap.get('strict-transport-security') || '', /max-age=31536000/);

  const cspRaw = headerMap.get('content-security-policy');
  assert.ok(cspRaw, 'Content-Security-Policy header must be configured');
  const csp = parseCspDirectives(cspRaw);

  assert.deepEqual(csp.get('default-src'), ["'self'"]);
  assert.deepEqual(csp.get('script-src'), ["'self'"]);
  assert.ok(!csp.get('script-src')?.includes("'unsafe-inline'"));
  assert.ok(!csp.get('script-src')?.includes("'unsafe-eval'"));
  assert.ok(csp.get('style-src')?.includes("'self'"));
  assert.ok(csp.get('style-src')?.includes("'unsafe-inline'"));
  assert.ok(csp.get('connect-src')?.includes("'self'"));
  assert.ok(csp.get('connect-src')?.includes('https://gst-reconciliation-assistant.onrender.com'));
  assert.deepEqual(csp.get('object-src'), ["'none'"]);
  assert.deepEqual(csp.get('frame-ancestors'), ["'none'"]);
  assert.deepEqual(csp.get('base-uri'), ["'self'"]);
  assert.deepEqual(csp.get('form-action'), ["'self'"]);
});

test('security-headers.conf aligns with hardened CSP and built HTML contains no inline scripts', () => {
  const conf = readFileSync(resolve(FRONTEND_DIR, 'security-headers.conf'), 'utf8');
  assert.match(conf, /X-Content-Type-Options "nosniff"/);
  assert.match(conf, /X-Frame-Options "DENY"/);
  assert.match(conf, /Referrer-Policy "no-referrer"/);
  assert.match(conf, /Permissions-Policy "camera=\(\), microphone=\(\), geolocation=\(\)"/);
  assert.match(conf, /object-src 'none'/);
  assert.match(conf, /script-src 'self'/);

  const builtHtml = readFileSync(resolve(FRONTEND_DIR, 'dist/index.html'), 'utf8');
  const inlineScripts = [...builtHtml.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)].filter(
    ([, attrs, body]) => !/\bsrc=/i.test(attrs) && body.trim().length > 0
  );
  assert.equal(inlineScripts.length, 0, 'Production dist/index.html must not contain inline scripts blocked by script-src self');
});
