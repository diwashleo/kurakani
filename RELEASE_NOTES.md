# Release notes

## 1.1.2

### What Kurakani does

Kurakani is push-to-talk dictation for Windows. Hold a key, speak, release, and clean text appears at your cursor in any app.

### Download and install

1. Download `KurakaniSetup-1.1.2.exe` below (61 MB).
2. Run it. It installs for your user only and does not need administrator rights or Python.
3. Keep **Launch Kurakani** ticked and click **Finish**.

Windows will probably show **"Windows protected your PC"**, because Kurakani is not code-signed yet. If you downloaded it from this page and trust this project, click **More info**, then **Run anyway**. If you are not sure, do not run it. Keep your antivirus on.

### First start

1. Kurakani downloads its speech model, about 1.6 GB. A small window shows the progress and tells you when it is ready.
2. Click in any text box, hold **Right Ctrl**, speak, then release. The text appears where your cursor is.

### Features

- **Accurate speech recognition** with Whisper large-v3-turbo on your PC. It knows Nepali places, names and brands such as Kathmandu, Thamel, Khalti and eSewa, with nothing to set up.
- **Automatic cleanup:** removes um and uh, fixes punctuation, and keeps only what you meant when you correct yourself. It uses Groq if you add a free Groq key, and built-in rules if not. You can turn it off with **Clean up my text** in the settings.
- **Groq speech (optional):** with a free Groq key, Groq turns your speech into text, which is more accurate and faster. If Groq fails, your PC takes over, so no dictation is lost.
- **Personal dictionary** for names and terms that come out wrong.
- **HUD and live preview:** a small overlay whose bars move with your voice, and optionally the words while you speak.
- **Tray icon and settings:** shows what Kurakani is doing, with a mute button and a settings window. Changes work without a restart.
- **Update check:** at startup and once a day, Kurakani asks GitHub whether there is a new version, and tells you if there is. Nothing is downloaded or installed by itself. You can turn it off in the settings.

### Privacy

- **Without a Groq key**, your voice and text stay on your PC. Audio is never saved to disk.
- **With a Groq key**, your audio and the text are sent to Groq. Kurakani says so in the settings and when it starts.
- Kurakani also goes online to download the speech model and to check for a new version. That check sends nothing about you.

### Requirements

- Windows 10 or 11, 64-bit (Intel or AMD).
- A microphone.
- English only for now.

The SHA-256 of the installer is in the notes of the release on GitHub.
