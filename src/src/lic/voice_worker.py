"""Speech-to-text worker (faster-whisper). Runs inside the speech engine's venv, not the app's Python.

argv: models_dir model_size ui_lang(pl|en)
stdin:  one JSON request per line: {"path": "/tmp/x.wav"}
stdout: {"ready": true} once, then {"ok": true, "text": "...", "lang": "pl"} per request
"""
import json
import sys
import wave


def load_audio(path):
    import numpy as np
    with wave.open(path, "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def main():
    models_dir, size, ui = sys.argv[1], sys.argv[2], sys.argv[3]
    from faster_whisper import WhisperModel
    model = WhisperModel(size, device="cpu", compute_type="int8", download_root=models_dir)
    print(json.dumps({"ready": True}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            audio = load_audio(req["path"])
            # Only Polish or English: pick whichever of the two the audio sounds more like.
            lang = ui
            try:
                _l, _p, probs = model.detect_language(audio)
                p = dict(probs)
                other = "en" if ui == "pl" else "pl"
                # the UI language wins unless the other one is clearly more likely
                lang = other if p.get(other, 0) > 2 * p.get(ui, 0) else ui
            except Exception:  # noqa: older faster-whisper
                pass
            segs, _info = model.transcribe(audio, language=lang, beam_size=5, vad_filter=True,
                                           condition_on_previous_text=False, temperature=0.0)
            text = " ".join(s.text.strip() for s in segs).strip()
            print(json.dumps({"ok": True, "text": text, "lang": lang}), flush=True)
        except Exception as e:  # noqa
            print(json.dumps({"ok": False, "error": str(e)}), flush=True)


if __name__ == "__main__":
    main()
