# Nepali test tool

For developers only. It finds the best free speech model for Nepali, including Nepali with English words mixed in. It is not part of the app and is not in the installers.

Everything it records, downloads and reports is kept in a folder beside the project, `..\kurakani-nepali` by default (for example `E:\kurakani-nepali`). It refuses a folder inside the project, so recordings never end up in git. Choose another folder with `--folder` or the `KURAKANI_NEPALI_FOLDER` environment variable.

## Set up

In the project folder:

```powershell
uv venv .venv-nepali --python 3.11
uv pip install --python .venv-nepali -r requirements-nepali-dev.txt
```

The environment is separate, so the app's own `.venv` stays as it is.

## Record

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --record-nepali
```

It asks for your name, then opens a window that shows the 50 sentences from `tools/nepali_sentences.txt` one by one, in a font that draws Devanagari properly. Press **Record** (or Space), read the sentence the way you would normally say it, and press **Stop** (or Space). **Back** (←) goes to the sentence before, to record it again, and **Skip** (→) leaves one out. The bar shows the microphone level. Close the window to stop. Run it again later to record the rest; `--again` records all sentences again. It uses the microphone chosen in Kurakani's settings.

`--set new` records the 25 new sentences in `tools/nepali_sentences_new.txt` instead: the hold-out set, written after the word list was frozen. `--redo holdout-03,holdout-07` records only those sentences again.

## Auto-detect

Kurakani chooses English or Nepali for each dictation by itself. The baseline's language scores decide: English only when its score for English is 0.88 or more, with Hindi, Marathi and other close languages counting as Nepali. The report shows how often this and simpler rules were right, per group, and scores the whole of Kurakani with auto-detect (`auto: ngo-v2 + list`). A dictation sent to the wrong model counts as all wrong.

## Import recordings from friends

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --import-nepali "C:\Users\me\Downloads\Sita" --speaker Sita
```

WAV, M4A, MP3, OGG and OPUS files work, such as WhatsApp voice messages. Each audio file needs its text, in one of these ways:

1. A text file with the same name: `05.ogg` and `05.txt`.
2. The sentence id as the file name: `mixed-05.m4a`.
3. One text file with one sentence per line, in the order of the audio files sorted by name. Lines that start with `#` or `[` are left out, so a copy of `nepali_sentences.txt` works if the friend read all the sentences in order.

Check the list it prints. Sentences that are not in `nepali_sentences.txt` are kept too, and their group is guessed from the letters they use.

## Add voices from FLEURS

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --import-fleurs
```

This adds clips from the Nepali test set of [FLEURS](https://huggingface.co/datasets/google/fleurs) by Google (Conneau et al., 2022), licensed CC-BY-4.0, which allows commercial use when the source is named. It checks the licence, shows the download size (about 440 MB) and asks before it starts. The clips are read straight from the archive and saved as recordings of the speaker `FLEURS`.

By default it takes 150 of the 726 clips, spread over the sentences, because each clip takes a few seconds per model. Use `--count 300` for more, or `--count 0` for all. Running it again with a larger count adds only the new clips.

FLEURS is people reading Wikipedia-style sentences, with almost no English words. The report shows it as a group of its own and keeps it out of the scores of your own sentences.

## Download and convert the models

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --prepare-models
```

It checks each model's licence first and skips any that does not allow commercial use. It shows the download size and asks before it starts. Each model is converted to CTranslate2 int8, the way Kurakani runs its own model. The baseline is Kurakani's own large-v3-turbo. If this computer already has it, that copy is used and only read.

## Compare

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --compare-nepali
```

Each model runs in a process of its own, one after another, so its memory and speed can be measured. Recordings that were heard before are not heard again. Use `--fresh` to hear everything again, or `--models baseline,ngo-v2` for some models only. The report is written to `reports` in the data folder, as HTML and CSV.

`--status` shows the recordings and models so far.

## English words in English letters

Nepali speech models write English words in Devanagari: फाइल instead of file. Kurakani should write them in English letters, so the comparison also scores each Nepali model's output with English words put back, in two ways:

- **`+ list`**: the word list in `tools/nepali/word_lists/english-words-v1.txt`, on this computer: about 1,100 everyday English words, written without looking at the test sentences. It is offline and instant, but only knows the words on the list. The list is frozen, and the tests check its fingerprint; to change it, make a version 2 and score both. The report lists what it changed in the plain Nepali FLEURS texts, so you can see any Nepali word it should leave alone.
- **`+ Groq`**: a Groq language model rewrites the text. Only the text the model wrote is sent, never audio. It uses only a key you set in the terminal, never the one saved in Kurakani.

The word list runs by default. To add Groq, set the key in the same terminal first. It is asked without showing it, and it is gone when the terminal closes:

```powershell
$secure = Read-Host "Groq API key" -AsSecureString
$env:KURAKANI_NEPALI_GROQ_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
.\.venv-nepali\Scripts\python.exe -m tools.nepali --compare-nepali --convert list,groq
```

Groq's answers are saved in `results`, so running it again sends only texts that changed. Use `--convert none` for neither.

## What the report shows

Per model and sentence group:

- the word and character error rates
- how many English words came out in English letters, in Devanagari, or wrong
- how often the language was detected right
- seconds per dictation on this computer, and the memory used

It also shows example outputs side by side, says whether a Nepali model handles English as well as the baseline, and ends with a recommendation.

## Run the tests

```powershell
.\.venv-nepali\Scripts\python.exe -m unittest tests.test_nepali_tool
```

## Cloud speech on FLEURS (Groq)

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --groq-speech
```

Sends the FLEURS clips to Groq's cloud Whisper `whisper-large-v3`, letting it detect the language, as Kurakani would. It sends **only the FLEURS clips**, never anyone's own recordings, and only with the key in `KURAKANI_NEPALI_GROQ_KEY` (set it as in "English words in English letters"); without that key it sends nothing. Groq's free plan allows only 100 audio requests a day per model, so 150 clips take two days: when the limit is reached it says so and waits, and you can close it and run it again later. It leaves `whisper-large-v3-turbo` alone, because Kurakani's own dictation uses that model's daily allowance. Answers are kept in `results\groq`, so a stopped run continues where it left off, and `--compare-nepali` adds them to the report as the `Groq ...` rows.

## ElevenLabs Scribe

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --save-elevenlabs-key
.\.venv-nepali\Scripts\python.exe -m tools.nepali --scribe
```

The first command asks for an ElevenLabs API key, with the typing hidden, and keeps it in the Windows Credential Manager as `elevenlabs`; the tool never reads a key from a file or the environment. The second sends every recording, your own and FLEURS, to ElevenLabs Scribe (`scribe_v3`) as 16 kHz mono PCM, twice: once letting Scribe detect the language, once told Nepali with English as a second language. Answers are kept in `results\scribe`, so a stopped run carries on, and a re-recorded sentence is sent again. `--compare-nepali` reports both settings, with and without the word list after them, as the `Scribe ...` rows.
