"""Başlatıcı:  python -m app [seçenekler]

Örnekler:
    python -m app                      # canlı altyazı (sistem sesi + mikrofon)
    python -m app --no-mic             # sadece karşı taraf
    python -m app --file ornek.wav     # bir ses dosyasıyla test
    python -m app --check              # GPU, ses aygıtları ve model kontrolü
    python -m app --list-devices
"""

from __future__ import annotations

import argparse
import getpass
import logging
import platform
import sys
import time
from pathlib import Path

from . import __version__
from .cuda_setup import add_nvidia_dll_dirs
from .config import Settings


def setup_logging(settings: Settings, debug: bool) -> Path:
    log_dir = Path(settings.data_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"
    handlers: list[logging.Handler] = [logging.FileHandler(log_file, encoding="utf-8")]
    if sys.stdout is not None:  # kısayoldan (pythonw) açılınca konsol yoktur
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    logging.info("Meeting Copilot %s starting (Python %s, %s)", __version__,
                 sys.version.split()[0], "installed" if getattr(sys, "frozen", False) else "from source")
    return log_file


def run_check(settings: Settings, file: str | None) -> int:
    print(f"Meeting Copilot {__version__} — system check\n")
    print(f"Python      : {sys.version.split()[0]} ({platform.system()} {platform.release()})")
    dirs = add_nvidia_dll_dirs()
    print(f"NVIDIA DLL  : {len(dirs)} folders added")
    try:
        import ctranslate2
        n = ctranslate2.get_cuda_device_count()
        print(f"CUDA devices: {n}  (ctranslate2 {ctranslate2.__version__})")
    except Exception as exc:
        print(f"CUDA devices: could not check — {exc}")
    try:
        from .audio.capture import list_devices
        devs = list_devices()
        print("\nSystem audio (loopback) devices:")
        for d in devs["system"]:
            print("   -", d)
        print("Microphones:")
        for d in devs["mic"]:
            print("   -", d)
    except Exception as exc:
        print(f"\nCould not list audio devices: {exc}")

    from .ai.keys import get_api_key, mask
    key = get_api_key()
    print(f"\nClaude key  : {mask(key) if key else 'not set (add it in the app: ⚙ Settings)'}")
    print(f"Data folder : {settings.data_dir}")
    print(f"Context     : {settings.context_dir}")

    print("\nLoading model (downloaded on first run)…")
    from .asr.transcriber import WhisperASR
    settings.ensure_dirs()
    t0 = time.monotonic()
    asr = WhisperASR(settings.model, settings.cpu_model, settings.device, str(settings.models_dir),
                     status=lambda s: print("  ", s))
    print(f"Model ready : {asr.model_name} · {asr.device.upper()}  ({time.monotonic() - t0:.1f} s)")
    for note in asr.notes:
        print("  note:", note)

    if file:
        from .audio.capture import load_audio_file
        audio = load_audio_file(file)
        t0 = time.monotonic()
        res = asr.transcribe(audio, language=None if settings.language == "auto" else settings.language,
                             beam_size=settings.beam_size_final, initial_prompt=None)
        text, lang = res[0], res[1]
        dt = time.monotonic() - t0
        print(f"\nFile        : {file} ({len(audio) / 16000:.1f} s audio, {dt:.2f} s processing, "
              f"{len(audio) / 16000 / max(dt, 1e-6):.0f}x real time, language={lang})")
        print("Text        :", text[:600])
    print("\nCheck complete.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="meeting-copilot", description="Live captions for online meetings")
    ap.add_argument("--file", help="Play this audio file in real time instead of live audio (testing)")
    ap.add_argument("--speed", type=float, default=1.0, help="Playback speed for --file (default 1.0)")
    ap.add_argument("--model", help="Whisper model (e.g. large-v3-turbo, medium, small)")
    ap.add_argument("--device", choices=["auto", "cuda", "cpu"], help="Where Whisper runs (default auto: GPU if available)")
    ap.add_argument("--language", help="auto | en | tr | de ...")
    ap.add_argument("--no-mic", action="store_true", help="Do not capture the microphone")
    ap.add_argument("--no-system", action="store_true", help="Do not capture system audio")
    ap.add_argument("--list-devices", action="store_true", help="List audio devices (speakers and microphones) and exit")
    ap.add_argument("--check", action="store_true", help="System check (GPU, audio, model)")
    ap.add_argument("--demo", action="store_true",
                    help="Show where translation and suggestions appear without calling Claude (free)")
    ap.add_argument("--debug", action="store_true", help="Write a more detailed log")
    ap.add_argument("--version", action="version", version=f"Meeting Copilot {__version__}")
    ap.add_argument("--uninstall-dialog", action="store_true", help=argparse.SUPPRESS)  # kaldırıcı kullanır
    args = ap.parse_args(argv)

    if args.uninstall_dialog:
        # Günlük dosyası açılmadan önce: açık app.log silinmek istenebilir.
        from .ui.uninstall_dialog import run_uninstall_dialog
        return run_uninstall_dialog()

    settings = Settings.load()
    if args.model:
        settings.apply_override("model", args.model)
    if args.device:
        settings.apply_override("device", args.device)
    if args.language:
        settings.apply_override("language", args.language)
    if args.no_mic:
        settings.apply_override("capture_mic", False)
    if args.no_system:
        settings.apply_override("capture_system", False)

    log_file = setup_logging(settings, args.debug)
    for noisy in ("faster_whisper", "httpx", "httpx2", "huggingface_hub", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if args.list_devices:
        from .audio.capture import list_devices
        for kind, names in list_devices().items():
            print(kind)
            for n in names:
                print("  -", n)
        return 0
    if args.check:
        return run_check(settings, args.file)

    add_nvidia_dll_dirs()

    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .session import Session
    from .ui.overlay import Overlay

    app = QApplication(sys.argv)
    app.setApplicationName("Meeting Copilot")
    # Ana pencere "araç penceresi" olduğu için Qt onu açık pencere saymaz; bir iletişim kutusu
    # (Hotkeys, Settings) kapanınca programı kapatmasın. Program yalnızca ✕ ile kapanır.
    app.setQuitOnLastWindowClosed(False)
    # Menüler ve sayı kutuları fare tekerleğiyle değişmesin; yalnızca tıklayarak değiştirilsin.
    from .ui.wheelguard import install as install_wheel_guard
    install_wheel_guard(app)
    from .paths import resource_path
    icon_path = resource_path("assets", "icon.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Tek kopya: program zaten açıksa onu öne getir ve çık
    server_name = f"MeetingCopilot-{getpass.getuser()}"
    probe = QLocalSocket()
    probe.connectToServer(server_name)
    if probe.waitForConnected(300):
        probe.write(b"show")
        probe.flush()
        probe.waitForBytesWritten(300)
        logging.info("Program zaten açık; mevcut pencere öne getirildi.")
        return 0
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.listen(server_name)

    try:
        return _run_gui(app, server, settings, args, log_file, Session, Overlay)
    except Exception as exc:
        logging.exception("Program başlatılamadı")
        QMessageBox.critical(None, "Meeting Copilot",
                             f"Meeting Copilot could not start:\n\n{exc}\n\nDetails: {log_file}")
        return 1


def _run_gui(app, server, settings, args, log_file, Session, Overlay) -> int:

    holder: dict = {}

    def on_event(ev):
        holder["ui"].bridge.event.emit(ev)

    def on_status(text):
        logging.info("Status: %s", text)
        if "ui" in holder:
            holder["ui"].bridge.status.emit(text)

    if args.demo:
        settings.apply_override("demo_mode", True)
        if settings.translate_to == "off":
            from .languages import fallback_target
            settings.apply_override("translate_to", fallback_target())
    session = Session(settings, on_event, on_status, file_source=args.file, file_speed=args.speed)
    if not session.sources:
        from PySide6.QtWidgets import QMessageBox
        msg = ("Nothing to capture: both system audio and microphone are turned off.\n\n"
               "Remove --no-mic/--no-system, or set \"capture_system\": true in settings.json.")
        logging.error(msg)
        QMessageBox.warning(None, "Meeting Copilot", msg)
        return 1
    ui = Overlay(settings, session)
    holder["ui"] = ui

    from PySide6.QtCore import QProcess, QTimer

    from .paths import restart_command
    from .ui.winutil import bring_to_front

    def on_second_instance():
        conn = server.nextPendingConnection()
        if conn:
            conn.close()
        bring_to_front(ui)

    server.newConnection.connect(on_second_instance)
    ui.show()
    session.prepare()                       # model arka planda yüklenir; ses Start'a basınca dinlenir
    if settings.start_on_launch or args.file:
        ui.set_listening(True)
    logging.info("Log: %s", log_file)
    if not settings.first_run_done:
        QTimer.singleShot(600, ui.open_wizard)
    rc = app.exec()
    server.close()
    if app.property("restart_requested"):
        program, prog_args = restart_command()
        logging.info("Yeniden başlatılıyor: %s %s", program, prog_args)
        QProcess.startDetached(program, prog_args)
    return rc


if __name__ == "__main__":
    sys.exit(main())
