# Kurakani

Hold a key, speak, release, and clean text appears at your cursor.

Kurakani works in any app where you can paste text. The speech recognition runs on your
own computer, or on Groq if you add a free Groq key.

## Download and install

For Windows 11 on a 64-bit Intel or AMD PC. Windows 10 has not been tested. You need a
microphone, but not Python.

1. Open the [latest release](https://github.com/diwashleo/kurakani/releases/latest) and
   download `KurakaniSetup-<version>.exe`.
2. Run it. It installs for your user only and does not need administrator rights.
3. Keep **Launch Kurakani** ticked and click **Finish**.

The first start downloads the speech model (about 1.6 GB). A small window shows the progress
and tells you when Kurakani is ready.

### "Windows protected your PC"

Windows SmartScreen will probably show this warning. Kurakani is not code-signed yet, so
Windows does not know who made it and cannot vouch for it.

If you downloaded the file from the link above and trust this project, click **More info**,
then **Run anyway**. If you are not sure, do not run it.

To check that your download is complete and unchanged, compare its SHA-256 with the one in
the release notes:

```powershell
Get-FileHash .\KurakaniSetup-*.exe
```

Keep your antivirus on. If it blocks the file, please
[report it](https://github.com/diwashleo/kurakani/issues) instead of turning it off.

### Update or uninstall

- **Update:** Kurakani checks for a new version when it starts and once a day. When there is
  one, it shows a notification and an **Update available** item in the tray menu, which opens
  the download page. Nothing is downloaded or installed by itself. Run the installer of the new
  version: your settings and Groq key are kept.
- **From 1.0.0:** version 1.0.0 cannot check for updates, so install 1.1.0 once yourself.
- **Uninstall:** in Windows Settings > Apps > Installed apps. It asks whether to delete your
  settings, saved Groq key, logs and speech models too. They are kept if you choose **No**.

## Status

- **Windows:** tested on Windows 11.
- **macOS:** the code is there, but nobody has run it on a Mac yet.
- **Language:** English only. Nepali is planned.

## Features

- **Accurate transcription** with Whisper large-v3-turbo on your computer. After the model is
  downloaded, it works offline.
- **Groq (optional):** with a free Groq key, the audio is transcribed by Groq, which is more
  accurate and faster. If Groq fails, your computer takes over, so no dictation is lost.
- **Knows Nepali names:** places, common names and brands such as Kathmandu, Thamel, Khalti
  and eSewa come out right without any setup.
- **Sound-wave HUD:** a small overlay whose bars move with your voice. It never takes focus.
- **Live preview** (optional): shows words while you speak.
- **AI cleanup with fallback:** removes "um" and repeated words, and fixes punctuation. It
  uses Groq (online) or Ollama (on your computer) if you set one up, and simple built-in
  rules if not.
- **Personal dictionary** for names and terms that come out wrong.
- **Tray icon** that shows what Kurakani is doing, with a mute button.
- **Settings window:** changes work without a restart.

## Use

1. Click where you want the text.
2. Hold **Right Ctrl** and speak.
3. Release the key. The text is pasted a moment later.

- A tap shorter than 0.3 seconds is ignored.
- Pressing another key while you hold the hotkey cancels the recording. Shortcuts such as
  Right Ctrl+C still work.
- To quit, right-click the tray icon and choose **Quit**.

### Tray icon

Windows may hide the icon behind the **^** arrow. Drag it to the taskbar to keep it visible.

| Icon | Meaning |
| --- | --- |
| White bars | Ready |
| Red bars | Recording |
| Four dots | Working, or still starting |
| Grey bars, crossed out | Muted, or no microphone |

**Mute** in its menu turns the microphone off until you turn it on again. When a new version
is out, the menu also shows **Update available**.

### Settings

Double-click the tray icon. Click **Save** or press Ctrl+S to apply your changes.

- **General:** hotkey, pre-roll (sound from just before you press the key), HUD, live
  preview, start on login, and the check for updates.
- **Transcription:** microphone, speech engine and the model on your computer. A new model is
  downloaded while the old one keeps working.
- **Groq:** your Groq key, and the Groq models for speech and cleanup.
- **Cleanup:** how the text is cleaned up, and Ollama.
- **Dictionary:** what Kurakani writes, and what it should be.

The live preview needs one more download of about 40 MB. It is only a preview: the pasted
text always comes from Whisper.

## Speech engine

In the settings, under **Transcription**:

| Speech engine | What it does |
| --- | --- |
| **Automatic (recommended)** | Uses Groq if you saved a key, and your computer if not. |
| **Groq only** | Uses Groq. The model on your computer is loaded only if Groq fails. |
| **On this PC only** | Never sends audio anywhere. |

With Automatic or Groq only and a saved key, **your audio is sent to Groq for better
accuracy.** If Groq fails, is too slow (10 seconds) or has reached its free limit, the model
on your computer is used for that dictation. The log says which one was used and why.

### Model on your computer

| Model | Download | Use it |
| --- | --- | --- |
| **large-v3-turbo** | about 1.6 GB | Recommended |
| **small** | about 480 MB | Only for very slow computers |
| **medium** | about 1.5 GB | Slower, and no more accurate |

Kurakani measures once how fast the model runs. If your computer is too slow for it, it
suggests a free Groq key. It never switches to a less accurate model by itself.

If you used the old **tiny** or **base** model, Kurakani downloads large-v3-turbo in the
background, keeps working with the old model until then, and deletes the old one afterwards.

### Words it knows

Kurakani tells the speech engine which unusual words to expect: Nepal's cities, districts
and places, about 100 common Nepali names, and Nepali brands and services. The right-hand
words of your personal dictionary are added first. You do not need to set anything up.

If the engine writes only these words when nobody spoke, or nobody spoke at all, nothing is
pasted.

## Text cleanup

With the tier set to `auto`, which is the default, Kurakani uses the first one that works:

1. **Groq**, if you saved a key.
2. **Ollama**, if it is running and has the model.
3. **Rules**, which always work. They remove um, uh, er, erm and hmm, and fix repeats,
   spacing and capitals.

Results from Groq and Ollama are checked. If one has too many words that you did not say,
the rules are used instead. The check cannot catch every mistake.

### Set up Groq (optional)

1. Create a free API key at [console.groq.com/keys](https://console.groq.com/keys).
2. Open the settings, go to **Groq** and paste it into **API key**.
3. Click **Test connection**, then **Save**.

From then on, Groq transcribes your speech and cleans up the text.

The key is stored in Windows Credential Manager, never in a file. **Remove key** deletes it.
Groq limits how much you can use it for free. When you reach the limit, Kurakani uses your
computer for a while.

### Set up Ollama (optional)

Install [Ollama](https://ollama.com), then download the model:

```powershell
ollama pull llama3.2:3b
```

## Personal dictionary

Add words in the settings. If you run Kurakani from source, these commands work too:

```powershell
.\.venv\Scripts\python.exe -m kurakani.main --add-word "cube control" "kubectl"
```

```powershell
.\.venv\Scripts\python.exe -m kurakani.main --list-words
```

```powershell
.\.venv\Scripts\python.exe -m kurakani.main --remove-word "cube control"
```

Only whole words are replaced, and capital letters do not matter: "flow" does not change
"workflow".

## Privacy

- **Audio is never written to disk.** It is kept in memory only.
- **Audio goes to Groq only if** you saved a Groq key and the speech engine is Automatic or
  Groq only. Kurakani says so in the settings and when it starts. Without a key, or with
  **On this PC only**, audio stays on your computer.
- **The transcript goes to Groq only if** you saved a key and the cleanup tier is `auto` or
  `groq`.
- **Dictated text is not written to the log file.** If you start Kurakani in a console, the
  text is shown there.
- The word count in the settings window stores only numbers.
- The text passes through the clipboard, so clipboard history and clipboard managers may
  keep it. Copied text is put back afterwards. A copied image or file is lost.
- Kurakani goes online to download models, to use Groq if you set it up, and to check for a
  new version. That check asks GitHub about the latest release and sends nothing about you.
  Turn it off under **General > Updates**.

## Files

| What | Where |
| --- | --- |
| Settings | `%LOCALAPPDATA%\kurakani\config.json` |
| Word count | `%LOCALAPPDATA%\kurakani\stats.json` |
| Speed check and update notice | `%LOCALAPPDATA%\kurakani\state.json` |
| Log | `%LOCALAPPDATA%\kurakani\Logs\kurakani.log` |
| Downloaded models | `%LOCALAPPDATA%\kurakani\Cache\models` |

On macOS, the settings and word count are in `~/Library/Application Support/kurakani`, the
log is in `~/Library/Logs/kurakani`, and the models are in `~/Library/Caches/kurakani`.

A few settings are only in `config.json`, such as the delays below. Restart Kurakani after
you edit that file.

## Troubleshooting

**No microphone, or only silence**

- In Windows Settings > Privacy & security > Microphone, turn on **Microphone access** and
  **Let desktop apps access your microphone**.
- Choose another microphone in Kurakani's settings, under **Transcription**.

**The text is not pasted**

- Stay in the same text field until the text appears.
- If your old clipboard is pasted instead, set `restore_delay_ms` in `config.json` to `1000`.
- If nothing appears, set `paste_delay_ms` to `150`.

**It does not work in one app**

- The app may be running as administrator. Windows then blocks Kurakani. Run that app
  normally, or start Kurakani as administrator too.

**"Kurakani is already running"**

- Look for its icon in the system tray, also behind the **^** arrow.

**Wrong words**

- Add a Groq key: Groq is more accurate than the model on your computer.
- Add the word to the personal dictionary. Its right-hand side also helps the speech engine.
- Under **Transcription**, check that the model is **large-v3-turbo**.

**Anything else**

- Look in the log file. If you run Kurakani from source in a console, the same messages are
  shown there.

## Run from source

You need [Git](https://git-scm.com/downloads), and [uv](https://docs.astral.sh/uv/), a tool
that installs Python and packages. An NVIDIA graphics card is used if its CUDA 12 libraries
are installed, but you do not need one.

Open PowerShell and run these commands one at a time.

1. Install uv, then close PowerShell and open it again:

   ```powershell
   winget install --id astral-sh.uv -e
   ```

2. Download Kurakani:

   ```powershell
   git clone https://github.com/diwashleo/kurakani.git
   ```

   ```powershell
   cd kurakani
   ```

3. Create the Python environment. This downloads Python 3.11 if you do not have it:

   ```powershell
   uv venv --python 3.11 .venv
   ```

4. Install the packages:

   ```powershell
   uv pip install -r requirements.txt
   ```

5. Start Kurakani:

   ```powershell
   .\.venv\Scripts\python.exe -m kurakani.main
   ```

From then on, you can double-click `start_kurakani.pyw` to start it without a console
window.

Quit the installed Kurakani first: only one copy can run at a time.

To try it as a new user, without touching your own settings, models and key, add a folder:

```powershell
.\.venv\Scripts\python.exe -m kurakani.main --data-dir C:\kurakani-test
```

### Compare the speech engines

For developers. This is not in the menu:

```powershell
.\.venv\Scripts\python.exe -m kurakani.main --compare
```

Press Enter, say one sentence, and press Enter again. It shows what the small model,
large-v3-turbo and Groq (if a key is saved) wrote, and how long each one took, without
cleanup. Type `q` to quit. The audio stays in memory.

### Build the installer

This needs uv and Inno Setup 6:

```powershell
winget install --id JRSoftware.InnoSetup -e --scope user
```

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

It runs the tests, builds and checks the app, and writes the installer to `dist`.

## macOS (untested)

You need Python 3.11 with Tk. In Terminal, in the project folder:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m kurakani.main
```

The default hotkey is **Right Option**. In System Settings > Privacy & Security, allow
Terminal under **Accessibility**, **Input Monitoring** and **Microphone**, then restart
Terminal. A Groq key is stored in the macOS Keychain.

## Project structure

```text
start_kurakani.pyw       Starts Kurakani without a console window
requirements.txt         The Python packages it needs
requirements-build.txt   Exact versions of everything in the Windows app
build.ps1                Builds the Windows installer
installer/               What build.ps1 uses: PyInstaller and Inno Setup files, licences
kurakani/
  __init__.py            The version number
  main.py                Starts the app and controls each dictation
  audio.py               Records the microphone, including the pre-roll
  transcribe.py          Downloads and runs the Whisper model
  groq_speech.py         Speech to text with Groq
  vocabulary.py          The hint of words to expect
  nepali_words.py        Nepali places, names and brands for the hint
  compare.py             For developers: compares the engines (--compare)
  preview.py             Live preview with Vosk
  cleanup.py             Text cleanup with Groq, Ollama or rules
  dictionary.py          Personal dictionary
  inject.py              Pastes the text and restores the clipboard
  hotkey.py              Watches the hotkey
  hud.py                 HUD animation, shared by both systems
  hud_geometry.py        HUD sizes, colours and bar heights
  hud_windows.py         HUD window on Windows
  hud_macos.py           HUD window on macOS (untested)
  tray.py                Tray icon and its menu
  settings.py            Checks and saves settings
  settings_window.py     The settings window
  welcome_window.py      The window for new users, with the download progress
  ui.py                  Looks shared by these windows
  settings_process.py    Runs the settings window separately on macOS (untested)
  config.py              Reads and writes config.json
  stats.py               Counts pasted words
  desktop.py             Notifications, start on login, single copy
  updates.py             Checks GitHub for a new version
  logs.py                Log file, without dictated text
  selftest.py            Checks that the built app is complete
  user_data.py           Deletes all settings and models, for the uninstaller
tests/
  test_accuracy.py       Speech engines, hint, model upgrade and speed check
  test_app.py            The app, log, tray and launcher
  test_cleanup.py        Text cleanup and config file
  test_dictionary.py     Personal dictionary
  test_installed.py      First run, test folder and start on login of the installed app
  test_settings.py       Settings and live changes
  test_updates.py        The check for a new version
```

To run the tests, which need no microphone, internet or API key:

```powershell
.\.venv\Scripts\python.exe -m unittest discover tests
```

## Roadmap

- Nepali
- Mobile app

## Built with

- Whisper large-v3-turbo on [Groq](https://groq.com), if you add a key
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and
  [CTranslate2](https://github.com/OpenNMT/CTranslate2), running OpenAI's
  [Whisper](https://github.com/openai/whisper) models
- [Vosk](https://alphacephei.com/vosk/) with `vosk-model-small-en-us-0.15` for the live
  preview
- `openai/gpt-oss-20b` on [Groq](https://groq.com), or `llama3.2:3b` in
  [Ollama](https://ollama.com), for the optional AI cleanup
- [sounddevice](https://github.com/spatialaudio/python-sounddevice),
  [python-soxr](https://github.com/dofuuz/python-soxr) and [NumPy](https://numpy.org) for
  audio
- [pynput](https://github.com/moses-palmer/pynput),
  [pyperclip](https://github.com/asweigart/pyperclip) and
  [pystray](https://github.com/moses-palmer/pystray) for keys, clipboard and tray icon
- Tkinter and [Pillow](https://python-pillow.org) for the windows and drawings
- [keyring](https://github.com/jaraco/keyring) for storing the API key
- [PyInstaller](https://pyinstaller.org) and [Inno Setup](https://jrsoftware.org) for the
  Windows installer, which also installs the licences of all these projects
