"""Voice input for quick add: record from the microphone (arecord), stop on silence,
transcribe offline with faster-whisper (Polish or English).

The speech engine is not part of the .deb (it is ~0.5 GB with the model): it is installed on
first use into ~/.local/share/linux-icloud-calendar/speech, after the user agrees. If Linux Español
Learning from the same series already has a faster-whisper engine, that one is reused.
"""
from __future__ import annotations

import array
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal

XDG_DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
HOME = XDG_DATA / "linux-icloud-calendar" / "speech"
VENV = HOME / "venv"
MODELS = HOME / "models"
ESPANOL = XDG_DATA / "linux-espanol-learning"
WHISPER_VERSION = "1.2.1"
MODEL_SIZE = "small"            # multilingual, good Polish; ~470 MB, about 1-2 s per phrase on a 4+ core CPU
WORKER = Path(__file__).with_name("voice_worker.py")

RATE = 16000
MAX_SECONDS = 12
SILENCE_END = 1.3               # seconds of silence after speech that end the recording
NO_SPEECH_GIVE_UP = 6.0


def _has_fw(venv: Path) -> bool:
    py = venv / "bin" / "python"
    return py.exists() and any((venv / "lib").glob("python*/site-packages/faster_whisper"))


def engine():
    """(python, models_dir) of a usable engine, or None."""
    if _has_fw(VENV):
        models = MODELS
        shared = ESPANOL / "whisper"
        if not (MODELS / f"models--Systran--faster-whisper-{MODEL_SIZE}").exists() and \
                (shared / f"models--Systran--faster-whisper-{MODEL_SIZE}").exists():
            models = shared
        return str(VENV / "bin" / "python"), str(models)
    ev = ESPANOL / "engine"
    if _has_fw(ev):
        shared = ESPANOL / "whisper"
        models = shared if (shared / f"models--Systran--faster-whisper-{MODEL_SIZE}").exists() else MODELS
        return str(ev / "bin" / "python"), str(models)
    return None


def recorder_available() -> bool:
    return shutil.which("arecord") is not None


class VoiceInput(QObject):
    """state: 'idle' | 'installing' | 'loading' | 'listening' | 'recognizing'"""
    stateChanged = pyqtSignal(str)
    level = pyqtSignal(float)          # 0..1 while listening
    recognized = pyqtSignal(str, str)  # text, lang
    failed = pyqtSignal(str)
    installLog = pyqtSignal(str)
    _installDone = pyqtSignal(bool, str)

    def __init__(self, ui_lang="pl", parent=None):
        super().__init__(parent)
        self.ui_lang = ui_lang
        self.state = "idle"
        self.worker = None
        self.worker_buf = b""
        self.rec = None
        self.pcm = bytearray()
        self.heard = False
        self.silent_for = 0.0
        self.wav = None
        self.pending = None
        self._installDone.connect(self._installed)

    def _set(self, s):
        self.state = s
        self.stateChanged.emit(s)

    # ----------------------------------------------------------- engine install
    def install(self):
        self._set("installing")

        def run():
            try:
                HOME.mkdir(parents=True, exist_ok=True)
                if not (VENV / "bin" / "python").exists():
                    self.installLog.emit("python3 -m venv")
                    subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                pip = [str(VENV / "bin" / "python"), "-m", "pip", "install", "--disable-pip-version-check",
                       "--progress-bar", "off", f"faster-whisper=={WHISPER_VERSION}"]
                p = subprocess.Popen(pip, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for line in p.stdout:
                    line = line.strip()
                    if line.startswith(("Collecting", "Downloading", "Installing", "Successfully")):
                        self.installLog.emit(line[:120])
                if p.wait() != 0:
                    raise RuntimeError(f"pip exited with {p.returncode}")
                self._installDone.emit(True, "")
            except Exception as e:  # noqa
                self._installDone.emit(False, str(e))
        threading.Thread(target=run, daemon=True).start()

    def _installed(self, ok, msg):
        if not ok:
            self._set("idle")
            self.failed.emit(msg)
            return
        self.start()

    # ----------------------------------------------------------- worker
    def _ensure_worker(self):
        if self.worker and self.worker.state() != QProcess.ProcessState.NotRunning:
            return True
        eng = engine()
        if not eng:
            return False
        py, models = eng
        Path(models).mkdir(parents=True, exist_ok=True)
        self.worker = QProcess(self)
        self.worker.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.worker.readyReadStandardOutput.connect(self._worker_out)
        self.worker.finished.connect(self._worker_died)
        self.worker_ready = False
        self.worker.start(py, ["-I", str(WORKER), models, MODEL_SIZE, self.ui_lang])
        return True

    def _worker_died(self, *_):
        err = bytes(self.worker.readAllStandardError()).decode(errors="replace").strip().splitlines()
        if self.state in ("loading", "recognizing"):
            self._set("idle")
            self.failed.emit(err[-1] if err else "speech engine stopped")

    def _worker_out(self):
        self.worker_buf += bytes(self.worker.readAllStandardOutput())
        while b"\n" in self.worker_buf:
            line, self.worker_buf = self.worker_buf.split(b"\n", 1)
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("ready"):
                self.worker_ready = True
                if self.pending:
                    self._send(self.pending)
                elif self.state == "loading":
                    self._listen()
            elif "ok" in msg:
                self._cleanup_wav()
                self._set("idle")
                if msg["ok"] and msg.get("text"):
                    self.recognized.emit(msg["text"], msg.get("lang", self.ui_lang))
                elif msg["ok"]:
                    self.failed.emit("")
                else:
                    self.failed.emit(msg.get("error", ""))

    def _send(self, path):
        self.pending = None
        self.worker.write((json.dumps({"path": path}) + "\n").encode())

    # ----------------------------------------------------------- public
    def needs_install(self):
        return engine() is None

    def start(self):
        """Start listening (the engine must be installed)."""
        if self.state not in ("idle", "installing"):
            return
        if not self._ensure_worker():
            self._set("idle")
            self.failed.emit("no engine")
            return
        # Start recording right away; the model loads while the user speaks.
        self._listen()
        if not self.worker_ready:
            pass

    def stop(self):
        """Stop listening early (button pressed again) and recognize what was said."""
        if self.state == "listening":
            self._finish_recording()

    def cancel(self):
        if self.rec:
            self.rec.kill()
        self.pending = None
        self._set("idle")

    def shutdown(self):
        for p in (self.rec, self.worker):
            if p and p.state() != QProcess.ProcessState.NotRunning:
                p.kill()
                p.waitForFinished(500)

    # ----------------------------------------------------------- recording
    def _listen(self):
        self.pcm = bytearray()
        self.heard = False
        self.silent_for = 0.0
        self.noise = None
        self.rec = QProcess(self)
        self.rec.readyReadStandardOutput.connect(self._rec_data)
        self.rec.errorOccurred.connect(lambda *_: self._rec_error())
        self.rec.start("arecord", ["-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"])
        self._set("listening")

    def _rec_error(self):
        if self.state == "listening":
            self._set("idle")
            self.failed.emit("microphone")

    def _rec_data(self):
        chunk = bytes(self.rec.readAllStandardOutput())
        if self.state != "listening":
            return
        self.pcm += chunk
        a = array.array("h", chunk[: len(chunk) // 2 * 2])
        if not a:
            return
        rms = (sum(x * x for x in a[::4]) / max(1, len(a[::4]))) ** 0.5
        if self.noise is None:
            self.noise = rms
        self.noise = min(self.noise * 1.002 + 1, rms) if not self.heard else self.noise
        thr = max(500.0, self.noise * 3)
        self.level.emit(min(1.0, rms / 6000))
        secs = len(a) / RATE
        if rms > thr:
            self.heard = True
            self.silent_for = 0.0
        elif self.heard:
            self.silent_for += secs
        total = len(self.pcm) / 2 / RATE
        if (self.heard and self.silent_for >= SILENCE_END) or total >= MAX_SECONDS:
            self._finish_recording()
        elif not self.heard and total >= NO_SPEECH_GIVE_UP:
            self.rec.kill()
            self._set("idle")
            self.failed.emit("")

    def _finish_recording(self):
        if self.rec:
            self.rec.readyReadStandardOutput.disconnect()
            self.rec.kill()
        if not self.heard:
            self._set("idle")
            self.failed.emit("")
            return
        fd, path = tempfile.mkstemp(prefix="lic-voice-", suffix=".wav")
        os.close(fd)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(bytes(self.pcm))
        self.wav = path
        self._set("recognizing")
        if self.worker_ready:
            self._send(path)
        else:
            self.pending = path

    def _cleanup_wav(self):
        if self.wav:
            try:
                os.unlink(self.wav)
            except OSError:
                pass
            self.wav = None
