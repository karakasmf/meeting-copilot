# Meeting Copilot

**English** · [Türkçe](README.tr.md)

**Live captions, translation and AI-suggested answers** for online meetings — Zoom, Teams, Meet, the browser, any app. A Windows desktop application.

- **Captions** run on your own computer with Whisper on the graphics card: your audio never leaves the machine, and it's free.
- **Translation** and **suggested answers** use the Claude API with your own API key.

> Version 1.0.0: Start / Stop listening, one-click translation on/off, captions, translation, suggested answers, context files and profiles, hotkeys,
> spending tracking and limits, hiding from screen sharing, first-run wizard, tray icon,
> Setup.exe installer, update check, uninstall that asks what to delete. See [CHANGELOG.md](CHANGELOG.md).

**Contents:** [Download](#download) · [Quick start](#quick-start) · [Installation](#installation-windows) ·
[Window and buttons](#window-and-buttons) · [Captions](#captions) · [Translation](#translation) ·
[Suggested answers](#suggested-answers) · [Context files and profiles](#context-files-and-profiles) ·
[Settings](#settings-) · [Hotkeys](#hotkeys) · [Spending](#spending-and-limits) ·
[Hiding from screen sharing](#hiding-from-screen-sharing) · [Folders](#folders-and-files) ·
[Command line](#command-line) · [Troubleshooting](#troubleshooting) · [Privacy](#privacy) · [License](#license)

---

## Download

Download the latest **`MeetingCopilot-Setup-<version>.exe`** from the **Releases** page of this repository
(right-hand side of the repository page → *Releases*). No Python or other software is needed.

Developers can also run it from source — see [Developer setup](#b-developer-setup-setupbat).

---

## Quick start

1. Install with **Setup.exe** (no Python needed), or use `setup.bat` for a developer setup.
2. Start it from the **Meeting Copilot** shortcut on your desktop.
3. On first launch the **setup wizard** opens: languages, Claude API key (optional), context files,
   privacy and spending limit. It takes about a minute; everything can be changed later in ⚙.
4. Put on headphones and make sure the **Me** button is on (blue).
5. When someone asks you a question in the meeting, press **Ctrl+Alt+Enter**. The suggestion appears in the right panel.

---

## Installation (Windows)

### A) With Setup.exe (recommended, no Python needed)

1. Run `MeetingCopilot-Setup-<version>.exe`. It does not need administrator rights; it installs into your
   own user folder and adds desktop and Start menu shortcuts.
2. On first launch the Whisper model is downloaded (~1.6 GB for GPU / ~0.5 GB for CPU). Progress is shown in the status bar.
3. **If you have an NVIDIA graphics card:** ⚙ → **GPU acceleration → Download GPU libraries (~1 GB)**,
   then **Restart now** when it finishes. The NVIDIA libraries are not in the installer for licensing and size
   reasons; they are downloaded from NVIDIA's official packages. Without a graphics card the program runs on the CPU (with a smaller model).
4. **Updating:** download and run the new `MeetingCopilot-Setup-<version>.exe`. It installs over the old version
   in the same folder (no need to uninstall first), closes Meeting Copilot if it is running, and keeps your
   settings, API key, transcripts and downloaded models.
5. **Uninstall:** Windows Settings → Apps → Installed apps → Meeting Copilot → Uninstall (or the
   "Uninstall Meeting Copilot" shortcut in the Start menu). A window then lists your personal data with
   checkboxes — transcripts, context files, downloaded models (~1.5 GB), GPU libraries (~1 GB), settings and
   logs, the stored API key. Nothing is deleted unless you tick it. A context folder you chose yourself is never deleted.
6. The program is not code-signed, so Windows may show "Windows protected your PC" on first run:
   **More info → Run anyway**.

**Building Setup.exe** (once, on a computer with the developer setup):

1. Install [Inno Setup 6](https://jrsoftware.org/isdl.php) (`winget install JRSoftware.InnoSetup`).
2. Run `build_installer.bat`. Output: `dist\MeetingCopilot-Setup-<version>.exe`.
   Without Inno Setup only the program folder (`dist\MeetingCopilot\MeetingCopilot.exe`) is prepared.
3. On GitHub, the workflow in `.github\workflows\build-windows.yml` builds the same Setup.exe in the cloud:
   **Actions → Build Windows installer → Run workflow**, or automatically when a version tag (e.g. `v1.0.0`)
   is pushed. A tag build also creates the Release with the Setup.exe attached.

### B) Developer setup (setup.bat)

1. **Python 3.11–3.13** must be installed ([python.org](https://www.python.org/downloads/), with
   "Add python.exe to PATH" ticked). Keep the NVIDIA driver up to date; the CUDA Toolkit is not needed.
2. Double-click `setup.bat` (or run `.\setup.bat` in PowerShell). The script:
   - creates the `.venv` virtual environment and installs the packages,
   - installs the GPU libraries if an NVIDIA GPU is present (~1 GB),
   - runs a system check and downloads the Whisper model (~1.6 GB the first time).
3. The check output should show `Model ready : large-v3-turbo · CUDA`.
   If it says `CPU`, the program works but more slowly and less accurately.

**Updating:** when new version files arrive, run `setup.bat` once more. It installs new packages and
keeps your settings and files.

**Starting:** use the **Meeting Copilot** shortcut on the desktop or in the Start menu. It starts the program
without a console window. If the program is already running, the shortcut brings its window to the front.
If the shortcuts get deleted, recreate them with `create_shortcuts.bat`.
`run.bat` works too — use it to see log lines in a console or to pass parameters.

**Closing:** with the **✕** button in the window. Closing the Settings or Hotkeys windows does not close the program.
The main window does not appear in the taskbar; **Ctrl+Alt+H** hides and shows it.

---

## Window and buttons

```
┌───────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ● Meeting Copilot  Start  Translate [English]→[Turkish]  Me A− A+ ◐ Clear Transcripts Hotkeys ⚙ ✕ │
├──────────────────────────────────────────┬────────────────────────────────────────────────────────┤
│ LIVE TRANSCRIPT + TRANSLATION (TR)       │ SUGGESTED ANSWER          Sonnet 5.5 · …               │
│ Them 14:02                               │ • …                                                    │
│ Could you summarize your proposal?       │ • …                                                    │
│ Önerinizi özetler misiniz?               │ Turkish: …                                             │
│ Me 14:02                                 │                                                        │
│ Sure, …                                  │ [Ask Claude about this meeting…] [Suggest]             │
├──────────────────────────────────────────┴────────────────────────────────────────────────────────┤
│ Listening · large-v3-turbo · CUDA · latency ~0.8 s · spent $0.0123 this session                   │
└───────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Item | What it does |
|---|---|
| **●** (in the title) | Green: listening. Grey: stopped or the model is loading. |
| **Start / Stop** | Starts and stops listening. Nothing is captured when the program opens until you press **Start** (to change this: ⚙ → Startup). After **Stop**, speakers and microphone are released; the next **Start** begins a new transcript file. |
| **Translate** | Turns translation on and off. Blue: on. Choosing a language in the right-hand menu also turns it on. |
| **Language pair** | Left menu: spoken language; right menu: translation language. Details: [Captions](#captions), [Translation](#translation). |
| **Me** | Turns the microphone (your own voice) on and off. Blue: on. |
| **A− / A+** | Makes the text smaller or larger. |
| **◐** | Changes window opacity (4 steps). |
| **Clear** | Clears the left and right panels and stops a running suggestion. The transcript file is not affected. |
| **Transcripts** | Opens the folder with meeting transcripts. |
| **Hotkeys** | Shows the hotkeys and lets you change them (also opens with F1). |
| **⚙** | Settings: API key, demo mode, audio devices, languages, models, context files, spending, GPU, privacy. |
| **✕** | Closes the program. Window position, size and choices are saved. |

- **Tray icon:** clicking the icon at the bottom-right of the taskbar shows/hides the window. Its right-click menu has
  Start/Stop listening, Suggest an answer, Settings, Hotkeys, Setup wizard, Transcripts and Quit. Since the main window is not
  in the taskbar, you can bring it back from here if you lose it.
- **Moving:** drag the window by an empty area (title bar or edges).
- **Resizing:** use the grip in the bottom-right corner.
- **Panel width:** drag the thin line between the left and right panels. Drag it all the way right to hide the right panel.
- **Status bar:** state, model and device, average latency, spending and warnings. Errors are shown in red, limit warnings in yellow.

---

## Captions

- **Them**: audio going to your speakers or headphones, i.e. the other participants. **Me**: the microphone, i.e. you.
- The **detected language** is shown next to the speaker, in that language's own name: `Them (Deutsch)`, `Me (English)`,
  `Me (Türkçe)`. If others switch to another language among themselves, you can see it here (in `Auto` mode).
  If the language is fixed, the label always shows that language, because the text is written in it too.
- While someone is speaking, a **grey, italic interim text** appears about every second. When the speaker pauses briefly
  (~0.6 s), the sentence is **finalized** and turns white. Translation and transcript saving only happen for finalized sentences.
- **Meeting language (Them):** chosen from the top-left menu. `Auto` detects the language for each sentence.
  If you know the meeting language, fixing it (e.g. `English`) is faster and more stable.
  Changes apply immediately while the program runs.
- **My language (Me):** ⚙ → **Languages → My language (Me)**. Default `Auto`. Even if the meeting is in English,
  your own speech is transcribed according to this setting.
- **Copying:** select any text with the mouse and press **Ctrl+C**; it is copied as plain text. The selection stays put
  while new speech arrives. Clicking in the transcript or scrolling up pauses it; clicking anywhere else (the
  suggestion panel, a button, the desktop) or the **↓ Latest** button jumps back to the newest lines.
  **Right-click** a line for **Copy this sentence**, **Copy sentence + translation**
  or **Copy whole transcript**. Triple-click selects a whole line.
- **If another language is spoken while the language is fixed** (e.g. meeting set to `English`, others speak German among themselves):
  Whisper is forced to write that speech in English as well, and in practice translates it into English. This usually
  conveys the meaning but can be wrong for names and fast speech. For meetings where several languages may be spoken,
  choose `Auto`: each sentence is written in its own language, and Claude translates it into your chosen language whatever it is.
- In `Auto` mode the grey interim text is not shown until the language has been detected (usually the first 1–2 seconds
  of a sentence). This prevents interim text in the wrong language.
- **Use headphones.** If speaker audio leaks into the microphone, the other participants' words are also transcribed
  as "Me". If you must use speakers, turn **Me** off.
- Long, uninterrupted speech is split every 12 seconds without losing audio.
- Every meeting's transcript is saved automatically (see [Folders](#folders-and-files)). The sentence being spoken when you press ✕ is kept too.
- **Plugging headphones in or out:** if Windows' default speaker or microphone changes during a meeting (e.g. a Bluetooth headset connects), the program switches to the new device within a few seconds. To use a specific device: ⚙ → **Audio devices**.

---

## Translation

- Choose the **translation language** from the menu at the top-left. Each finalized sentence's translation appears below it in **green**,
  about 1 second after the sentence ends.
- The **Translate** button or **Ctrl+Alt+L** turns translation off and on; the language you chose last is kept.
- By default only **Them** is translated. To translate your own speech too, turn on
  ⚙ → **Also translate my own speech (Me)**.
- A sentence that is already in the translation language (e.g. Turkish speech, translation language Turkish) is not translated and costs nothing.
- Translation uses the previous few sentences as context, so half sentences and recognition errors are translated more accurately.
- **Glossary:** the `glossary.md` file in the context folder is followed. Details: [Glossary](#glossary-glossarymd).
- Translation needs a Claude API key. Without one, captions keep working and the status bar shows
  "translation: add API key in ⚙".
- **Trying it without credits:** turn on ⚙ → **Demo mode** (or `.\run.bat --demo`). Nothing is sent to Claude. Under each sentence
  a "DEMO — the Turkish translation … will appear here" line appears, and a sample answer appears in the right panel.
  Demo mode does **not** translate; it only shows where and when the translation will appear.

---

## Suggested answers

When you're asked a question, Claude reads the last few minutes of the transcript and your context files, and writes
talking points in the right panel.

**Two ways to use it:**

1. **Quick suggestion:** **Ctrl+Alt+Enter** or the **Suggest** button. Claude drafts an answer to the latest question or topic.
   To answer a specific sentence instead (for example an earlier question), **right-click** it in the transcript and
   choose **Suggest a reply to this sentence**, or select some text and choose **Suggest a reply to the selected text**.
2. **Your own request:** press **Ctrl+Alt+K** to jump to the question box (or click it), type your request and press **Enter**. Examples:
   - "how do I explain the budget briefly?"
   - "suggest a polite way to say we need more time"
   - "suggest a short answer to this in Turkish"
   - "what did they ask about the dataset?"

   Pressing Enter with an empty box does the same as Suggest.

**Output:**
- 3–5 short bullet points in first person, in the meeting's language (at most ~90 words). If the meeting language
  is set in the top-left menu (not `Auto`), suggestions always use that language; with `Auto`, Claude infers it
  from the transcript.
- If the meeting language differs from your translation language, a one-line gist in that language at the end: "Turkish: …".
- At the bottom: how many seconds the first words took and what the request cost.
- The answer streams in. The first points usually appear within 1–3 seconds.

**Tips:**
- Press as soon as the question ends. An opener like "Good question, let me think…" buys you a few seconds.
- To stop a running suggestion, press **Esc** while the window is focused. A new request cancels the previous one automatically.
- Claude does not invent publications, numbers or experience that aren't in your documents. If information is missing, it answers truthfully in general terms.
- Everything in white can be said out loud as written. If Claude still adds a note to you (e.g. "Keep it short", "Mention that…"),
  it is shown **grey and italic**, so you won't read it out by mistake. The gist in your language is shown in green.
  So the better your context files, the more accurate the suggestions.
- By default the last 3 minutes of the transcript are sent for a suggestion (`answer_minutes` setting).
- **Model:** Sonnet 5.5 is recommended for suggestions (better answers); Haiku 5.5 is faster and cheaper but gives
  weaker suggestions. For translation, Haiku 5.5 is enough. Both are set in ⚙ → **Models**.
- **Suggestion quality:** how long Claude thinks before answering. **Fast** (default) starts in a few seconds;
  **Balanced** thinks a bit more for more careful answers, starts a few seconds later and costs a little more.
  The model decides how capable the answer can be; quality decides how much of that capability is used.
  The badge above the right panel shows both, e.g. `Sonnet 5.5 · Fast`.
  Translation has the same choice (**Translation quality**); keep it on **Fast** unless you need extra care,
  because with Balanced every caption line arrives a few seconds later.
- Above the right panel are the model in use and the **profile menu**. You can switch profiles here with one click before the meeting. Newly created profile folders appear when the menu opens.

---

## Context files and profiles

Context files are the documents Claude uses when suggesting answers: CV, project summaries, notes.
**Profiles** let you group files that change from meeting to meeting. Instead of sending everything every time,
only the relevant files are sent. This keeps answers accurate and costs low.

### Folder structure

⚙ → **Context files** shows the folder path. Default location `Documents\MeetingCopilot\context`:

```
context\
├── glossary.md          glossary (always used for translation and answers)
├── _general\            sent in EVERY meeting
│   ├── cv.pdf
│   └── about-me.md
├── client-meeting\      profile: sent only when selected
│   ├── project-summary.md
│   └── meeting-notes.md
└── project-x\           profile
    └── project-notes.docx
```

- **`_general`**: files useful in every meeting: CV, a 3–4 sentence introduction, job title, areas of expertise.
- **Profile folders**: files for a specific type of meeting. The folder name is the profile name; create as many as you like. Subfolders are included.
- Supported files: `.md .txt .pdf .docx`.

### Creating and choosing a profile

1. Open the folder with ⚙ → **Context files → Open folder**.
2. Create a new folder (e.g. `client-meeting`) and put the relevant files into it.
3. Press **Reload** in Settings. The folder appears in the **Profile** list.
4. Choose the profile. The loaded files and approximate token counts are listed below it.
   Unreadable files are marked red, truncated files yellow.
5. Press **Save**. The profile can also be chosen from the menu above the right panel in the main window.

With **(only _general)** only the general files are sent. What Claude receives for a suggestion:
`_general` + the selected profile + `glossary.md` + the last few minutes of the transcript.

### Other folder actions

- **Change folder…**: moves the context folder somewhere else (e.g. a project folder).
- **Default**: returns to the default folder.
- **Edit glossary**: opens `glossary.md`, creating a sample file if it doesn't exist.

### Tips for good context files

- **A summary beats the full text.** Instead of a 30-page paper, add a half-page summary: goal, method, main results, key numbers.
- **Add a meeting note.** Put a short `meeting-notes.md` in the profile folder: who you're meeting, your goal,
  the 3 points you want to stress, topics to avoid. Suggestions are shaped by it.
- **Scanned PDFs can't be read.** Text can't be extracted from PDFs made of images. Add them as Word or text files instead.
- Files can be updated during the meeting. Changes take effect on the next suggestion.
- The total limit is about 60K tokens (~240K characters). Anything beyond is truncated.
- Context is cached for 1 hour: the first suggestion costs a bit more, later ones are very cheap and fast.

### Glossary (glossary.md)

Rules to follow in translations and answers. Lines starting with `#` are comments and are not sent. Free text is fine:

```
Keep in English: API, KPI, SQL, CRM, SaaS
feature = öznitelik
deadline = teslim tarihi
budget = bütçe
My name is Jane Doe; transcripts may write it as "Jane Do".
```

The file can be edited during a meeting. It takes effect from the next sentence.

---

## Settings (⚙)

| Section | Contents |
|---|---|
| **Audio devices** | The device for meeting audio (Them) and the microphone (Me). Default: the device Windows selects. Changes apply while running. |
| **Claude API key** | Key entry, **Show**, **Test connection** (checks the key and credits with a 1-token request). The key is stored in Windows Credential Manager. **Demo mode:** shows where translation and suggestions appear without sending anything to Claude (free). |
| **Languages** | Your own speaking language (Me). Meeting and translation languages are chosen from the menus in the main window. |
| **Models** | Separate model choice for translation and suggested answers; **Translation quality** and **Suggestion quality** (Fast / Balanced). Option to also translate your own speech. |
| **Context files** | Folder path, changing and opening the folder, glossary, profile choice, loaded files. |
| **Spending** | Spending for this session, this month and all time; billing page; spending limits. |
| **GPU acceleration** | Whether speech recognition runs on the GPU or CPU; downloading the GPU libraries and restarting (Setup.exe installs). |
| **Startup** | Start listening as soon as the program opens (off by default). |
| **Privacy** | Hiding from screen sharing. |
| **Run setup wizard…** | Reopens the first-run wizard. |
| **About** | Version number and the official GitHub page. **Check for updates** compares your version with the latest release on GitHub and offers a **Download** button when a newer one exists. **Report a bug** opens GitHub Issues and copies system information (version, Windows, Python, speech model and device — no API key, file paths or personal data) to the clipboard. **Open log folder**, **View license**, **Third-party licenses**, **What's new** (changelog) and a short privacy summary. |

Menus and number boxes (models, languages, limits…) change only when you click them or use the keyboard; the mouse wheel scrolls the page instead, so values never change by accident.

**Models:**

| Model | Recommended use |
|---|---|
| Claude Haiku 5.5 | Translation (default): fastest and cheapest |
| Claude Sonnet 5.5 | Suggested answers (default): higher quality, ~20× Haiku's cost |
| Claude Opus 5.5 | Highest quality, ~40× Haiku's cost |

### Getting an API key

1. Add credits at [platform.claude.com](https://platform.claude.com) → **Settings → Billing**.
   This is separate from a claude.ai subscription; claude.ai "usage credits" don't work for the API.
2. Create a key at **Settings → API Keys**. The key is shown only once.
3. Paste it into ⚙ → **Claude API key**, check it with **Test connection**, and press **Save**.

---

## Hotkeys

Global hotkeys work even while Zoom or Teams is in front. The **Hotkeys** button or **F1** opens the list.

| Default | Action |
|---|---|
| Ctrl+Alt+Enter | Suggest an answer to the latest question |
| Ctrl+Alt+K | Ask Claude (brings the window to the front and jumps to the question box) |
| Ctrl+Alt+P | Start / stop listening |
| Ctrl+Alt+L | Translation on / off |
| Ctrl+Alt+M | My voice (Me) on / off |
| Ctrl+Alt+H | Show / hide the window |
| F1 (in the window) | Open the Hotkeys window |
| Enter (in the question box) | Send the question |
| Esc (in the window) | Stop the running suggestion |

**Changing a hotkey:** in the Hotkeys window, click the box and press the new key combination.
**✕** removes a hotkey, **Reset to defaults** restores the defaults, **Save** saves.

- Use Ctrl+Alt or Ctrl+Shift with a key, or an F-key. Keys without a modifier are rejected because they would fire while typing.
- The same combination can't be assigned to two actions.
- If another program already uses a combination, that hotkey won't work; the Hotkeys window shows a yellow warning. Choose another combination.
- If a suggestion is requested while the main window is hidden (Ctrl+Alt+H), the window appears automatically.
- Don't use Ctrl+Alt+Space: it is the Claude desktop app's shortcut.
- On some keyboard layouts AltGr is the same as Ctrl+Alt (e.g. Turkish Q: Q → @, E → €, T → ₺, A → æ, S → ß).
  The window warns if you pick such a key. You can still save it, but typing that character will also trigger the hotkey.

---

## Spending and limits

- **Status bar:** this session's spending. If a monthly limit is set, the month's total is shown too (e.g. `$0.31 / $5.00 this month`).
- **⚙ → Spending:** this session, this month and all-time totals, request and token counts.
  Amounts are before tax, calculated from token usage, and cover only Meeting Copilot's spending.
- **Remaining balance:** the Claude API does not report the balance to apps. The **Open billing page** button
  opens the Billing page on platform.claude.com.
- **Spending limits:** **Monthly limit** and **Per-meeting limit** (0 = no limit).
  - At 80% of a limit the status bar turns yellow.
  - When a limit is reached, translation and suggestions pause; captions keep working. The status bar shows "limit reached, AI paused".
  - Raising the limit in Settings resumes them.
- For extra safety you can also set an account-level spending limit on platform.claude.com. That limit covers everything using the same key.

**Estimated cost** (1-hour English meeting, Haiku translation + Sonnet answers, ~20 suggestions): **~$0.30–0.40**.
Captions alone cost nothing.

---

## Hiding from screen sharing

With ⚙ → **Privacy → Hide this window from screen sharing and screenshots** on, Zoom, Teams, Meet and
screen recorders don't capture the window. You still see it on your own screen. The Settings and Hotkeys windows are hidden too.
Requires Windows 10 (2004) or later. Try it once in a test meeting by sharing your screen.

---

## Folders and files

| Location | Contents |
|---|---|
| `Documents\MeetingCopilot\transcripts\` | meeting transcripts |
| `Documents\MeetingCopilot\context\` | context files, profiles and `glossary.md` |
| `Documents\MeetingCopilot\models\` | Whisper models |
| `Documents\MeetingCopilot\logs\app.log` | log (attach it when reporting a problem) |
| `%LOCALAPPDATA%\MeetingCopilot\settings.json` | settings |
| `%LOCALAPPDATA%\MeetingCopilot\usage.json` | spending record (monthly and total) |
| `%LOCALAPPDATA%\MeetingCopilot\cuda\` | GPU libraries downloaded from Settings |

**Transcript file** (`meeting_YYYY-MM-DD_HH-MM-SS.md`), a new file each time the program starts:

```markdown
# Meeting transcript — 2026-12-10 14:00

**[14:02:11] Them (English):** Could you summarize your proposal?

> _tr:_ Önerinizi özetler misiniz?

**[14:02:15] Me (English):** Sure, the project is on track for the next release.
```

Translations are added as `> _tr:_` lines. Because translation runs in parallel, a line may occasionally appear after the next sentence.

### Settings you can edit in settings.json

Edit while the program is closed; settings such as window position are rewritten on exit.

| Setting | Default | Description |
|---|---|---|
| `silence_ms` | `600` | Silence that counts as the end of a sentence. Lower means less latency but more split sentences. |
| `min_rms` | `0.004` | Audio below this level counts as silence. Increase it in noisy rooms (e.g. 0.008). |
| `max_utterance_s` | `12` | Maximum seconds before uninterrupted speech is split. |
| `answer_minutes` | `3` | Minutes of transcript sent for a suggestion. |
| `model` / `cpu_model` | `large-v3-turbo` / `small` | Whisper model (GPU / CPU). |
| `output_device` / `input_device` | empty | A specific speaker or microphone name (part of it is enough). Empty = default device. |
| `data_dir` | `Documents\MeetingCopilot` | Folder for transcripts, models and logs. |

---

## Command line

Parameters are used with `run.bat`; the shortcut starts the program without parameters.
In PowerShell prefix the command with `.\` (not needed in cmd). Parameters apply only to that run and
are not saved. For permanent changes use the buttons in the app or `settings.json`.

| Parameter | Values | What it does |
|---|---|---|
| `--help`, `-h` | — | Lists all parameters and exits. |
| `--language` | `auto`, `en`, `tr`, `de`, `fr`, `es`, `it`, `pt`, `nl`, `ru`, `ar`, `zh`, `ja`, `ko` | Fixes the spoken language. Default: the saved choice. |
| `--no-mic` | — | Starts with the microphone off (others only). Can be turned on with **Me** while running. |
| `--no-system` | — | Doesn't capture system audio (microphone only). |
| `--model` | `large-v3-turbo`, `large-v3`, `medium`, `small`, `base`, `tiny` | Whisper model. Larger models are more accurate but slower. Downloaded on first use. |
| `--device` | `auto`, `cuda`, `cpu` | Where Whisper runs. `auto`: GPU if available. |
| `--file` | file path | Plays an audio file in real time instead of live audio (for testing). WAV is read directly; mp3/m4a need ffmpeg. |
| `--speed` | number (default `1.0`) | Playback speed for `--file`, e.g. `2` plays twice as fast. |
| `--demo` | — | Shows where translation and suggestions appear without calling Claude (free). |
| `--check` | — | System check: GPU, audio devices, model, API key, folders. With `--file`, measures model speed. Opens no window. |
| `--list-devices` | — | Lists audio devices and exits. |
| `--version` | — | Shows the version and exits. |
| `--debug` | — | Writes a more detailed log. |

**Examples:**

```powershell
.\run.bat --help                         # all parameters
.\run.bat                                # normal start (system audio + microphone)
.\run.bat --language en --no-mic         # English meeting, others only
.\run.bat --demo                         # try the translation/suggestion layout without credits
.\run.bat --file sample.wav --speed 2    # test with a recording at 2× speed
.\run.bat --model medium --device cuda   # lighter model on the GPU
.\run.bat --device cpu                   # run on the CPU if the GPU has problems (uses cpu_model)
.\run.bat --check                        # installation check
.\run.bat --check --file sample.wav      # see model speed and output
.\run.bat --list-devices                 # see speaker and microphone names
.\run.bat --debug                        # detailed log for bug reports
```

Parameters can be combined. With `--device cpu`, `cpu_model` from the settings (default `small`) is used instead of `--model`.

---

## Troubleshooting

| Symptom | Solution |
|---|---|
| `CUDA devices: 0`, or the model starts on `CPU` | Update the NVIDIA driver and run `setup.bat` again (Setup.exe: ⚙ → GPU acceleration). |
| “captions run on the CPU … GPU libraries are not installed” | You have an NVIDIA card but the GPU libraries are missing; captions still work on the CPU with the smaller model. Setup.exe: ⚙ → **GPU acceleration → Download GPU libraries**, then **Restart now**. Developer setup: `.venv\Scripts\pip install -r requirements-gpu.txt`. |
| No text at all | In ⚙ → **Audio devices**, choose the speaker or headphones the meeting audio plays through. |
| **Me** is not transcribed | Make sure the **Me** button is blue. Choose the right microphone in ⚙ → **Audio devices**. If the microphone is very quiet, lower `min_rms` in `settings.json` (e.g. 0.002). |
| Others' words are also written as "Me" | Speaker audio leaks into the microphone. Use headphones or turn **Me** off. |
| Made-up sentences during silence | Increase `min_rms` (e.g. 0.008). |
| No translation | Is the translation language "No translation"? Is an API key entered? Is the speech already in the translation language? Was the spending limit reached? Check the status bar. |
| "Invalid API key" / "credit balance too low" | Check the key in ⚙ or add credits. Translation resumes once the key is saved. |
| Suggestions are generic and shallow | Add context files, choose the right profile, write a meeting note. |
| Hotkeys don't work | Another program may use the same combination. Change it in Hotkeys. |
| The window shows up in screen sharing | Turn on the ⚙ → Privacy option. Requires Windows 10 2004 or later. |

To report a problem, use ⚙ → **About → Report a bug** and paste the copied system information into the issue.
If helpful, attach `Documents\MeetingCopilot\logs\app.log` (⚙ → About → **Open log folder**); look through it first, as it may contain caption text.

---

## Privacy

- Nothing is captured until you press **Start**. Audio is processed only on this computer and is never sent anywhere.
- Only text goes to Claude: for translation, finalized sentences and the few before them; for suggestions,
  the last few minutes of the transcript, the selected context files and the glossary.
- The API key is stored in Windows Credential Manager, never in a plain file.
- No telemetry. Meeting Copilot contacts no server other than Anthropic (only when translation or suggestions
  are on) and GitHub (only when you press **Check for updates**).
- If you keep meeting transcripts, it's good practice to let participants know.

---

## Developer notes

### Tests

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

The tests need neither a model nor API calls: they use a fake model, a fake Claude client and synthetic audio.

### Architecture

```
app/
├── audio/capture.py      WASAPI loopback + microphone, file source
├── asr/segmenter.py      WebRTC VAD → interim/final sentence requests
├── asr/transcriber.py    faster-whisper worker
├── ai/translator.py      translation with Claude (context + glossary, parallel)
├── ai/assistant.py       suggested answers (streaming, 1-hour cached context)
├── ai/context.py         context files and profiles (md/txt/pdf/docx)
├── ai/claude.py          prices, cost and spending record, error classification
├── ai/keys.py            API key (Windows Credential Manager)
├── session.py            the session that ties everything together, spending limits
├── ui/overlay.py         main window (left: captions + translation, right: answer)
├── ui/settings_dialog.py settings
├── ui/hotkeys.py         global hotkeys and the Hotkeys window
├── ui/wizard.py          first-run wizard
├── ui/tray.py            tray icon
├── ui/winutil.py         hiding from screen sharing, bringing the window to front
├── ui/wheelguard.py      mouse wheel does not change menus and number boxes
├── ui/transcript_view.py live transcript: selection and copying
├── ui/answer_format.py  suggestion panel: what to say vs. notes
├── about.py              update check and system information for bug reports
├── cleanup.py            optional deletion of personal data when uninstalling
├── gpu_setup.py          downloading GPU libraries from within the app
└── paths.py              packaged/development paths
packaging/                PyInstaller spec, Inno Setup script, GitHub Actions workflow
```

### Releasing a new version

1. Add a section for the new version at the top of `CHANGELOG.md` (e.g. `## [0.5.0] - 2027-02-01`).
2. Set the same number in `app/__init__.py` (`__version__ = "0.5.0"`).
3. Commit and push, then push a tag with that number:
   ```powershell
   git tag v0.5.0
   git push origin v0.5.0
   ```
GitHub Actions checks that the tag matches `__version__`, runs the tests, builds `MeetingCopilot-Setup-0.5.0.exe`
and publishes a Release whose notes are taken from `CHANGELOG.md`. Installed copies then see the update
with **Check for updates**.

### Roadmap

1. ~~Live captions~~ ✔
2. ~~Translation~~ ✔
3. ~~Suggested answers, context files, hotkeys, spending limits~~ ✔
4. ~~Profile choice in the main window, first-run wizard, tray icon, Setup.exe~~ ✔
5. Automatic question detection, end-of-meeting summary, other AI providers (OpenAI-compatible, Gemini), code signing

---

## License

Meeting Copilot is free and open-source software, licensed under the
**[GNU General Public License v3.0](LICENSE)**. You may use, study, share and modify it; if you distribute
a modified version, it must also be released under GPL v3 with its source code.

Third-party components keep their own licenses — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

© 2026 Meeting Copilot contributors · <https://github.com/karakasmf/meeting-copilot>
