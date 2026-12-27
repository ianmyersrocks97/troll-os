"""Check track choice through a real faster-whisper front end without a model or user audio."""
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys


MANIFEST = "d0119c630a8a9a5ebbc7f02385f2236e515b5164e0f177d492805f3fa5c20d34"
FFMPEG = "05f4251bce9293c2ab492cb17ca7724a0ffd0d06c881ba2ee83b82a89c2fc740"
SOURCES = {"audio.py": "60a1d8638f718cbf6d245aed3e5a5aa61c1f822a0b0fe9b48a7c928d47c23909",
           "feature_extractor.py": "e403966dbc592a53695eea2aea24fa60bab50ef6755e0076b311f907be7a397c"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def files(location):
    require(location.resolve() == location and location.is_dir() and location.drive.upper() == "D:",
            "Use the local audit fixture folder")
    manifest = location / "manifest.json"
    require(manifest.resolve() == manifest and digest(manifest) == MANIFEST, "Unknown test set")
    fixtures = json.loads(manifest.read_bytes())["fixtures"]
    require(len(fixtures) == 8, "Expected four paired MP4 and MOV fixtures")
    for name, sha in fixtures.items():
        file = location / name
        require(file.resolve() == file and file.parent == location and digest(file) == sha,
                "Wrong input or indirect file")
    return [location / key for key in sorted(fixtures)]


def check(file, ffmpeg, decode_audio, extract, np):
    def measure(data, hz):
        audio = decode_audio(data, sampling_rate=16_000)
        require(audio.ndim == 1 and 31_800 <= audio.size <= 33_280 and np.isfinite(audio).all(),
                "Duration, channel count or sample error")
        window = audio[4000:28000].astype(np.float64)
        power = np.abs(np.fft.rfft(window * np.hanning(len(window))))
        peak = int(np.argmax(power))
        bins = {tone: round(tone * len(window) / 16_000) for tone in (440, 880)}
        require(peak == bins[hz] and power[peak] > 100 * max(1e-5, power[bins[1320 - hz]]),
                "Wrong isolated audio track")
        tensor = extract(audio)
        require(tensor.ndim == 2 and tensor.shape[0] == 80 and 198 <= tensor.shape[1] <= 210
                and np.isfinite(tensor).all(), "Feature extraction failed")
        return {"peak_hz": hz, "samples": int(audio.size), "mel_shape": list(tensor.shape),
                "dominant_band": int(tensor[:, 25:-25].mean(axis=1).argmax())}

    direct = measure(str(file), 440)
    # Select by the zero-based audio index. No transcript, private media or model involved.
    isolated = {}
    for index, hz in enumerate((440, 880)):
        cmd = [str(ffmpeg), "-nostdin", "-v", "error", "-xerror", "-threads", "1",
               "-protocol_whitelist", "file", "-i", str(file), "-map", f"0:a:{index}",
               "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
               "-map_metadata", "-1", "-f", "wav", "pipe:1"]
        wav = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True)
        require(wav.stdout.startswith(b"RIFF") and len(wav.stdout) < 70000, "Bad test conversion")
        isolated[str(index)] = measure(io.BytesIO(wav.stdout), hz)
    require(direct["dominant_band"] == isolated["0"]["dominant_band"]
            and direct["dominant_band"] != isolated["1"]["dominant_band"], "Indistinct features")
    return {"fixture": file.name, "direct": direct, "explicit": isolated}


def main():
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv) == 2,
            "Use Python 3.11 -IB and the absolute fixture directory on this workstation")
    fixture_dir = Path(sys.argv[1])
    tests = files(fixture_dir)
    ffmpeg = (Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WinGet/Packages" /
              "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin/ffmpeg.exe")
    require(digest(ffmpeg) == FFMPEG, "Requalify FFmpeg")
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1",
                      CUDA_VISIBLE_DEVICES="-1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                      MKL_NUM_THREADS="1")

    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.bind"):
            raise RuntimeError("Unexpected Python network operation")

    sys.addaudithook(offline)
    from importlib import metadata
    package = metadata.distribution("faster-whisper")
    require(package.version == "1.2.1" and metadata.version("av") == "18.1.0", "Recheck package versions")
    for name, sha in SOURCES.items():
        require(digest(Path(package.locate_file("faster_whisper/" + name))) == sha, "Recheck decoder code")
    import numpy as np
    from faster_whisper.audio import decode_audio
    from faster_whisper.feature_extractor import FeatureExtractor

    extractor = FeatureExtractor(feature_size=80)
    results = [check(path, ffmpeg, decode_audio, extractor, np) for path in tests]
    require(files(fixture_dir) == tests and digest(ffmpeg) == FFMPEG, "Test files changed")
    print(json.dumps({"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                      "scope": "Windows CPU synthetic calibration only. No model, speech, GPU inference or audio devices.",
                      "faster_whisper": package.version, "pyav": metadata.version("av"),
                      "numpy": np.__version__, "manifest_sha256": MANIFEST, "ffmpeg_sha256": FFMPEG,
                      "decoder_sources": SOURCES, "script_sha256": digest(Path(__file__)),
                      "runs": len(results) * 3, "results": results}, indent=2))


if __name__ == "__main__":
    main()
