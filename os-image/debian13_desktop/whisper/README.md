# Whisper: the better offline listener in Ian's private Troll OS

**Dictate** in Ask Trollie uses Whisper (`base.en`). **Guided** keeps its small PocketSphinx vocabulary. If Whisper is missing, damaged, stopped, or the processor is too old, PocketSphinx listens instead and Trollie says so. Everything runs on this PC's processor, in memory, without a network. The microphone is on only from Dictate to Finish, at most 15 seconds. The words are a draft in the text field: they approve nothing.

| Piece | Version | Licence | Size in the image |
|---|---|---|---:|
| `/usr/libexec/hexgenie/troll-listen` | whisper.cpp 1.9.6, commit `96ec4d98`, plus `troll-listen.cpp` | MIT | 2,666,408 bytes |
| `/usr/share/hexgenie/models/whisper-base.en/ggml-base.en.bin` | ggerganov/whisper.cpp `5359861c` | MIT | 147,964,211 bytes |
| `/usr/share/doc/troll-listen/copyright` | the same source | MIT | 1,078 bytes |

About 151 MB in all, on an owner or proof disk only. The hashes are under `whisper_linux` in `pins.yaml`. No compiler, new Debian package, service or setting is added. The program needs AVX2, FMA, F16C and BMI2 (PCs from about 2013).

## Build the program

Debian 13 has no whisper.cpp package and the release has no Linux files, so it is compiled from the pinned source with the pinned Debian 13 compiler. This needs no virtual PC and no sudo; run it in WSL as the normal user.

~~~bash
export HX_WHISPER_SOURCE=/mnt/d/…/whisper.cpp-96ec4d9823e9d0211944172da35f9f29134af990.tar.gz
python3 -B os-image/debian13_desktop/whisper/build.py /mnt/d/private/whisper
cp /mnt/d/models/whisper-base.en/ggml-base.en.bin /mnt/d/private/whisper/
~~~

It ends with an error unless the program has the SHA-256 in `pins.yaml`.

## Build the image

Set `HX_WHISPER_DIR=/mnt/d/private/whisper` next to the settings in [PRIVATE_RERANKER.md](../real_os/PRIVATE_RERANKER.md). No image takes it before Ian approved exactly this model file for that kind of image: a file `decisions/OWNER_<date>_private_whisper.md`, written by Ian and committed, with this sentence alone on a line (`owner`, `proof` or `owner, proof`):

~~~text
I approve the model file with SHA-256 a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002 for these private images: owner, proof.
~~~

The ordinary image refuses it always. Without `HX_WHISPER_DIR` an owner image listens with the approved small.en pack. `real_os/build.py` checks the three files, `builder.sh` runs `install_whisper.py` in the new system, and that checks them again where they landed. The core checks owner, rights and SHA-256 once more before first use.

## Prove it

In the proof virtual PC, as root, once the desktop is up:

~~~bash
/usr/libexec/hexgenie/test/troll-voice-proof.py
~~~

It runs under the core's own account and AppArmor profile, then through the core's socket. One line `HX_VOICE:{…}`, exit 0 only when every part is true. `troll-voice-proof.py core` runs the listening part anywhere the files are installed.

## Measured on 28 December 2026

24 sentences, 144 recordings, Ryzen 7 5800 in WSL, 4 threads, while other builds kept the PC busy. Word errors, lower is better. **Synthetic voices are not proof for Ian's voice, room or microphone.**

| Recordings | PocketSphinx | Whisper |
|---|---:|---:|
| Windows voice David | 5.0% | 0.0% |
| Windows voice Zira | 5.8% | 0.0% |
| David with noise (10 dB) | 48.8% | 1.7% |
| Zira with noise (10 dB) | 69.8% | 0.8% |
| eSpeak NG, US | 87.6% | 7.4% |
| eSpeak NG, UK | 93.4% | 5.0% |
| **All** | **51.7%** | **2.5%** |
| Middle / longest answer | 2.7 s / 21.6 s | 1.2 s / 7.4 s |
| Most memory | 192 MiB | 277 MiB |

The files were read into memory before each timed answer. The first answer after a start also reads the 148 MB model from the disk.

Guided, on the 8 of those sentences it knows (48 recordings): PocketSphinx was right 28 times, declined 20 and was never wrong. Whisper was right 34 times and wrong 14. A wrong number is worse than "try again", so Guided stays as it is. Eight of the 28 are eSpeak recordings it recognises by an exact match with the stock voice.

## When nobody speaks

Whisper invents words from silence ("you", "Thank you for watching"). `scaffold/voice/whisper_local.py` stops that in three places: steady sound never reaches it, known invented lines are refused, and unsure, repeated or impossibly fast text is refused. All 12 test sounds without speech gave no draft. A person who really says only "Thank you" is told that nothing was heard.
