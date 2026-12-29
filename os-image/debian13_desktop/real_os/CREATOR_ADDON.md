# Creator tools on the real PC: what works, and the add-on that is designed but not built

Checked on 28 December 2026 from the official release pages (GitHub, PyPI, Hugging Face metadata). Nothing here was
downloaded or installed, except llama.cpp, which is in the image.

| Tool | On Troll OS now | What is missing |
| --- | --- | --- |
| Chat | Works through troll-models.service | A model, which the owner adds |
| Comparing and sorting texts | The service answers `embed` and `rerank`. No Trollie tool uses them yet. The private reranker is unchanged | A model, which the owner adds |
| Read text in a picture | Works (Tesseract, processor) | Nothing |
| Ask about a picture | Blocked | Joining a model to its mmproj file in the model service, and a proof of it |
| Pictures | Blocked | stable-diffusion.cpp and a model file |
| Read aloud with Kokoro | Blocked | Kokoro ONNX, a voice file, espeak-ng in the product image |
| Video, music | Blocked | PyTorch add-on and model files |
| 3D from a photo | Blocked | PyTorch add-on, and weights that are not a pickle |

## Smallest next step: pictures without PyTorch

stable-diffusion.cpp is made by the same family of projects as llama.cpp and runs on Vulkan, so it can sit beside
llama-server under the same service, with the same rules for the card.

| Piece | Exact pin | Size | SHA-256 | Licence |
| --- | --- | --- | --- | --- |
| stable-diffusion.cpp `master-1352-400a530`, `sd-master-400a530-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip` | github.com/leejet/stable-diffusion.cpp | 40,653,433 | 62a5d3f3913ec80cda499c2d2bd52e6d2e49eff6aa021dfbb2a5aa2bb8193d61 | MIT |
| SDXL base 1.0, `sd_xl_base_1.0.safetensors` | stabilityai/stable-diffusion-xl-base-1.0 @ 462165984030d82259a11f4367a4eed129e94a7b | 6,938,078,334 | 31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b | OpenRAIL++-M, read before adopting |

It is built on Ubuntu 24.04. Whether it starts on Debian 13 is NOT_RUN.

## Speech with Kokoro

ONNX Runtime is already in the image (`python3-onnxruntime`), so this needs no PyTorch.

| Piece | Exact pin | Size | SHA-256 | Licence |
| --- | --- | --- | --- | --- |
| `onnx/model.onnx` | onnx-community/Kokoro-82M-v1.0-ONNX @ 1939ad2a8e416c0acfeecc08a694d14ef25f2231 | 325,532,232 | 8fbea51ea711f2af382e88c833d9e288c6dc82ce5e98421ea61c058ce21a34cb | Apache-2.0 |
| `voices/af_heart.bin` | the same | 522,240 | d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b | Apache-2.0 |
| espeak-ng and its data | Debian 13, already pinned for the private speech variant (`trixie-desktop.lock.json`) | see that lock | see that lock | GPL-3.0-or-later |

## The PyTorch add-on (video, music, 3D)

It must not be in the system image. The design: one read-only folder in the apps area on STATE, unpacked only after the
owner's yes, checked against the SHA-256 of every wheel, run by its own service with its own account, no network, and
the same STOP, OBS and one-job rules as troll-models.service. Removing it removes that folder.

Base for Python 3.13 on Linux x86-64, from PyPI. All of it together is 3,121,691,131 bytes to download, before the small
pure Python packages (filelock, sympy, networkx, jinja2, fsspec, setuptools, typing-extensions) and before any model.

| Wheel | Version | Size | SHA-256 |
| --- | --- | --- | --- |
| torch | 2.16.0 | 547,190,759 | 4c4330ee8de55bd59ba1eef3b77fa1c3d4c5c9599e0ab57c9d26276e9e30b85e |
| nvidia-cublas | 13.4.3.11 | 404,880,902 | 56682374ec2a1c386b20308a834ebb346c438db29db143e6e75b70b1b0009eea |
| nvidia-cusolver | 12.2.0.11 | 227,913,465 | fab5778f6769947389a1a6abc07e635576825a08c0ffc68c3ae7f1392c794b42 |
| nvidia-cudnn-cu13 | 9.28.1.4 | 516,817,937 | a54f205b1db1f2895d99f398754db1369816f0569dd459731f925635cf7b65ec |
| nvidia-cusparselt-cu13 | 0.8.1.post1 | 170,148,641 | 0dd8522d704f8181f5fa60b14e350495096bc53990749b7685e82262ac53b48c |
| nvidia-nccl-cu13 | 2.32.3 | 305,100,071 | 1459723080ac889d73a26edfa3e04383a7928ab31ac8f0ec43b3ea9548b04ff3 |
| nvidia-nvshmem-cu13 | 3.8.0 | 182,092,449 | 81a4d1f666543e6d34df6d2ff940c7da1435e34e186aab6f3c2b48861b64ef38 |
| triton | 3.9.0 | 285,674,620 | 5e52ab4e2f1d64f0ac494c9aa723697b793f81a91c4cae4c36608ca0bc4267bf |
| cuda-bindings | 13.5.1 | 8,369,949 | 25aaf2c2fdd5ea901e6af1db09eb7e7b18d9829ba12ffcdbbee1f7023d75285d |
| cuda-toolkit | 13.2.2 | 2,607 | d12edc1aad1356236a2ee10c0d794b1aff5d3e79bfeca54867c3bb8e5afd87b0 |
| nvidia-cuda-runtime | 13.2.86 | 2,323,576 | 3498247680dfddce31bad102af7e3e26fc795342a3cac64722bb0fa95e7f60f0 |
| nvidia-cufft | 12.2.0.57 | 218,258,101 | 34da27fadf3979b0b042c43823f0530be8408b86df31ee0108e1ca0b621d4ef6 |
| nvidia-cufile | 1.17.1.22 | 1,387,670 | 87feaf8c3ad20d3d03a01933181801ff6892bace5c8f0b1e4b48f319d3e62d36 |
| nvidia-cuda-cupti | 13.2.86 | 11,988,600 | 8fa29f15dd8336181f961764d9d95236fc6b931dd0c8fcf8cd70aab0c310b586 |
| nvidia-cusparse | 12.7.10.12 | 150,999,307 | 25907c75e4db1581685f06f61cc6cdecc04611765516a52373e0a18ebd69fa00 |
| nvidia-cuda-nvrtc | 13.2.86 | 47,018,468 | 8111c5130e967b78222ea2124145f8efe9ce201b752b2579a2513100a53be1c5 |
| nvidia-nvtx | 13.2.86 | 153,463 | 968ce72baee2a01791c7d3254000eac81f24677b0b91c62d21b449a1f309c245 |
| nvidia-nvjitlink | 13.2.86 | 41,370,546 | 285a9cead9924391588d794400bdd7e8f9d1a277a7d78ed79acfa0ea702a14dd |

torch lists the licences Apache-2.0, BSD, MIT, BSL-1.0, ISC and Zlib. The NVIDIA packages have NVIDIA's own licence: a person must read
it before anyone else gets them from us. Each tool then needs its own program and packages (ComfyUI or Wan2GP), which are
not pinned for Linux: BLOCKED until someone does that. Model sizes: LTX 38.5 GB, ACE-Step 5.9 GB (`pins.yaml`, media_models).

TripoSR: the makers publish `model.ckpt` (1,677,246,742 bytes), a pickle. It stays blocked until a safetensors copy with a
known origin exists.
