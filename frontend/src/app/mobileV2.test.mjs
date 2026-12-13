// Mobile v2 (v1.3) guards: desktop (>= 1024 px) untouched, and no page or action lost on phones. Offline, no browser.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const css = readFileSync(new URL('./styles/mobile-v2.css', import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
const chrome = readFileSync(new URL('./MobileChrome.jsx', import.meta.url), 'utf8');
const shell = readFileSync(new URL('./WorkspaceApp.jsx', import.meta.url), 'utf8');

function topLevelBlocks(text) {
  const out = []; let depth = 0, start = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '{') { if (depth === 0) start = i; depth++; }
    else if (text[i] === '}') { depth--; if (depth === 0) { const head = text.slice(text.lastIndexOf('}', start) + 1, start).trim(); out.push({ head, body: text.slice(start + 1, i) }); } }
  }
  return out;
}

test('every layout rule is inside a max-width query below 1024 px', () => {
  for (const { head, body } of topLevelBlocks(css)) {
    if (head.startsWith('@media')) {
      const max = head.match(/max-width:\s*(\d+)px/);
      assert.ok(max && Number(max[1]) <= 1023, `media query must target < 1024 px: ${head}`);
      continue;
    }
    // Outside media queries: only design tokens and hiding the new chrome on desktop.
    if (head.startsWith(':root')) { assert.ok(!/[^-]\b(display|width|height|margin|padding|position)\s*:/.test(body), `tokens only in ${head}`); continue; }
    assert.equal(head, '.mv2-header,.mv2-tabbar,.mv2-chart-close,.v1h-footer');
    assert.equal(body.trim(), 'display:none');
  }
});

test('the phone More page keeps every destination and action, with the same role checks', () => {
  for (const label of ['Compare companies', 'My reports', 'Review queue', 'Admin console', 'Evaluation Lab', 'Theme', 'Add a document', 'Refresh data', 'Sign out']) {
    assert.ok(chrome.includes(`label="${label}"`), `More page lists ${label}`);
  }
  assert.match(chrome, /\{isReviewer && <Row icon=\{ClipboardCheck\} label="Review queue"/);
  assert.match(chrome, /\{isAdmin && <Row icon=\{Network\} label="Admin console"/);
  assert.match(chrome, /\{isReviewer && <Row icon=\{Activity\} label="Evaluation Lab"/);
  assert.match(chrome, /\{!isLocal && <Row icon=\{LogOut\} label="Sign out"/);
  // The bottom tab bar reaches the four main pages; More reaches the rest.
  for (const key of ['assistant', 'markets', 'board', 'portfolio', 'more']) assert.ok(chrome.includes(`['${key}',`), `tab ${key}`);
});

test('the shell still renders the desktop sidebar, top bar and evidence inspector', () => {
  for (const marker of ['<aside className="sidebar sidebar-v2"', '<header className="topbar">', 'aria-label="Evidence Inspector"', '<MobileHeader', '<MobileTabBar']) {
    assert.ok(shell.includes(marker), marker);
  }
  // Desktop default theme unchanged; only phones default to the light design when no theme was chosen.
  assert.match(shell, /localStorage\.getItem\('findoc\.theme'\) \|\| \(window\.matchMedia\?\.\('\(max-width: 767px\)'\)\.matches \? 'light' : 'dark'\)/);
});

test('phone chart polish: % change never wraps, source badge sits under it, long titles get an ellipsis and open on tap', () => {
  const phone = topLevelBlocks(css).filter(b => /max-width:\s*767px/.test(b.head)).map(b => b.body).join('\n');
  assert.match(phone, /\.answer-chart-legend>span>b\{grid-area:pct;white-space:nowrap/);
  assert.match(phone, /\.answer-chart-legend>span>\.answer-card-ref\{grid-area:ref/);
  assert.match(phone, /grid-template-areas:"sw name pct" "\. \. ref"/);
  assert.match(phone, /figcaption,\.chart-card \.card-head strong\)\{[^}]*white-space:nowrap;overflow:hidden;text-overflow:ellipsis/);
  assert.match(chrome, /classList\.toggle\('mv2-title-open'\)/);
});
