// frontend/src/mascot/finMood.js
// Single source of truth for Fin's state. Runtime application/voice events drive
// in-progress states; final financial verification metadata drives the settle state.
export {moodForStage,moodForResult} from '../fin/finState.js';

export const MOOD_META = {
  greeting:       ['Welcome back', 'Ready when you are.'],
  idle:           ['Ready',          'Ask me about reports, calculations, risks or live finance.'],
  listening:      ['Listening',      'I’m listening. Speak naturally.'],
  hearing:        ['Got it',          'Finishing your voice transcript…'],
  thinking:       ['Thinking',       'Understanding your financial question…'],
  searching:      ['Searching',      'Checking live or external financial evidence…'],
  reading:        ['Reading',        'Reading and ranking cited report evidence…'],
  calculating:    ['Calculating',    'Resolving reported metrics and deterministic calculations…'],
  comparing:      ['Comparing',      'Keeping companies and periods isolated while comparing…'],
  focused:        ['Focused',        'Combining structured metrics with report evidence…'],
  verifying:      ['Verifying',      'Checking numbers, citations and evidence quality…'],
  speaking:       ['Speaking',       'Reading the response aloud…'],
  skeptical:      ['Skeptical',      'Cross-checking numbers against sources…'],
  cautious:       ['Cautious',       'Reviewing assumptions or conflicting evidence…'],
  confused:       ['Need clarity',   'The evidence is ambiguous or incomplete.'],
  unable_to_find: ['Not disclosed',  'I could not locate reliable supporting evidence.'],
  alarmed:        ['Needs attention', 'A user-visible problem needs attention.'],
  error:          ['Needs attention','A system step failed; no result was invented.'],
  happy:          ['Saved',       'Numbers and citations passed checks.'],
  confident:      ['Report ready',   'Analysis completed with traceable evidence.'],
  excited:        ['Strong result',  'High-confidence, fully verified answer.'],
  bored:          ['Processing',     'Waiting for document parsing to finish…'],
  determined:     ['Working',        'Executing a multi-step financial workflow…'],
  curious:        ['Exploring',      'Looking for patterns in the evidence…'],
  frustrated:     ['Missing data',   'Required source data is incomplete.'],
  disappointed:   ['Weak evidence',  'Only low-confidence evidence was found.'],
  neutral:        ['Ready',          'Financial workspace ready.'],
};

