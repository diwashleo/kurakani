# Release notes

## 1.6.0

### What Kurakani does

Kurakani turns your voice into clean text at your cursor, in any app. Hold a key, speak, and release. It runs on Windows, on Macs with Apple Silicon and now on Linux. It understands English, and Nepali if you add a free ElevenLabs key.

### New in 1.6.0

- **Kurakani for Linux.** Dictate in English and Nepali on Ubuntu, Debian and systems based on them, such as Pop!_OS and Linux Mint, with Wayland or X11. It has the same settings, tray icon and sound-wave overlay. Nothing is recorded or pasted while the screen is locked, on desktops that report it.

Thank you to [@amit5885](https://github.com/amit5885), who built the Linux support!

Linux support is new. It was used for real dictation on Pop!_OS 24.04 with COSMIC. On Ubuntu 22.04 and 24.04 and on Debian 12 and 13, only installing, starting and removing it was tested, automatically. There is no live preview on Linux yet. If something does not work, please [tell us](https://github.com/diwashleo/kurakani/issues).

There are no new features for Windows and Mac in this release. There is no new version for Android: the newest app is in [release 1.5.0](https://github.com/diwashleo/kurakani/releases/tag/v1.5.0).

### Downloads

| System | File | Size |
| --- | --- | --- |
| Windows 11, 64-bit (Intel or AMD) | `KurakaniSetup-1.6.0.exe` | 61 MB |
| Mac with Apple Silicon (M1 or newer), macOS 13 or later | `Kurakani-1.6.0-mac.dmg` | 59 MB |
| Ubuntu 22.04, Debian 12 or later, and systems based on them, 64-bit (Intel or AMD) | `kurakani_1.6.0_amd64.deb` | 75 MB |

You need a microphone, but not Python.

### Install on Windows

1. Download `KurakaniSetup-1.6.0.exe` below.
2. Run it. It installs for your user only and does not need administrator rights.
3. Keep **Launch Kurakani** ticked and click **Finish**.

Windows will probably show **"Windows protected your PC"** (SmartScreen), because Kurakani is not code-signed yet. If you downloaded it from this page and trust this project, click **More info**, then **Run anyway**. If you are not sure, do not run it. Keep your antivirus on.

Then click in any text box, hold **Right Ctrl**, speak, and release.

### Install on Mac (Apple Silicon)

1. Download `Kurakani-1.6.0-mac.dmg` below and open it.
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

### Install on Linux

1. Download `kurakani_1.6.0_amd64.deb` below, then install it in a terminal:

   ```sh
   sudo apt install ~/Downloads/kurakani_*_amd64.deb
   ```

2. Open **Kurakani** from your apps. The welcome window shows two commands, with a button to copy them:

   ```sh
   sudo usermod -aG input $USER
   echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/70-kurakani.rules
   ```

   - The first one adds you to the group `input`. Kurakani can then notice the hotkey in every app.
   - The second one lets that group make a virtual keyboard. Kurakani uses it to paste.

   **This is not only for Kurakani: every program you start can then see what you type, and press keys.** Only run the commands if you accept that.

3. Restart the computer, then open Kurakani again.

Then click in any text box, hold **Right Ctrl**, speak, and release. If Right Ctrl is your Compose key, choose another key in the settings. On a desktop without tray icons, such as GNOME on Debian, open Kurakani once more for the settings.

To remove Kurakani, run `sudo apt remove kurakani`. To undo the two commands as well:

```sh
sudo rm /etc/udev/rules.d/70-kurakani.rules
sudo gpasswd -d $USER input
```

### First start

Kurakani downloads its speech model, about 1.6 GB. A small window shows the progress and tells you when it is ready. After that, English works offline.

### Features

- **Accurate speech recognition** with Whisper large-v3-turbo on your computer. It knows Nepali places, names and brands such as Kathmandu, Thamel, Khalti and eSewa, with nothing to set up.
- **Automatic cleanup:** removes um and uh, fixes punctuation, and keeps only what you meant when you correct yourself. It uses Groq if you add a free Groq key, and built-in rules if not. In Nepali, built-in rules remove sounds such as "अ" and "um", and clear corrections: "भोलि sorry पर्सि आउँछु" becomes "पर्सि आउँछु". You can turn it off with **Clean up my text** in the settings.
- **Groq speech (optional):** with a free Groq key, Groq turns your speech into text, which is more accurate and faster. If Groq fails, your computer takes over, so no dictation is lost. If Groq retires a model, Kurakani switches to another one by itself.
- **Nepali (optional):** with a free ElevenLabs key, speak Nepali, English or both in one sentence. Common English words in your Nepali are written in English letters. The **Nepali** page in the settings shows how to get and add the key. Nepali needs internet. The free plan of ElevenLabs has a limit and is for non-commercial use only. When the limit is reached or you are offline, Kurakani understands English only.
- **Write Nepali as:** choose **Romanized** or **Devanagari** under **Nepali** in the settings. Romanized is the default. It writes Nepali the way people type it in messages, and English stays the same:
  - भोलि meeting छ। becomes "bholi meeting cha."
  - दसैँमा घर जाने ticket पैँतिस सय रुपियाँ पर्‍यो। becomes "dasaima ghar jane ticket 3500 rupiya paryo."

  This happens on your computer. If you spell a word another way, such as "chha" for "cha", add it to your personal dictionary.
- **Checks what comes back:** only Nepali and English letters are typed. If a speech model gets stuck and writes the same word over and over, only one is kept.
- **Personal dictionary** for names and terms that come out wrong.
- **HUD and live preview:** a small overlay whose bars move with your voice, and optionally the words while you speak (not on Linux yet).
- **Tray or menu bar icon and settings:** shows what Kurakani is doing, with a mute button and a settings window. Changes work without a restart.
- **Update check:** at startup and once a day, Kurakani asks GitHub whether there is a new version, and tells you if there is. Nothing is downloaded or installed by itself. You can turn it off in the settings.

### Privacy

- **Without a key**, your voice and text stay on your computer. Audio is never saved to disk.
- **With a Groq key**, your audio and the text are sent to Groq. Kurakani says so in the settings and when it starts.
- **With an ElevenLabs key**, your audio is sent to ElevenLabs, in English too. If ElevenLabs fails and you also have a Groq key, the audio goes to Groq instead. Text with Nepali in it is never sent to Groq.
- With the speech engine **On this PC only** (**On this Mac only** on a Mac), no audio is sent anywhere, and Nepali is off.
- Keys are kept in Windows Credential Manager, the macOS Keychain or the keyring of your Linux desktop.
- Kurakani also goes online to download the speech model and to check for a new version. That check sends nothing about you.

The SHA-256 of all three downloads is in the notes of the release on GitHub.
