# Meeting Copilot — Third-party notices

Meeting Copilot itself is free software, licensed under the **GNU General Public License v3.0**
(see `LICENSE`). © 2026 Meeting Copilot contributors.

Meeting Copilot uses the following open-source components. Their licenses apply to those components.

| Component | License | Notes |
|---|---|---|
| Qt for Python (PySide6) / Qt 6 | LGPL v3 | Qt libraries are shipped as separate, replaceable files in the program folder. Source: https://code.qt.io |
| faster-whisper | MIT | https://github.com/SYSTRAN/faster-whisper |
| CTranslate2 | MIT | https://github.com/OpenNMT/CTranslate2 |
| OpenAI Whisper models (large-v3-turbo, small) | MIT | Downloaded on first run from Hugging Face |
| WebRTC VAD (webrtcvad-wheels) | MIT / BSD-3 | |
| PyAudioWPatch / PortAudio | MIT | |
| NumPy, SciPy | BSD-3 | |
| Anthropic Python SDK | MIT | Use of the Claude API is subject to Anthropic's terms |
| keyring, platformdirs, pynput (LGPL v3), pypdf (BSD-3), python-docx (MIT), PyAV (BSD-3) | see each project | |

**NVIDIA cuBLAS / cuDNN** are not included in the installer. If you enable GPU acceleration in
Settings, they are downloaded from NVIDIA's official packages on PyPI and are subject to the
NVIDIA Software License Agreement.

**Your data:** When you uninstall, Meeting Copilot asks which personal data should also be deleted
(transcripts, context files, downloaded models, GPU libraries, settings and logs, the stored API key).
Nothing is deleted unless you select it. The data lives in Documents\MeetingCopilot and
%LOCALAPPDATA%\MeetingCopilot.
