# Release notes

## 1.1.1

### Removed the Ollama option

Cleanup now uses Groq if you saved a key, and the built-in rules otherwise. If Groq fails,
takes too long or reaches its free limit, the rules are used. If your settings used Ollama,
they are changed to `auto`. Nothing else in them changes.

## 1.1.0

**If you have 1.0.0:** download and run the 1.1.0 installer once yourself. Version 1.0.0
cannot look for updates. Your settings and Groq key are kept.

### More accurate, with no setup

- **New speech model: large-v3-turbo.** It makes far fewer mistakes than the old default.
  It is a larger first download: about 1.6 GB.
- **tiny and base are gone.** If you used one of them, Kurakani downloads large-v3-turbo in
  the background, keeps working with the old model until it is ready, then deletes the old
  one and tells you once: "Kurakani switched to a more accurate speech model."
- **Better decoding:** Kurakani now looks at more possible sentences before it chooses one
  (beam size 5). The model is warmed up at startup, so the first dictation is not slow.
- **Knows Nepali words:** Nepal's cities, districts and places, about 100 common Nepali
  names, and brands such as eSewa, Khalti, Daraz, Pathao and Ncell are passed to the speech
  engine as words to expect. The right-hand words of your personal dictionary come first.
- **Nothing pasted from silence:** if nobody spoke, or the engine only repeats the expected
  words, nothing is pasted.

### Groq for speech

- With a Groq key saved, **your audio is sent to Groq** (whisper-large-v3-turbo) for better
  accuracy and speed. Kurakani says so in the settings and when it starts.
- If Groq fails, takes longer than 10 seconds or reaches its free limit, the model on your
  computer is used at once. No dictation is lost.
- New setting under **Transcription**: **Speech engine**, with **Automatic (recommended)**,
  **Groq only** and **On this PC only**. Without a key, nothing is sent anywhere.
- The Groq key and models moved to their own **Groq** section in the settings.

### Update check

Kurakani now checks GitHub for a new version when it starts and once a day. When there is
one, you get one notification and an **Update available** item in the tray menu, which opens
the download page. Nothing is downloaded or installed by itself. A failed check is only
logged. The request sends nothing about you. Turn it off under **General > Updates**.

### Slow computers

Kurakani measures once how fast the model runs. If 5 seconds of audio take longer than 6
seconds, it suggests a free Groq key, with a button that opens the Groq settings. It never
switches to a less accurate model by itself.

### For developers

`--compare` records one sentence at a time and shows the results and times of the small
model, large-v3-turbo and Groq side by side.
