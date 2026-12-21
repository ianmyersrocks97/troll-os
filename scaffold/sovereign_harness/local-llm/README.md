# Local fallback model (llama-server on 127.0.0.1:8081)


> **HIVE:** do not run these launchers or the `docker-compose.yml` services inside
> HIVE. Port 8081 is Strata's seat, and HIVE never starts ad-hoc model servers.
> They refuse to start unless `HIVE_ALLOW_ADHOC_MODEL_SERVER=1`, and the compose services sit behind the
> `adhoc-not-for-hive` profile. The HIVE profile (`gateway/config.hive.json`) falls back to the existing
> llama-swap on `127.0.0.1:8080` (alias `local-second`). See
> `docs/genesis-1217/SOVEREIGN-HARNESS.md`.

The gateway's `local` upstream (`gateway/config.json`) points at an
OpenAI-compatible `llama-server` on **127.0.0.1:8081**. When a configured
finding fires (default: `refusal`, `upstream_error`), the gateway replays the
request against it and translates the answer back to the Anthropic format.

## Weights

Weights are **not** committed and **not** downloaded automatically. Put a GGUF
file you have vetted at `local-llm/models/model.gguf` (the folder is
gitignored), or set `LLAMA_MODEL` to its path. Record its SHA-256:

```powershell
Get-FileHash local-llm\models\model.gguf -Algorithm SHA256
```

To distribute it as an OCI artifact, use the `Kitfile` here:
`kit pack local-llm -t <registry>/sovereign/local-fallback:0.1.0`. Use
explicit tags only.

## Launch

Windows (PowerShell):

```powershell
$env:LLAMA_SERVER_BIN = "C:\tools\llama.cpp\llama-server.exe"   # or put it on PATH
.\local-llm\launch_llama_server.ps1                               # binds 127.0.0.1:8081
```

Linux/macOS:

```bash
LLAMA_SERVER_BIN=/opt/llama.cpp/llama-server ./local-llm/launch_llama_server.sh
```

Both scripts refuse to start if the model file is missing. They always pass
`--host 127.0.0.1 --port 8081`, and they leave out `--api-key` because the
server only accepts loopback connections. Equivalent manual command:

```
llama-server -m local-llm/models/model.gguf --host 127.0.0.1 --port 8081 --ctx-size 8192 --jinja
```

Check that it is up: `curl http://127.0.0.1:8081/v1/models`.

Docker alternative: the `llama-server` service in `docker-compose.yml`
publishes `127.0.0.1:8081` with a pinned image tag.
