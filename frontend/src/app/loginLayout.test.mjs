import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
// B-47: the laptop-height rule for the robot illustration must not reach the sign-in icon (it pushed it to the top).
const css = readFileSync(new URL('./login-d.css', import.meta.url), 'utf8');
assert.doesNotMatch(css, /\.ld-hero svg\s*\{/, 'a bare ".ld-hero svg" rule also styles the Sign in icon');
assert.match(css, /\.ld-signin svg\s*\{[^}]*align-self:\s*center/);
assert.match(css, /\.ld-signin\s*\{[^}]*display:\s*flex[^}]*align-items:\s*center[^}]*justify-content:\s*center/);
// B-46: the account menu is anchored to the card's left edge and fits the viewport.
const v2 = readFileSync(new URL('./styles/design-v2.css', import.meta.url), 'utf8');
assert.match(v2, /\.profile-v2 \.profile-menu\{left:0;right:auto;[^}]*max-width:calc\(100vw - 24px\)/);
console.log('Login button and account menu layout (B-46/B-47): 4 assertions passed');
