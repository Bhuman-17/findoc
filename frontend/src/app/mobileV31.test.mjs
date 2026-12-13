// Mobile v3.1 + iPhone hotfix guards (offline): text contrast >= 4.5:1 for the user bubble and the composer input in
// light AND dark, -webkit-text-fill-color set (iOS Safari), and the simplified phone layout hooks.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const read = rel => readFileSync(new URL(rel, import.meta.url), 'utf8');
const css = read('./styles/mobile-v3.css').replace(/\/\*[\s\S]*?\*\//g, '');
const chrome = read('./MobileChrome.jsx');
const chat = read('../features/chat/ChatComponents.jsx');
const markets = read('../features/pages/MarketsToday.jsx');
const board = read('../features/investment/BoardQuestion.jsx');

const token = (block, name) => {
  const m = block.match(new RegExp(`--${name}:(#[0-9A-Fa-f]{6})`));
  assert.ok(m, `token --${name}`); return m[1];
};
const light = css.match(/:root\{([^}]*)\}/)[1];
const dark = css.match(/:root\[data-theme="dark"\]\{([^}]*)\}/)[1];
const lum = hex => {
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(v => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

test('user bubble: white text on #2F6FE8 in both themes (>= 4.5:1), with -webkit-text-fill-color for iOS', () => {
  const user = token(light, 'v3-user'), onUser = token(light, 'v3-on-user');
  assert.equal(user.toUpperCase(), '#2F6FE8'); assert.equal(onUser.toUpperCase(), '#FFFFFF');
  assert.ok(contrast(onUser, user) >= 4.5, `bubble contrast ${contrast(onUser, user).toFixed(2)}`);
  // the bubble AND everything inside it (the inner text is where the old inverted colour came from)
  assert.match(css, /\.message-row\.user \.message-bubble\{background:var\(--v3-user\)!important;color:var\(--v3-on-user\)!important;-webkit-text-fill-color:var\(--v3-on-user\)!important;/);
  assert.match(css, /\.message-row\.user \.message-bubble \*\{color:var\(--v3-on-user\)!important;-webkit-text-fill-color:var\(--v3-on-user\)!important;/);
  assert.doesNotMatch(dark, /--v3-user:/, 'dark keeps the same blue bubble (one value for both themes)');
});

test('composer input: theme text colour with -webkit-text-fill-color, opaque, readable (>= 4.5:1) in light and dark', () => {
  assert.match(css, /:is\(\.composer,\.quick-ask-compose\) textarea\{color:var\(--v3-text\)!important;-webkit-text-fill-color:var\(--v3-text\)!important;opacity:1!important;/);
  for (const [name, block] of [['light', light], ['dark', dark]]) {
    const ratio = contrast(token(block, 'v3-text'), token(block, 'v3-surface'));
    assert.ok(ratio >= 4.5, `${name} input contrast ${ratio.toFixed(2)}`);
    const bubbleOnPage = contrast(token(light, 'v3-on-user'), token(light, 'v3-user'));
    assert.ok(bubbleOnPage >= 4.5);
    const muted = contrast(token(block, 'v3-muted'), token(block, 'v3-bg'));
    assert.ok(muted >= 4.5, `${name} muted/placeholder contrast ${muted.toFixed(2)}`);
  }
});

test('v3.1 Ask: one-pill composer (+ | input | send), Sources chip in the one action row, one-row follow-ups', () => {
  assert.match(css, /grid-template-areas:"tools text send"!important/);
  assert.match(chat, /className="mv31-sources"[^>]*>.*Sources · \{card\.total\}/);
  assert.match(css, /\.followup-chips\{flex-wrap:nowrap!important;overflow-x:auto;/);
  assert.match(css, /\.followup-chips \.followup-label\{display:none!important\}/);
  assert.doesNotMatch(chrome, /className="mv3-scope-chip"/, 'the scope chip moved into the + menu');
  assert.match(chrome, /export function AskHome\(\{ greeting, name, starters, last, recent = \[\], onAsk, onContinue \}\)/);
  assert.match(chrome, /starters\.slice\(0, 3\)/);
});

test('v3.1 Markets switch and Board options exist only for phones; desktop keeps both lists and all tools', () => {
  assert.match(markets, /className=\{`pg-grid2 mv31-show-\$\{movers\}`\}/);
  assert.match(board, /className="mv31-options"/);
  assert.match(css, /^\.mv3-title,[^{]*\.mv31-seg,\.mv31-options,\.mv31-how\{display:none\}/m);
});
