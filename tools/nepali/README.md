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

## Import recordings from friends

```powershell
.\.venv-nepali\Scripts\python.exe -m tools.nepali --import-nepali "C:\Users\me\Downloads\Sita" --speaker Sita
```

WAV, M4A, MP3, OGG and OPUS files work, such as WhatsApp voice messages. Each audio file needs its text, in one of these ways:

1. A text file with the same name: `05.ogg` and `05.txt`.
2. The sentence id as the file name: `mixed-05.m4a`.
3. One text file with one sentence per line, in the order of the audio files sorted by name. Lines that start with `#` or `[` are left out, so a copy of `nepali_sentences.txt` works if the friend read all the sentences in order.

Check the list it prints. Sentences that are not in `nepali_sentences.txt` are kept too, and their group is guessed from the letters they use.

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
