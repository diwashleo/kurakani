# Release notes

## 1.5.0

### What Kurakani does

Kurakani turns your voice into clean text at your cursor, in any app. On Windows and Mac you hold a key while you speak. On Android you tap a small bubble above your keyboard.

### New in 1.5.0

- **Kurakani for Android.** It understands Nepali and English like the desktop app, and writes with the same rules.
- **Windows and Mac write nicer Romanized text.** Inside a sentence, English words start with a small letter: "kasto cha weather". Names and brands keep their capital letter.
- **"ko", "ma", "le", "lai", "bata", "sanga" and "samma" are separate words** after English words and names: "Kathmandu ko", "laptop ko", "office ma". Nepali words stay together: "gharma".

### Downloads

| System | File | Size |
| --- | --- | --- |
| Windows 11, 64-bit (Intel or AMD) | `KurakaniSetup-1.5.0.exe` | 61 MB |
| Mac with Apple Silicon (M1 or newer), macOS 13 or later | `Kurakani-1.5.0-mac.dmg` | 59 MB |
| Phone with Android 10 or later | `Kurakani-1.5.0-android.apk` | 3 MB |

Kurakani understands English, and Nepali if you add a free ElevenLabs key. You need a microphone, but not Python. On Android you always need a free key, from ElevenLabs or Groq.

### Install on Windows

1. Download `KurakaniSetup-1.5.0.exe` below.
2. Run it. It installs for your user only and does not need administrator rights.
3. Keep **Launch Kurakani** ticked and click **Finish**.

Windows will probably show **"Windows protected your PC"** (SmartScreen), because Kurakani is not code-signed yet. If you downloaded it from this page and trust this project, click **More info**, then **Run anyway**. If you are not sure, do not run it. Keep your antivirus on.

Then click in any text box, hold **Right Ctrl**, speak, and release.

### Install on Mac (Apple Silicon)

1. Download `Kurakani-1.5.0-mac.dmg` below and open it.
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

### Install on Android

1. On your phone, open this page and tap `Kurakani-1.5.0-android.apk` below.
2. Open the downloaded file. If Android asks, allow your browser to install unknown apps, go back, and tap **Install**. If you have a test version, tap **Update**: your keys and settings stay.
3. Open Kurakani and follow the four steps of **Setup**. It asks for a free ElevenLabs key (Nepali and English). If you only speak English, a free Groq key is enough.

Google Play Protect may warn that it does not know the app, because Kurakani is not on Google Play. If you downloaded it from this page and trust this project, tap **More details**, then **Install anyway**. If you are not sure, do not install it.

Is a switch grey, or does Android say **"Restricted setting"**? Android does that to apps that are not from Google Play. You only need to allow it once:

1. Open **Settings > Apps > Kurakani**.
2. Tap **⋮** at the top right, then **Allow restricted settings**. On some phones it is at the bottom of the page.
3. Go back to Kurakani and try again.

If **Allow restricted settings** is not there, try to turn on Kurakani under **Accessibility** once, close the message, and look again.

Then tap a text field in any app, tap the bubble, speak, and tap it again. The bubble stays away from password fields and from the banking and payment apps that it knows. It needs internet.

### First start

On Windows and Mac, Kurakani downloads its speech model, about 1.6 GB. A small window shows the progress and tells you when it is ready. After that, English works offline.

### Features on Windows and Mac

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
- **HUD and live preview:** a small overlay whose bars move with your voice, and optionally the words while you speak.
- **Tray or menu bar icon and settings:** shows what Kurakani is doing, with a mute button and a settings window. Changes work without a restart.
- **Update check:** at startup and once a day, Kurakani asks GitHub whether there is a new version, and tells you if there is. Nothing is downloaded or installed by itself. You can turn it off in the settings.

### Privacy

On Windows and Mac:

- **Without a key**, your voice and text stay on your computer. Audio is never saved to disk.
- **With a Groq key**, your audio and the text are sent to Groq. Kurakani says so in the settings and when it starts.
- **With an ElevenLabs key**, your audio is sent to ElevenLabs, in English too. If ElevenLabs fails and you also have a Groq key, the audio goes to Groq instead. Text with Nepali in it is never sent to Groq.
- With the speech engine **On this PC only** (**On this Mac only** on a Mac), no audio is sent anywhere, and Nepali is off.
- Keys are kept in Windows Credential Manager or the macOS Keychain.
- Kurakani also goes online to download the speech model and to check for a new version. That check sends nothing about you.

On Android:

- Your audio goes straight from your phone to ElevenLabs or Groq, with your own key. Audio is never saved, and Kurakani has no server. English text goes to Groq for the cleanup if you add a Groq key. Nepali text is never sent there.
- Accessibility is used to see that a text field is open and to type your words. Nothing that Kurakani sees this way leaves your phone.
- Your keys are encrypted with the Android Keystore.
- Only when you tap **Check for updates**, Kurakani asks GitHub for the list of versions.

The SHA-256 of all three downloads is in the notes of the release on GitHub.
