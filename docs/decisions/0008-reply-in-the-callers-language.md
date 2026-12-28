# 0008: Reply in the caller's language, show the chat in English letters

- Status: accepted
- Date: 2026-12-28

## Context
Speech recognition already heard many languages, but every reply used one Hindi voice. The chat
mixed scripts, such as "बढ़िया" beside "budget". Sarvam says that Indian words written in English
letters lower the quality of the voice, so one text cannot serve both the ear and the eye.

## Decision
- Speech recognition detects the language. `LanguagePicker` keeps the current one unless the new
  one is confident and at least three words were said, so "haan, ok" does not switch the call.
- The reply is written in the language's own script, and that script picks the speaker.
- Only the chat is converted to English letters. This runs beside the speech, so it adds no delay
  to the voice. If it fails or takes over 1.5 seconds, the chat shows the original text.
- The conversion uses `sarvam-105b-conversations` at temperature 0.

## Alternatives considered
- Sarvam's `/transliterate`: good for Hindi, but it put Hindi words into Tamil, Telugu and
  Malayalam sentences.
- Asking the voice model for both scripts: twice the output, so the voice would start later.
- A fixed list of letter rules: poor spelling, and one set of rules per script.

## Consequences
- Easier: a new language needs one line in `languages.py` and one speaker in `voices.py`.
- Harder: each line in an Indian script costs one more small model call.
- Punjabi uses a male voice, because we found no female one.
