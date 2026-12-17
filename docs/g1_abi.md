# G1 Windows x64 worker ABI

**PASS for the pinned interface.** This extends the adopted llama.cpp runtime checks. Both G1 C# files remain unchanged. The proof covers the declarations and the named release exports. It does not exercise model loading, model behavior, runtime isolation, routing, or inference.

## Reproduce locally

Run in the linked worktree root. The commands use the existing Windows x64 toolchain and an offline header cache. They install nothing.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB ops/g1_abi.py --prove
& $python -IB ops/test_g1_abi.py -v
& $python -IB ops/g1_abi.py
```

The first command recompiles two probes under a disposable directory in `runtime`, verifies the PE export tables and UCRT stream imports, and compares the result to [the receipt](../receipts/g1_abi.json). With a fresh checkout missing the local receipt, `--write` performs a complete proof and creates the file only on a match to the built-in digest. It cannot replace an existing receipt.

The last command runs the same read-only checks as `ops.g1_abi.check()`. A successful return contains `verdict="PASS"`, `build`, `commit`, `proof_sha256`, `sources`, `layouts`, `functions`, and `libraries`. The broker can compare those source and library hashes to its own worker admission. Keep the worker's archive and staged-file verification in place. This quick path checks the receipt and current source pins without launching a compiler. It does not inspect the currently installed DLLs.

### Inputs

- The release ZIP is the existing b12977 Windows CUDA 13.5 x64 archive identified by publisher SHA-256 `9498ee96fc0f1864422d0d9cc82edb0d5e604e3dc1b4dc80560d356a5d623a6e`. Its contents are read as data. The test starts no worker and loads no release DLL.
- The release ZIP contained no public headers. The seven unmodified UTF-8 headers in `D:/hive-work/genesis-checks-1217/abi` came from the official [llama.cpp header](https://raw.githubusercontent.com/ggml-org/llama.cpp/1579b02545274244eb159d204218d8dfab37baf0/include/llama.h) and [GGML headers](https://github.com/ggml-org/llama.cpp/tree/1579b02545274244eb159d204218d8dfab37baf0/ggml/include) at commit `1579b02545274244eb159d204218d8dfab37baf0`. The latter are `ggml.h`, `ggml-alloc.h`, `ggml-backend.h`, `ggml-cpu.h`, `ggml-opt.h`, and `gguf.h`. [The checker](../ops/g1_abi.py) pins each SHA-256 before copying the exact bytes into the disposable compiler directory.
- The native probe uses MSVC 14.44.35207 and the Windows 10.0.26100.0 SDK. The managed probe uses the same x64 .NET Framework C# compiler as the worker. The checker verifies the Python executable, C# compiler, MSVC compiler, front and back ends, and linker. The receipt also records the UCRT file hash. A changed library or compiler requires a reviewed new measurement.

## Measurements

[The native probe](../ops/g1_abi_probe.cpp) uses compile-time type checks and prints the native sizes, alignments and field offsets. The C# probe compiles the actual worker declarations, selects a separate reflection entry point and measures the marshaled fields, array directions, return attributes, callback and import signatures. The comparison checks the managed field name against the explicitly mapped C field even when two fields have the same width.

| Managed | Native | Bytes | Alignment | Fields |
| --- | --- | ---: | ---: | ---: |
| Init | ggml_init_params | 24 | 8 | 3 |
| ModelParams | llama_model_params | 80 | 8 | 17 |
| ContextParams | llama_context_params | 176 | 8 | 38 |
| Batch | llama_batch | 56 | 8 | 7 |

The worker and completion adapter together declare 45 imports covering 38 distinct functions and one logging callback. The verifier checks the required named x64 exports in each declared DLL. It also checks that llama.dll and ggml-base.dll import UCRT file functions and rejects legacy MSVCRT imports. PE exports establish symbol availability. Parameter types come from the exact pinned headers.

### Interpretation of the worker options

- The zero-valued GGML constants select the CPU device, F32 tensors and success status. The two declarations of `llama_supports_gpu_offload` use a byte or an explicitly marshaled one-byte return.
- In [llama.h](https://github.com/ggml-org/llama.cpp/blob/1579b02545274244eb159d204218d8dfab37baf0/include/llama.h#L201-L224), split mode zero disables splitting. CPU enforcement also needs zero GPU layers, a checked CPU-only backend, and disabled KQV and operation offload. Load mode zero requests neither mmap nor direct I/O. Lazy mode zero reads complete tensors up front.
- The UCRT bridge wraps the inherited read-only binary handle as `FILE*`. The loader reads from the stream's current position. The caller must supply a correctly positioned, verified file. Vocabulary-only and tensor validation are separate flags. Context length, batch size, physical microbatch size, sequence limit and the two thread counts have distinct fields.
- The tokenizer receives an explicit byte count and an output array of signed 32-bit token IDs. The two final flags control automatic special-token insertion and parsing of special strings, respectively. The worker disables automatic insertion.
- The [legacy batch](https://github.com/ggml-org/llama.cpp/blob/1579b02545274244eb159d204218d8dfab37baf0/include/llama.h#L257-L284) passes by value. With embeddings off, null positions allow automatic tracking, a null sequence array selects sequence zero, and null logits flags request the final output. Decode must return zero. Logit index `-1` selects the last row. The header deprecates this API in favor of `llama_process`. Recheck before changing versions or switching batch APIs.
