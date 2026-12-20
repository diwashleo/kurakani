# Release notes

## 1.2.0

### What Kurakani does

Kurakani is push-to-talk dictation for Windows and Mac. Hold a key, speak, release, and clean text appears at your cursor in any app.

### Downloads

| System | File | Size |
| --- | --- | --- |
| Windows 11, 64-bit (Intel or AMD) | `KurakaniSetup-1.2.0.exe` | 61 MB |
| Mac with Apple Silicon (M1 or newer), macOS 13 or later | `Kurakani-1.2.0-mac.dmg` | 59 MB |

Kurakani understands English only for now. You need a microphone, but not Python.

### Install on Windows

1. Download `KurakaniSetup-1.2.0.exe` below.
2. Run it. It installs for your user only and does not need administrator rights.
3. Keep **Launch Kurakani** ticked and click **Finish**.

Windows will probably show **"Windows protected your PC"** (SmartScreen), because Kurakani is not code-signed yet. If you downloaded it from this page and trust this project, click **More info**, then **Run anyway**. If you are not sure, do not run it. Keep your antivirus on.

Then click in any text box, hold **Right Ctrl**, speak, and release.

### Install on Mac (Apple Silicon)

1. Download `Kurakani-1.2.0-mac.dmg` below and open it.
2. Drag **Kurakani** onto the **Applications** folder.
3. Open Kurakani from your Applications folder.

macOS will say that it cannot check the app, because Kurakani is not notarized by Apple yet. If you downloaded it from this page and trust this project:

1. Click **Done** in the message.
2. Open **System Settings > Privacy & Security** and scroll down.
3. Click **Open Anyway** next to Kurakani, then confirm.

A welcome window then asks for three permissions. Turn each one on in System Settings:

- **Microphone**, to hear you while you hold the key.
- **Input Monitoring**, to notice the key in every app.
- **Accessibility**, to paste the text where your cursor is.

If the window says so, click **Restart Kurakani**. Then click in any text box, hold **Right Option**, speak, and release. Kurakani has an icon in the menu bar, but none in the Dock.

### First start

Kurakani downloads its speech model, about 1.6 GB. A small window shows the progress and tells you when it is ready. After that, it works offline.

### Features

- **Accurate speech recognition** with Whisper large-v3-turbo on your computer. It knows Nepali places, names and brands such as Kathmandu, Thamel, Khalti and eSewa, with nothing to set up.
- **Automatic cleanup:** removes um and uh, fixes punctuation, and keeps only what you meant when you correct yourself. It uses Groq if you add a free Groq key, and built-in rules if not. You can turn it off with **Clean up my text** in the settings.
- **Groq speech (optional):** with a free Groq key, Groq turns your speech into text, which is more accurate and faster. If Groq fails, your computer takes over, so no dictation is lost. If Groq retires a model, Kurakani switches to another one by itself.
- **Personal dictionary** for names and terms that come out wrong.
- **HUD and live preview:** a small overlay whose bars move with your voice, and optionally the words while you speak.
- **Tray or menu bar icon and settings:** shows what Kurakani is doing, with a mute button and a settings window. Changes work without a restart.
- **Update check:** at startup and once a day, Kurakani asks GitHub whether there is a new version, and tells you if there is. Nothing is downloaded or installed by itself. You can turn it off in the settings.

### Privacy

- **Without a Groq key**, your voice and text stay on your computer. Audio is never saved to disk.
- **With a Groq key**, your audio and the text are sent to Groq. Kurakani says so in the settings and when it starts. The key is kept in Windows Credential Manager or the macOS Keychain.
- Kurakani also goes online to download the speech model and to check for a new version. That check sends nothing about you.

The SHA-256 of both downloads is in the notes of the release on GitHub.
