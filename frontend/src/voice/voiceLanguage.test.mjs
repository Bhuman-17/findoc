import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SCRIBE_LANGUAGE_CODE, WEB_SPEECH_LANG, scribeOptions } from './voiceLanguage.mjs';

assert.equal(SCRIBE_LANGUAGE_CODE, 'en');
assert.equal(WEB_SPEECH_LANG, 'en-IN');
assert.equal(scribeOptions({ modelId: 'scribe_v2_realtime' }).languageCode, 'en');
// A caller cannot switch it back to auto-detect by passing its own languageCode.
assert.equal(scribeOptions({ languageCode: undefined }).languageCode, 'en');
const hook = readFileSync(new URL('./useFinVoice.js', import.meta.url), 'utf8');
assert.match(hook, /useScribe\(scribeOptions\(/, 'useFinVoice must build its Scribe options with scribeOptions()');
assert.match(hook, /languageCode: SCRIBE_LANGUAGE_CODE/, 'connect() must also pin the language');
console.log('Voice language (B-48): 5 assertions passed');
