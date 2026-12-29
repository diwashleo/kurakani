# Kurakani

Hold a key, speak, release, and clean text appears at your cursor. On a phone, tap a small
bubble above your keyboard instead.

Kurakani runs on **Windows**, on **Macs with Apple Silicon**, on **Linux** and on **Android**. It
understands **English**, and also **Nepali** if you add a free ElevenLabs key.

On a computer, it works in any app where you can paste text. The speech recognition runs on
your own computer, or on Groq if you add a free Groq key. On Android, it always needs a free key
and internet.

## Download and install

Open the [latest release](https://github.com/diwashleo/kurakani/releases/latest). It has one
download each for Windows, Mac and Linux. The app for Android is in
[release 1.5.0](https://github.com/diwashleo/kurakani/releases/tag/v1.5.0). You need a
microphone, but not Python.

### Windows

For Windows 11 on a 64-bit Intel or AMD PC. Windows 10 has not been tested.

1. Download `KurakaniSetup-<version>.exe`.
2. Run it. It installs for your user only and does not need administrator rights.
3. Keep **Launch Kurakani** ticked and click **Finish**.

The first start downloads the speech model (about 1.6 GB). A small window shows the progress
and tells you when Kurakani is ready.

#### "Windows protected your PC"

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

### Mac (Apple Silicon)

For Macs with an M1 chip or newer, on macOS 13 or later. It does not run on Intel Macs.

1. Download `Kurakani-<version>-mac.dmg` and open it.
2. Drag **Kurakani** onto the **Applications** folder.
3. Open Kurakani from your Applications folder.

The first start downloads the speech model (about 1.6 GB). The welcome window shows the
progress and tells you when Kurakani is ready.

#### "Kurakani" cannot be opened, or Apple cannot check it

Kurakani is not notarized by Apple yet, so macOS cannot check who made it. If you downloaded
the file from the link above and trust this project:

1. Click **Done** in the message.
2. Open **System Settings > Privacy & Security** and scroll down.
3. Click **Open Anyway** next to Kurakani, then confirm.

You only need to do this once. To check your download, compare its SHA-256 with the one in
the release notes:

```sh
shasum -a 256 ~/Downloads/Kurakani-*-mac.dmg
```

#### The three permissions

The welcome window asks for these. Turn each one on in System Settings when it asks:

- **Microphone**, to hear you while you hold the key.
- **Input Monitoring**, to notice the key in every app.
- **Accessibility**, to paste the text where your cursor is.

If the window says so, click **Restart Kurakani**. You can open the window again from the
menu bar icon: **Permissions and help**.

### Linux

For Ubuntu 22.04, Debian 12 and later, and systems based on them, such as Pop!_OS and Linux
Mint, with Wayland or X11, on a 64-bit Intel or AMD computer. It is new, and was only tried on
Pop!_OS 24.04 with COSMIC. There is no live preview yet.

1. Download `kurakani_<version>_amd64.deb`, then install it in a terminal:

   ```sh
   sudo apt install ~/Downloads/kurakani_*_amd64.deb
   ```

2. Open **Kurakani** from your apps. The welcome window shows two commands that allow it to
   notice the hotkey and to paste. **Every program you start can then see what you type, and
   press keys.** Only run them if you accept that, then restart the computer.
3. Open Kurakani again. The settings open. Turn on **Start on login** there if you like: it then
   starts without a window.

Hold **Right Ctrl** to speak. If that is your Compose key, choose another one in the settings:
Compose would swallow the paste. Click the tray icon to mute Kurakani, open the settings or
quit. On a desktop without tray icons, such as Debian's GNOME, open Kurakani once more for the
settings, and right-click it in your apps to quit.

To remove it, run `sudo apt remove kurakani`. To undo the two commands as well:

```sh
sudo rm /etc/udev/rules.d/70-kurakani.rules
sudo gpasswd -d $USER input
```

### Android

For phones with Android 10 or later. You need a free key: from ElevenLabs for Nepali and
English, or from Groq for English only.

1. On your phone, open [release 1.5.0](https://github.com/diwashleo/kurakani/releases/tag/v1.5.0),
   the newest one for Android, and tap `Kurakani-1.5.0-android.apk`.
2. Open the downloaded file. If Android asks, allow your browser to install unknown apps, go
   back, and tap **Install**.
3. Open Kurakani and follow **Setup**. It has four steps: your key, the microphone, **Display
   over other apps** for the bubble, and **Accessibility** to type the text for you.

Kurakani is not on Google Play, so Google Play Protect may warn that it does not know the app. If
you downloaded it from the link above and trust this project, tap **More details**, then
**Install anyway**. If you are not sure, do not install it.

#### A switch is grey, or Android says "Restricted setting"

Android does this to apps that are not from Google Play. You only need to allow it once:

1. Open **Settings > Apps > Kurakani**.
2. Tap **⋮** at the top right, then **Allow restricted settings**. On some phones it is at the
   bottom of the page.
3. Go back to Kurakani and try again.

On many phones, **Allow restricted settings** only appears after Android has blocked something. If
it is not there, try to turn on Kurakani under **Accessibility** once, close the message, and look
again. Kurakani shows these steps too: tap **Show me how to allow it** in Setup.

### Update

On a computer, Kurakani checks for a new version when it starts and once a day. When there is
one, it shows a notification and an **Update available** item in the tray or menu
bar menu, which opens the download page. Nothing is downloaded or installed by itself.

- **Windows:** run the installer of the new version.
- **Mac:** quit Kurakani, open the new disk image and drag Kurakani onto Applications again.
  Choose **Replace**.
- **Linux:** download the new package and install it over the old one, with the same command as
  before. Then quit Kurakani and open it again.
- **Android:** tap **Check for updates** in the settings, and install the new version over the
  old one. Kurakani does not look by itself.

Your settings and keys are kept.

### Uninstall

- **Windows:** in Windows Settings > Apps > Installed apps. It asks whether to delete your
  settings, saved keys, logs and speech models too. They are kept if you choose **No**.
- **Mac:** first click **Remove key** in the settings for each key you saved, and turn off
  **Start on login**. Quit Kurakani and drag it from Applications to the Trash. To delete
  your settings, logs and models too, delete the folders listed under [Files](#files).
- **Android:** hold the Kurakani icon and choose **Uninstall**. This deletes your settings and
  keys too.

## Status

- **Windows:** tested on Windows 11.
- **Mac:** tested on Macs with Apple Silicon.
- **Linux:** new in 1.6.0. Used on Pop!_OS 24.04 with COSMIC. The package is installed and
  started automatically on Ubuntu 22.04 and 24.04 and on Debian 12 and 13, but without a real
  desktop or microphone.
- **Android:** new in 1.5.0. Tested on emulators with Android 10, 13 and 16. Phones differ, so
  please [report](https://github.com/diwashleo/kurakani/issues) what does not work on yours.
- **Languages:** English. Nepali needs a free ElevenLabs key and internet.

## Features

These are for Windows, Mac and Linux. For phones, see [Android](#use-on-android).

- **Accurate transcription** with Whisper large-v3-turbo on your computer. After the model is
  downloaded, it works offline.
- **Groq (optional):** with a free Groq key, the audio is transcribed by Groq, which is more
  accurate and faster. If Groq fails, your computer takes over, so no dictation is lost.
- **Nepali (optional):** with a free ElevenLabs key, you can speak Nepali, English or both in
  one sentence. There is no language to choose.
- **Knows Nepali names:** places, common names and brands such as Kathmandu, Thamel, Khalti
  and eSewa come out right without any setup.
- **Sound-wave HUD:** a small overlay whose bars move with your voice. It never takes focus.
- **Live preview** (optional): shows words while you speak. Not on Linux yet.
- **AI cleanup with fallback:** removes "um" and repeated words, and fixes punctuation. It
  uses Groq (online) if you saved a key, and simple built-in rules if not.
- **Personal dictionary** for names and terms that come out wrong.
- **Tray icon** that shows what Kurakani is doing, with a mute button.
- **Settings window:** changes work without a restart.

## Use on Windows, Mac and Linux

1. Click where you want the text.
2. Hold **Right Ctrl** on Windows and Linux, or **Right Option** on a Mac, and speak.
3. Release the key. The text is pasted a moment later.

- A tap shorter than 0.3 seconds is ignored.
- Pressing another key while you hold the hotkey cancels the recording. Shortcuts such as
  Right Ctrl+C still work.
- To quit, right-click the tray icon on Windows, or click the menu bar icon on a Mac, and
  choose **Quit**.

### Tray and menu bar icon

On Windows the icon is in the tray. Windows may hide it behind the **^** arrow. Drag it to the
taskbar to keep it visible. On a Mac it is in the menu bar, and Kurakani has no Dock icon.
While Kurakani is not muted, macOS shows that the microphone is in use.

| Icon | Meaning |
| --- | --- |
| White bars | Ready |
| Red bars | Recording |
| Four dots | Working, or still starting |
| Grey bars, crossed out | Muted, or no microphone |

**Mute** in its menu turns the microphone off until you turn it on again. When a new version
is out, the menu also shows **Update available**.

### Settings

Double-click the tray icon on Windows. On a Mac, click the menu bar icon and choose **Open
settings**. Click **Save** or press Ctrl+S (Cmd+S on a Mac) to apply your changes.

- **General:** hotkey, pre-roll (sound from just before you press the key), HUD, live
  preview, start on login, the check for updates, and **Clean up my text**.
- **Transcription:** microphone, speech engine and the model on your computer. A new model is
  downloaded while the old one keeps working.
- **Nepali:** your ElevenLabs key, and the letters Nepali is written in.
- **Groq:** your Groq key.
- Both pages show whether a key is added, what it changes, and how to get one. A key is
  added, changed or removed at once, without **Save**.
- **Dictionary:** what Kurakani writes, and what it should be.

The live preview needs one more download of about 40 MB. It is only a preview: the pasted
text always comes from Whisper.

## Use on Android

1. Tap a text field in any app. A small bubble appears above your keyboard.
2. Tap the bubble and speak. Its bars move with your voice.
3. Tap it again. The text appears at your cursor.

- You can also hold the bubble while you speak, and let go when you are done.
- Is the bubble in the way? Drag it to another place.
- It stays away from password fields, and from the banking and payment apps that it knows.
- To hide it for a while, turn on **Pause bubble for 1 hour** in the settings.
- On the page **Try it**, you can dictate inside Kurakani and copy the text.

In the settings you choose **Romanized** or **नेपाली**, turn **Clean up my text** on or off, change
the size of the bubble, and add your keys and words. The rules for the text are the same as on a
computer. There is no speech model on the phone, so it does not work without internet.

If you have both keys, ElevenLabs writes what you say, and Groq cleans up English. If you only
speak English, turn on **I only speak English**: then Groq comes first, which is faster.

**The bubble disappears?** Some phones close apps to save battery. Tap **The bubble
disappears?** on the page Setup for what to do on your phone.

## Speech engine

This is about Windows, Mac and Linux. In the settings, under **Transcription**:

| Speech engine | What it does |
| --- | --- |
| **Automatic (recommended)** | Uses Groq if you saved a key, and your computer if not. |
| **Groq only** | Uses Groq. The model on your computer is loaded only if Groq fails. |
| **On this PC only** | Never sends audio anywhere. |

With Automatic or Groq only and a saved key, **your audio is sent to Groq for better
accuracy.** If Groq fails, is too slow (10 seconds) or has reached its free limit, the model
on your computer is used for that dictation. The log says which one was used and why.

If you saved an ElevenLabs key, ElevenLabs comes first with Automatic and Groq only, and the
table is for when it cannot be used. See [Nepali](#nepali).

### Model on your computer

| Model | Download | Use it |
| --- | --- | --- |
| **large-v3-turbo** | about 1.6 GB | Recommended |
| **small** | about 480 MB | Only for very slow computers |

Kurakani measures once how fast the model runs. If your computer is too slow for it, it
suggests a free Groq key. It never switches to a less accurate model by itself.

### Words it knows

Kurakani tells the speech engine which unusual words to expect: Nepal's cities, districts
and places, about 100 common Nepali names, and Nepali brands and services. The right-hand
words of your personal dictionary are added first. You do not need to set anything up.

If the engine writes only these words when nobody spoke, or nobody spoke at all, nothing is
pasted.

## Nepali

Nepali needs a free ElevenLabs key. With one, **your audio is sent to ElevenLabs**, whose
speech model Scribe handles every dictation, in Nepali, English or a mix.

1. Create a free account at [elevenlabs.io](https://elevenlabs.io).
2. Create an [API key](https://elevenlabs.io/app/developers/api-keys) with access to **Speech
   to Text**. It starts with `sk_` and is shown only once.
3. Open the settings, go to **Nepali**, paste it there and click **Add key**. Kurakani saves
   it and checks it with one second of silence.

- Only Nepali and English are typed. If ElevenLabs answers in the letters of another
  language, Kurakani asks once more, and turns what is left into Nepali letters.
- Rarely, a speech model gets stuck and writes the same word hundreds of times. Kurakani
  keeps only the first.
- In Devanagari, common English words are still written in English letters: "त्यो
  file email मा पठाउ". That uses a list of about 2,300 words on your computer. Add others to
  your personal dictionary.
- **Write Nepali as** in the same place chooses the letters: **Romanized** (the default),
  the way people type in messages, or **Devanagari**. In Romanized, "भोलि meeting छ" becomes
  "bholi meeting cha".
  Numbers such as "पैँतिस सय" become digits: 3500. It happens on your computer, with a list
  of about 3,000 words and spelling rules, so the text is not sent anywhere for it. Your
  dictionary is used afterwards, so "cha" -> "chha" works.
- In Romanized, ko, ma, le, lai, bata, sanga and samma are words of their own after English
  words and names ("laptop ko", "Kathmandu ma"), but not after Nepali words ("gharma"). Inside
  a sentence, only names and brands start with a capital letter: "kasto cha weather". A word
  that Kurakani does not know keeps its capital letter, as it may be a name.
- In Nepali text, the cleanup removes sounds such as "अ", "अँ" and "um", and what you correct
  with "sorry", "ए होइन" or "होइन होइन": "भोलि sorry पर्सि आउँछु" becomes "पर्सि आउँछु". It only
  does so if it is clear what replaces what. An apology stays. It works on your computer, by
  rules, so it understands less than the cleanup of English with Groq.
- If ElevenLabs fails, its free limit is reached or you are offline, Kurakani understands
  English only, as without the key. It tells you once.
- With the speech engine **On this PC only**, nothing is sent and Nepali is off.
- The free plan of ElevenLabs is for non-commercial use only.

The key is stored in Windows Credential Manager, the macOS Keychain or the keyring of your Linux
desktop, never in a plain file.

## Text cleanup

Cleanup works by itself. It removes um and uh, fixes punctuation, and keeps only what you
meant when you correct yourself. It uses:

1. **Groq**, if you saved a key.
2. **Built-in rules** otherwise, or if Groq fails, takes too long or reaches its free limit.
   They always work: they remove um, uh, er, erm and hmm, and fix repeats, spacing and
   capitals.

To paste exactly what the speech engine wrote, turn off **Clean up my text** under **General**
in the settings.

Results from Groq are checked. If one has too many words that you did not say, the rules
are used instead. The check cannot catch every mistake.

### Set up Groq (optional)

1. Create a free API key at [console.groq.com/keys](https://console.groq.com/keys).
2. Open the settings, go to **Groq**, paste it there and click **Add key**. Kurakani saves it
   and checks that Groq has both models it uses. The check sends no audio or text.

From then on, Groq transcribes your speech and cleans up the text.

The **Groq** page shows which models are used. If Groq retires one, Kurakani switches to
the best model Groq still has and remembers it. If there is none, it uses your computer
for speech and the built-in rules for cleanup, and tells you once to update Kurakani.

The key is stored in Windows Credential Manager, the macOS Keychain or the keyring of your Linux
desktop, never in a plain file. **Remove key** deletes it.
Groq limits how much you can use it for free. When you reach the limit, Kurakani uses your
computer for a while.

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

**Audio is never written to disk.** It is kept in memory only. Kurakani has no server of its own.

On Windows, Mac and Linux:

- **Audio goes to Groq only if** you saved a Groq key and the speech engine is Automatic or
  Groq only. Kurakani says so in the settings and when it starts. Without a key, or with
  **On this PC only**, audio stays on your computer.
- **Audio goes to ElevenLabs only if** you saved an ElevenLabs key and the speech engine is not
  **On this PC only**.
- **The transcript goes to Groq only if** you saved a key and **Clean up my text** is on.
  Text with Nepali in it is never sent there.
- **Dictated text is not written to the log file.** If you start Kurakani in a console, the
  text is shown there.
- The word count in the settings window stores only numbers.
- The text passes through the clipboard, so clipboard history and clipboard managers may
  keep it. Copied text is put back afterwards. A copied image or file is lost.
- Kurakani goes online to download models, to use Groq or ElevenLabs if you set them up, and to check for a
  new version. That check asks GitHub about the latest release and sends nothing about you.
  Turn it off under **General > Updates**.

On Android:

- **Your audio goes straight from your phone to ElevenLabs or Groq**, with your own key.
- **The text goes to Groq only if** you added a Groq key, it is English, and **Clean up my text**
  is on. Text with Nepali in it is never sent there.
- **Accessibility** is used to see that a text field is open, whether it is a password field and
  which app it is in, and to type your words. For that, Kurakani may read the text of that one
  field. It does not look at other fields, and nothing of this leaves your phone.
- Your keys are encrypted with the Android Keystore and stay on your phone.
- Only when you tap **Check for updates**, Kurakani asks GitHub for the list of versions.

## Files

| What | Windows | Mac |
| --- | --- | --- |
| Settings | `%LOCALAPPDATA%\kurakani\config.json` | `~/Library/Application Support/kurakani/config.json` |
| Word count | `%LOCALAPPDATA%\kurakani\stats.json` | `~/Library/Application Support/kurakani/stats.json` |
| Speed check and update notice | `%LOCALAPPDATA%\kurakani\state.json` | `~/Library/Application Support/kurakani/state.json` |
| Log | `%LOCALAPPDATA%\kurakani\Logs\kurakani.log` | `~/Library/Logs/kurakani/kurakani.log` |
| Downloaded models | `%LOCALAPPDATA%\kurakani\Cache\models` | `~/Library/Caches/kurakani/models` |

On Linux, the settings, the word count and the speed check are in `~/.config/kurakani`, the log is
`~/.local/state/kurakani/log/kurakani.log`, and the models are in `~/.cache/kurakani/models`.

A few settings are only in `config.json`, such as the delays below and the Groq models
(`groq_speech_model` for speech, `groq_model` for cleanup). Restart Kurakani after you edit
that file.

## Troubleshooting

**No microphone, or only silence**

- Windows: in Windows Settings > Privacy & security > Microphone, turn on **Microphone
  access** and **Let desktop apps access your microphone**.
- Mac: in System Settings > Privacy & Security > Microphone, turn on Kurakani.
- Choose another microphone in Kurakani's settings, under **Transcription**.

**The text is not pasted**

- Stay in the same text field until the text appears.
- If your old clipboard is pasted instead, set `restore_delay_ms` in `config.json` to `1000`.
- If nothing appears, set `paste_delay_ms` to `150`.

**On a Mac, the key does nothing or nothing is pasted**

- Click the menu bar icon and choose **Permissions and help**. Turn on what it shows as
  missing, then click **Restart Kurakani**.

**It does not work in one app**

- Windows: the app may be running as administrator. Windows then blocks Kurakani. Run that app
  normally, or start Kurakani as administrator too.

**"Kurakani is already running"**

- Look for its icon in the system tray, also behind the **^** arrow, or in the Mac menu bar.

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

### Build the Mac app

GitHub Actions builds `Kurakani-<version>-mac.dmg` from `main` on Apple Silicon Macs (see
`.github/workflows/mac.yml`). It runs the tests, builds and checks the app, and tries a
dictation from the disk image. On a Mac you can run `bash build_mac.sh` yourself.

### Build the Linux package

On any Linux with Docker:

```sh
bash build_linux.sh
```

It builds in a container with Ubuntu 22.04, because the app only runs on systems at least as new
as the one it was built on. It runs the tests, builds and checks the app, and writes the package
to `dist`. `bash installer/linux/try_deb.sh` then installs and tries it on new Debian and Ubuntu
systems, also in containers. GitHub Actions does both (see `.github/workflows/linux.yml`).

### Build the Android app

GitHub Actions builds and signs `Kurakani-<version>-android.apk` (see
`.github/workflows/android.yml`). It also checks that the app writes the same text as the desktop
app, compares a picture of every screen, and tries the app on Android 10, 13 and 16.

### Run from source on a Mac

You need Python 3.11 with Tk. In Terminal, in the project folder:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m kurakani.main
```

The default hotkey is **Right Option**. In System Settings > Privacy & Security, allow
Terminal under **Accessibility**, **Input Monitoring** and **Microphone**, then restart
Terminal. A Groq key is stored in the macOS Keychain.

### Run from source on Linux

For which systems, see **Install > Linux**.

1. Install what Kurakani needs. With X11, install `xsel` instead of `wl-clipboard`:

   ```sh
   sudo apt install python3-venv python3-dev python3-tk gcc libportaudio2 wl-clipboard
   ```

2. Allow Kurakani to notice the hotkey and to paste, then restart the computer. The welcome
   window shows these commands too. **Every program
   you start can then see what you type, and press keys.** Only do this if you accept that:

   ```sh
   sudo usermod -aG input $USER
   echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/70-kurakani.rules
   ```

3. In the project folder, with Python 3.11 or later:

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   .venv/bin/python -m kurakani.main
   ```

Hold **Right Ctrl**, speak, and release. The text is pasted with Shift+Insert.

Click the tray icon to mute Kurakani, open the settings or quit. Debian's GNOME shows no tray
icons without the AppIndicator extension. There, run the last command once more while Kurakani
runs to open the settings, and press Ctrl+C in the terminal to quit. In the settings you can choose
another hotkey and add your keys for ElevenLabs (Nepali) and Groq. If Right Ctrl is your Compose
key, choose another one: Compose would swallow the paste.

To use Kurakani without a terminal, turn on **Start on login** in the settings. If you move the
project folder, turn it off and on again. Without a tray icon, `pkill -f start_kurakani.pyw`
quits a copy that was started this way.

Without a Groq key, the first start downloads the speech model (about 1.6 GB).

## Project structure

```text
start_kurakani.pyw       Starts Kurakani without a console window
requirements.txt         The Python packages it needs
requirements-build.txt   Exact versions of everything in the Windows app
requirements-build-mac.txt  Exact versions of everything in the Mac app
requirements-build-linux.txt  Exact versions of everything in the Linux package
build.ps1                Builds the Windows installer
build_mac.sh             Builds the Mac disk image
build_linux.sh           Builds the Linux package
installer/               What the builds use: PyInstaller, Inno Setup, Mac and Linux files, licences
.github/workflows/       Builds and checks the Mac, Linux and Android apps on GitHub
android/                 The Android app, in Kotlin
  app/src/test/pictures/ A picture of every screen, which the tests compare
shared/                  Used by the desktop and the Android app
  word_lists/            English words as they are spelled in Nepali letters
  rules.json             The tables of the text rules, places, brands and services
  cleanup-prompt.txt     The instructions for the cleanup with Groq
kurakani/
  __init__.py            The version number
  main.py                Starts the app and controls each dictation
  audio.py               Records the microphone, including the pre-roll
  transcribe.py          Downloads and runs the Whisper model
  groq_speech.py         Speech to text with Groq
  scribe.py              Speech to text with ElevenLabs, for Nepali
  shared.py              Finds the files of the shared folder
  english_letters.py     Writes English words in Nepali text in English letters
  letters.py             Keeps out letters that are neither Nepali nor English
  repeats.py             Cuts off a word that a speech model repeats without end
  romanize.py            Nepali in Roman letters, and the style of the spelling
  names.py               Capital letters, and "ko" and "ma" after English words and names
  nepali_numbers.py      Spoken Nepali numbers as digits, for Roman letters
  nepali_cleanup.py      Takes sounds of thinking and corrections out of Nepali
  vocabulary.py          The hint of words to expect
  nepali_words.py        Nepali places, names and brands for the hint
  compare.py             For developers: compares the engines (--compare)
  preview.py             Live preview with Vosk
  cleanup.py             Text cleanup with Groq or rules
  dictionary.py          Personal dictionary
  inject.py              Pastes the text and restores the clipboard
  paste_windows.py       Clipboard and paste shortcut on Windows
  paste_macos.py         Clipboard and paste shortcut on macOS
  paste_linux.py         Clipboard and paste shortcut on Linux
  hotkey.py              Watches the hotkey
  hotkey_rules.py        What the hotkey does, on both systems
  hotkey_windows.py      The hotkey on Windows
  hotkey_macos.py        The hotkey on macOS
  hotkey_linux.py        The hotkey on Linux
  session_linux.py       Notices a locked screen on Linux
  keys_macos.py          Key codes of a Mac keyboard
  keyboards_linux.py     Finds the keyboards on Linux, and their key codes
  permissions.py         The permissions macOS asks for
  hud.py                 HUD animation, shared by both systems
  hud_geometry.py        HUD sizes, colours and bar heights
  hud_windows.py         HUD window on Windows
  hud_macos.py           HUD window on macOS
  hud_linux.py           Draws the HUD on Linux, with X11 or XWayland
  tray.py                Tray icon and its menu on Windows
  tray_macos.py          Menu bar icon and its menu on macOS
  tray_linux.py          Tray icon, its menu and notifications on Linux
  settings.py            Checks and saves settings
  settings_window.py     The settings window
  settings_keys.py       Its part for adding and removing an API key
  welcome_window.py      The window for new users, with the download progress
  ui.py                  Looks shared by these windows
  settings_process.py    Runs the settings window separately on macOS and Linux
  config.py              Reads and writes config.json
  stats.py               Counts pasted words
  desktop.py             Notifications, start on login, single copy
  updates.py             Checks GitHub for a new version
  logs.py                Log file, without dictated text
  selftest.py            Checks that the built app is complete
  user_data.py           Deletes all settings and models, for the uninstaller
tests/
  test_accuracy.py       Speech engines, hint, models and speed check
  test_app.py            The app, log, tray and launcher
  test_cleanup.py        Text cleanup and config file
  test_dictionary.py     Personal dictionary
  test_installed.py      First run, test folder and start on login of the installed app
  test_linux.py          The parts for Linux (they run on Linux only)
  test_hud_linux.py      The HUD of Linux
  test_tray_linux.py     The tray icon and notifications of Linux
  test_macos.py          The parts for macOS (most run on a Mac only)
  test_scribe.py         Nepali with ElevenLabs
  test_parity.py         What the Android app must write too
  parity/                Thousands of texts, and what the desktop app makes of them
  test_repeats.py        Words repeated without end
  test_romanize.py       Nepali in Roman letters
  test_settings.py       Settings and live changes
  test_settings_window.py  The pages with the API keys
  test_updates.py        The check for a new version
```

To run the tests, which need no microphone, internet or API key:

```powershell
.\.venv\Scripts\python.exe -m unittest discover tests
```

## Roadmap

- Nepali without internet

## Built with

- Whisper large-v3-turbo on [Groq](https://groq.com), if you add a key
- Scribe by [ElevenLabs](https://elevenlabs.io), if you add a key
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and
  [CTranslate2](https://github.com/OpenNMT/CTranslate2), running OpenAI's
  [Whisper](https://github.com/openai/whisper) models
- [Vosk](https://alphacephei.com/vosk/) with `vosk-model-small-en-us-0.15` for the live
  preview
- `openai/gpt-oss-20b` on [Groq](https://groq.com) for the optional AI cleanup
- [sounddevice](https://github.com/spatialaudio/python-sounddevice),
  [python-soxr](https://github.com/dofuuz/python-soxr) and [NumPy](https://numpy.org) for
  audio
- [pynput](https://github.com/moses-palmer/pynput),
  [pyperclip](https://github.com/asweigart/pyperclip) and
  [pystray](https://github.com/moses-palmer/pystray) for keys, clipboard and tray icon
- Tkinter and [Pillow](https://python-pillow.org) for the windows and drawings
- [Kotlin](https://kotlinlang.org) and
  [Jetpack Compose](https://developer.android.com/compose) for the Android app
- [keyring](https://github.com/jaraco/keyring) for storing the API key
- [PyInstaller](https://pyinstaller.org) and [Inno Setup](https://jrsoftware.org) for the
  Windows installer, which also installs the licences of all these projects
