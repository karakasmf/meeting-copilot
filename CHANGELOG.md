# Changelog

All notable changes to Meeting Copilot are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-18

First public release.

### Captions
- Live captions of the meeting audio (Zoom, Teams, Meet, the browser, any app) and, optionally, your own
  microphone. Speech recognition runs on your computer with Whisper, on the graphics card or the CPU, so your
  audio never leaves the machine.
- Captions start only when you press **Start**; **Stop** ends listening. Each meeting is saved as a transcript.
- The transcript pauses while you read or select in it, and follows the newest lines again when you click
  anywhere else or press **↓ Latest**.
- Select any text to copy it, or right-click a sentence to copy it, copy it with its translation, copy the
  whole transcript or ask for a reply suggestion about it.

### Translation
- Optional sentence-by-sentence translation with Claude into 13 languages, switched on and off with one
  button, with a glossary for your own terms.
- **Translation quality:** Fast or Balanced.

### Suggested answers
- Press **Suggest** (or the hotkey) when someone asks you a question: Claude reads the last minutes of the
  conversation and your context files and drafts a reply in the first person that you can say as it is.
  Notes and advice, if any, are shown dimmed so they are not read out by mistake.
- Type your own request, or right-click any sentence for a suggestion about it.
- Context files and profiles (for example a CV, project notes or documents) to ground the answers.
- Choice of Claude model and **Suggestion quality** (Fast or Balanced). When the meeting language is set,
  answers are written in that language.

### Everything else
- Your own Claude API key, stored in Windows Credential Manager. Spending tracking with monthly and
  per-meeting limits.
- Global hotkeys that can be changed, hiding the window from screen sharing, tray icon and a first-run wizard.
- Setup.exe installer without administrator rights, update check, GPU libraries downloaded from Settings,
  and an uninstaller that asks which personal data to delete.
- About section with version, bug reporting (without personal data), log folder, licenses and privacy summary.
- Licensed under the GNU General Public License v3.0.

[1.0.0]: https://github.com/karakasmf/meeting-copilot/releases/tag/v1.0.0
