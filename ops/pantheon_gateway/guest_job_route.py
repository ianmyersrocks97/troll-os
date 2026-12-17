"""Networkless guest only. Authenticate one local proxy route and a deliberately absent primary."""
from pathlib import Path
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path("/opt/hx")
sys.path.insert(0, str(ROOT))
import probe
import g1_job

state = probe.state
need = probe.need
IMAGE = "76c3e45c6bb23e570e8f5125f1d062fd417e7495bdb9f413e66fe811d2ab6330"
POD = ["/usr/bin/podman", "--cgroup-manager=cgroupfs", "--events-backend=file"]
START = time.monotonic()
ENTRY = """import os, json
from litellm.proxy.proxy_cli import run_server
def route(name,port):
 return {"model_name":name,"litellm_params":{"model":"openai/a2-nanbeige","api_base":"http://127.0.0.1:%d/v1"%port,"api_key":"os.environ/HX_CPU_KEY","timeout":10}}
with open("/tmp/guest-gateway.yaml","x") as f:
 json.dump({"model_list":[route("local-second",18887),route("hive-default",18889)],
            "general_settings":{"master_key":"os.environ/LITELLM_MASTER_KEY"},
            "litellm_settings":{"telemetry":False,"turn_off_message_logging":True,"num_retries":0},
            "router_settings":{"fallbacks":[{"hive-default":["local-second"]}],"num_retries":0}},f)
run_server()
"""


def remaining(limit):
    seconds = 402 - (time.monotonic() - START)
    need(seconds > 0)
    return min(limit, seconds)


def diagnostic(log):
    for key, word in {"permission":b"permission denied", "full":b"no space left", "overlay_fail":b"overlay mount",
                      "no_file":b"no such file or directory", "readonly":b"read-only file",
                      "no_module":b"modulenotfound", "no_space":b"insufficient space", "config_error":b"configerror",
                      "net_fail":b"connectionerror", "memory":b"out of memory", "proxy_fail":b"proxyerror",
                      "security":b"operation not permitted", "unsupported":b"not supported",
                      "unrecognized":b"no such option", "missing_image":b"image not known",
                      "permission_error":b"permissionerror", "init_failed":b"initialization failed",
                      "database":b"database_url", "tiktoken_error":b"tiktoken", "traceback":b"traceback",
                      "bad_gateway":b"bad gateway", "no_key":b"no api key", "invalid_model":b"invalid model",
                      "key_error":b"keyerror", "import_error":b"importerror", "value_error":b"valueerror",
                      "auth_error":b"authenticationerror", "invalid_flag":b"unknown flag"}.items():
        if word in log.lower():
            state[key] = True


def request(key, alias="local-second", *, ready=False, note=None):
    conn = http.client.HTTPConnection("127.0.0.1", 4000, timeout=remaining(2 if ready else 18))
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    try:
        if ready:
            conn.request("GET", "/v1/models", headers=headers)
        else:
            body = dict(metadata=dict(work_id=g1_job.JOB, lane="BUILD") if key else {}, model=alias, max_tokens=16, temperature=0, stream=False,
                        messages=[dict(role="system", content="Answer briefly."), dict(role="user", content=probe.QUESTION)])
            if note is not None:
                body["metadata"]["work_id"] = note["work_id"]
                body["messages"][1]["content"] = note["question"]
            conn.request("POST", "/v1/chat/completions", json.dumps(body), headers)
        res = conn.getresponse()
        data = res.read(131073)
        need(len(data) <= 131072)
        if res.status != 200:
            diagnostic(data)
            return res.status, {}
        parsed = json.loads(data)
        parsed["_served_by"] = res.getheader("x-litellm-model-name")
        return res.status, parsed
    finally:
        conn.close()


def generated(token):
    conn = http.client.HTTPConnection("127.0.0.1", 18887, timeout=remaining(5))
    try:
        conn.request("GET", "/metrics", headers={"Authorization": "Bearer " + token})
        response = conn.getresponse()
        body = response.read(131073)
        need(response.status == 200 and len(body) <= 131072)
        value, = [float(line.split()[1]) for line in body.splitlines()
                  if line.startswith(b"llamacpp:tokens_predicted_total ")]
        need(value.is_integer() and value >= 0)
        return int(value)
    finally:
        conn.close()


def cpu(auth, key):
    args = ["./llama-server", "-m", "model.gguf", "--alias", "a2-nanbeige", "--offline",
            "--api-key-file", str(auth), "--host", "127.0.0.1", "--port", "18887", "--metrics", "--no-webui", "--no-warmup",
            "--device", "none", "--n-gpu-layers", "0", "--no-kv-offload", "--no-op-offload",
            "--override-kv", "tokenizer.ggml.add_bos_token=bool:false", "--fit", "off", "-c", "4096",
            "-np", "1", "-t", "2", "-n", "128", "--jinja", "--chat-template-file", "template.jinja",
            "--chat-template-kwargs", '{"enable_thinking":false}']
    env = dict(HOME="/opt/hx", PATH="/usr/bin:/bin", LANG="C.UTF-8", LD_LIBRARY_PATH="/opt/hx",
               OMP_NUM_THREADS="2", GGML_CUDA_VISIBLE_DEVICES="", HF_HUB_OFFLINE="1")
    return subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(scratch):
    probe.guard()
    need(Path("/sys/block/vdc/ro").read_text().strip() == "1")
    need(any(m.split()[1:3] == ["/opt/hx","tmpfs"] for m in Path("/proc/mounts").read_text().splitlines()))
    need(shutil.disk_usage("/home/fedora").free > 3500000000)
    for port in (4000, 18887, 18889):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    state["stage"] = 4
    # Keep Podman runtime state outside temporary key storage. The disposable VM
    # owns the rootless runtime until shutdown, including the pause process.
    runtime = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ, XDG_RUNTIME_DIR=runtime, TMPDIR="/tmp", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
    def pod(*args, timeout=10):
        result = subprocess.run(POD + list(args), env=env, capture_output=True, timeout=remaining(timeout))
        state["pod_exit"] = result.returncode
        if result.returncode:
            diagnostic(result.stderr)
        need(result.returncode == 0)
        return result.stdout
    info = json.loads(pod("info", "--format=json", timeout=26))
    need(info["host"]["security"]["rootless"] and info["store"]["graphDriverName"] == "overlay")
    state["info_ms"] = int((time.monotonic()-START)*1000)
    need(info["store"]["graphRoot"].startswith("/home/fedora/"))
    state["rootless"] = True
    state["stage"] = 5
    state["before_import_free"] = shutil.disk_usage("/home/fedora").free
    before = time.monotonic()
    try:
        pod("pull", "--quiet", "oci:/opt/hx/oci", timeout=320)
    finally:
        state["pull_ms"] = int(1000*(time.monotonic()-before))
        state["after_import_free"] = shutil.disk_usage("/home/fedora").free
    state["stage"] = 6
    state["remaining_root"] = shutil.disk_usage("/home/fedora").free
    need(state["remaining_root"] > 200000000)
    inspected = json.loads(pod("image", "inspect", IMAGE))[0]
    need(inspected["Id"].removeprefix("sha256:") == IMAGE)
    state["image_verified"] = True
    api = "sk-" + secrets.token_hex(32)
    token = secrets.token_hex(32)
    auth = scratch / "cpu.auth"
    auth.write_text(token+"\n")
    auth.chmod(0o600)
    config = dict(LITELLM_MASTER_KEY=api, HX_CPU_KEY=token, LITELLM_LOCAL_MODEL_COST_MAP="True",
                  LITELLM_TELEMETRY="False", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                  TIKTOKEN_CACHE_DIR="/hx-cache", CUSTOM_TIKTOKEN_CACHE_DIR="/hx-cache",
                  NO_PROXY="*")
    # Host networking means only this VM's private loopback. The parent launcher has no NIC.
    need([p.name for p in Path("/sys/class/net").iterdir()] == ["lo"])
    args = POD + ["run", "--pull=never", "--name=hx-gw", "--network=host", "--read-only", "--env", "HOME=/tmp",
                  "--cap-drop=all", "--security-opt=no-new-privileges", "--cgroups=disabled",
                  "--log-driver=none", "--user=65532:65532", "--tmpfs=/tmp:rw,nosuid,nodev,size=96m",
                  "-v", "/opt/hx/tiktoken:/hx-cache:ro,Z", "--entrypoint=/app/.venv/bin/python"]
    for k in config:
        args.extend(["--env", k])
    args += [IMAGE, "-c", ENTRY, "--config", "/tmp/guest-gateway.yaml", "--host", "127.0.0.1", "--port", "4000"]
    state["stage"] = 7
    with tempfile.TemporaryFile(dir=scratch) as log:
        proxy = subprocess.Popen(args, env=env | config, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        backend = None
        try:
            deadline = time.monotonic() + remaining(50)
            while time.monotonic() < deadline:
                need(proxy.poll() is None)
                try:
                    status, data = request(api, ready=True)
                    state["models_http"] = status
                    if status == 200:
                        break
                except (ConnectionRefusedError, ConnectionResetError, TimeoutError):
                    pass
                time.sleep(.2)
            else:
                raise TimeoutError
            need({r["id"] for r in data["data"]} == {"local-second", "hive-default"})
            state["stage"] = 8
            for marker, key in (("missing", ""), ("invalid", "sk-invalid")):
                state[marker] = request(key)[0]
                need(state[marker] in (401,403))
            state["stage"] = 9
            backend = cpu(auth, token)
            deadline = time.monotonic() + remaining(85)
            while time.monotonic() < deadline:
                need(backend.poll() is None)
                try:
                    if probe.query("/health", key=token).get("status") == "ok":
                        break
                except (ConnectionRefusedError, ConnectionResetError):
                    pass
                time.sleep(.1)
            else:
                raise TimeoutError
            props = probe.query("/props", key=token)
            need(props["total_slots"] == 1 and props["default_generation_settings"]["n_ctx"] == 4096)
            state["stage"] = 10
            grant = json.loads((ROOT / "decision.json").read_bytes())
            need(grant["kind"] == "MODEL_ROUTE" and grant["outcome"] == "local-second"
                 and grant["inputs_sha256"] == g1_job.DECISION and probe.QUESTION == g1_job.QUESTION)
            state["policy_bound"] = True
            models = probe.query("/v1/models", key=token)["data"]
            state["backend_named"] = [m["id"] for m in models] == ["a2-nanbeige"]
            need(state["backend_named"])
            for label, alias in (("direct","local-second"), ("fallback","hive-default")):
                initial = generated(token)
                before = time.monotonic()
                status, data = request(api, alias)
                state[label + "_http"] = status
                state[label + "_ms"] = int((time.monotonic()-before)*1000)
                need(status == 200 and data["choices"][0]["message"]["content"].strip() == "4")
                state[label + "_tokens"] = data["usage"]["prompt_tokens"]
                for field, value in (("alias", data.get("model")), ("header", data.get("_served_by"))):
                    state[label + "_" + field] = (g1_job.ALIASES.index(value) + 1
                                                   if value in g1_job.ALIASES else -1 if value else 0)
                delta = generated(token) - initial
                state[label + "_generated"] = delta
                need(0 < delta <= 16)
                record = g1_job.validate(data, alias, measured=delta)
                state[label + "_model"] = True
                state[label + "_output"] = record["usage"]["completion_tokens"]
                if label == "direct":
                    g1_job.save(scratch, record)
                    state.update(reopened=True, duplicate_denied=True)
                need(data["usage"]["prompt_tokens"] == 36)
                state[label + "_answer"] = True
            if (ROOT / "notes.json").exists():
                import guest_notes
                state["stage"] = 13
                guest_notes.run(ROOT, request, generated, state, api, token)
            state["stage"] = 11
            backend.terminate()
            backend.wait(timeout=3)
            state["disabled"] = request(api)[0]
            need(500 <= state["disabled"] < 600)
            state["stage"] = 12
        finally:
            if backend and backend.poll() is None:
                backend.terminate()
                backend.wait(timeout=3)
            if proxy.poll() is None:
                # Give rootless Podman time to flush overlay metadata after the server exits.
                stopped = subprocess.run(POD+["stop","-t","10","hx-gw"], env=env,
                                         capture_output=True, timeout=remaining(30))
                state["stop_exit"] = stopped.returncode
                need(stopped.returncode == 0)
            state["proxy_exit"] = proxy.wait(timeout=remaining(12))
            log.seek(0)
            diagnostic(log.read(262144))


if __name__ == "__main__":
    try:
        need(sys.platform == "linux" and os.getuid() == 1000 and Path.cwd() == ROOT)
        with tempfile.TemporaryDirectory(dir="/tmp") as work:
            run(Path(work))
        state["success"] = True
    except Exception as exc:
        trace = exc.__traceback__
        while trace.tb_next and trace.tb_next.tb_frame.f_code.co_filename == __file__:
            trace = trace.tb_next
        state["failed_line"] = trace.tb_lineno
        state.update(success=False, timed_out=isinstance(exc,(TimeoutError,subprocess.TimeoutExpired)),
                     error_code=getattr(exc,"errno",None) or -1, bad_field=isinstance(exc,KeyError))
    state["total_ms"] = int((time.monotonic()-START)*1000)
    print(json.dumps(state))
    sys.exit(0 if state["success"] else 2)
