// B-48: voice input is always transcribed as English text. Speech-to-text never auto-detects the
// language (an Indian-accented English question was transcribed in another script during testing).
// ElevenLabs Scribe accepts ISO-639 codes only, so it gets 'en'; a browser Web Speech fallback, if one is
// ever added, must use 'en-IN' so Indian English accents are still recognised.
export const SCRIBE_LANGUAGE_CODE = 'en';
export const WEB_SPEECH_LANG = 'en-IN';

export function scribeOptions(base = {}) {
  return { ...base, languageCode: SCRIBE_LANGUAGE_CODE };
}
