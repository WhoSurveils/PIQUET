#!/usr/bin/env python3
"""The speech engine for the Shows page on Windows and macOS: the System page's Install button runs this, or run
    python3 deploy/install-whisper.py
Windows: ffmpeg with winget, then whisper.cpp's own Windows build (whisper-cli.exe and the DLLs it needs) into
models/. macOS: whisper-cpp and ffmpeg with Homebrew. Both: the base English model into models/. Each download is
checked against its known checksum. models/ is ignored by git, so updates leave it alone. Linux builds whisper.cpp
from source with deploy/install-whisper.sh instead."""
import glob, hashlib, io, os, shutil, subprocess, sys, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(ROOT, "models")
TAG = "v1.7.6"
WIN_ZIP = f"https://github.com/ggml-org/whisper.cpp/releases/download/{TAG}/whisper-bin-x64.zip"
WIN_ZIP_SHA256 = "0d2eca299c248f965bd0341bcb219db4b433c7f0c0ce2200d4df85765e8156a9"
WIN_FILES = ("whisper-cli.exe", "whisper.dll", "ggml.dll", "ggml-base.dll", "ggml-cpu.dll")
MODEL = "ggml-base.en.bin"
MODEL_URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{MODEL}"
MODEL_SHA1 = "137c40403d78fd54d454da0f9bd998f78703390c"
UA = {"User-Agent": "Piquet speech engine setup"}


def get(url):
    print(f"Downloading {url}", flush=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as r:
        return r.read()


def run(cmd):
    print("$ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd).returncode


def win_ffmpeg():
    """ffmpeg.exe on PATH, in models/, or where winget put it (PATH only gains winget's folder in a new session)."""
    la = os.environ.get("LOCALAPPDATA") or ""
    got = [shutil.which("ffmpeg"), os.path.join(DEST, "ffmpeg.exe"), os.path.join(la, "Microsoft", "WinGet", "Links", "ffmpeg.exe")]
    got += sorted(glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", "ffmpeg.exe")))
    return next((g for g in got if g and os.path.exists(g)), None)


def windows():
    if not win_ffmpeg():
        if not shutil.which("winget"):
            sys.exit("winget is not here: install ffmpeg from https://www.gyan.dev/ffmpeg/builds/ and put ffmpeg.exe in " + DEST)
        rc = run(["winget", "install", "-e", "--id", "Gyan.FFmpeg", "--accept-source-agreements", "--accept-package-agreements"])
        if not win_ffmpeg():
            sys.exit(f"winget could not install ffmpeg (exit {rc}).")
    if all(os.path.exists(os.path.join(DEST, f)) for f in WIN_FILES):
        print("whisper.cpp is already in models.")
        return
    blob = get(WIN_ZIP)
    if hashlib.sha256(blob).hexdigest() != WIN_ZIP_SHA256:
        sys.exit("The whisper.cpp download is not the file this script expects, so nothing was installed.")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for f in WIN_FILES:
            with z.open(f"Release/{f}") as src, open(os.path.join(DEST, f), "wb") as out:
                shutil.copyfileobj(src, out)
    print(f"whisper.cpp {TAG} put in {DEST}")


def mac():
    brew = shutil.which("brew") or next((p for p in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew") if os.path.exists(p)), None)
    if not brew:
        sys.exit("Homebrew is not here. Install it from https://brew.sh, then press Install again.")
    if run([brew, "install", "whisper-cpp", "ffmpeg"]):
        sys.exit("Homebrew could not install whisper-cpp and ffmpeg.")


def model():
    path = os.path.join(DEST, MODEL)
    if os.path.exists(path):
        with open(path, "rb") as f:
            if hashlib.sha1(f.read()).hexdigest() == MODEL_SHA1:
                print("The model is already in models.")
                return
    blob = get(MODEL_URL)
    if hashlib.sha1(blob).hexdigest() != MODEL_SHA1:
        sys.exit("The model download is not the file this script expects, so it was not kept.")
    with open(path + ".part", "wb") as f:
        f.write(blob)
    os.replace(path + ".part", path)
    print(f"Model {MODEL} put in {DEST}")


def main():
    os.makedirs(DEST, exist_ok=True)
    if os.name == "nt":
        windows()
    elif sys.platform == "darwin":
        mac()
    else:
        sys.exit("On Linux run: sudo bash deploy/install-whisper.sh")
    model()
    print("The speech engine is ready.")


if __name__ == "__main__":
    main()
