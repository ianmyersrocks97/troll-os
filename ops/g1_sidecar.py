"""G1 developer-only disposable LiteLLM side gateway (native Windows, loopback only).

For a future approved broker. It grants no model, route, token or permission and never
touches the live gateway (4000), llama-swap (8080), LM Studio (1234), the OTEL collector
(4318), their PIDs, credentials or configs. Each Sidecar owns one session directory under
SCRATCH, one ephemeral 127.0.0.1 port, one in-memory random key and one Job Object.

    with Sidecar(g1_backends(nanbeige_port, gptoss_port)) as sc:
        sc.probe()                                     # liveliness + auth + alias list
        sc.complete("g1-nanbeige-cpu", [{"role": "user", "content": "..."}], max_tokens=64)
        sc.audit_network()                             # all sockets of the job are loopback
    # leaving the block kills the job tree, deletes the session directory, returns evidence

The caller must already have bound the two approved backend ports on 127.0.0.1; this module
only connects to them through the gateway. Run with the pinned runtime python -IB.
"""
from dataclasses import dataclass
import base64
import csv
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scaffold/gateway"))
sys.path.insert(0, str(ROOT / "tools"))
import gwenv  # noqa: E402  (reused: runtime layout + OS-name environment allowlist)

PLANS = Path("D:/Plans/hexGenieOS/runtime")
PY = gwenv.PY if (gwenv.PY / "python.exe").exists() else PLANS / "python-no-build-s0-02-fix/Scripts"
SITE = PY.parent / "Lib/site-packages"
RUNTIME = PY.parent.parent
SCRATCH = Path("D:/hive-work/genesis-checks-1217/sidecar")
NETSTAT = Path("C:/Windows/System32/netstat.exe")

PY_SHA256 = "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
RECORD = SITE / "litellm-1.113.3.dist-info/RECORD"
RECORD_SHA256 = "aa4891c33b3fb0e43ab20c255597bdb5aca2ab29332591243473b9b31ed90150"
# Entry files are checked against the pinned RECORD. Hashing all 4,656 files takes minutes
# under Defender; the RECORD pin plus these launch files is the bounded check.
ENTRY_FILES = ("litellm/__init__.py", "litellm/proxy/proxy_cli.py", "litellm/proxy/proxy_server.py")

LOOPBACK = "127.0.0.1"
FORBIDDEN_PORTS = frozenset({1234, 4000, 4318, 8080})  # live gateway, llama-swap, LM Studio, OTEL
ALIASES = ("g1-nanbeige-cpu", "g1-gptoss-cpu")
DEFAULT_MODELS = {"g1-nanbeige-cpu": "nanbeige4.3-3b", "g1-gptoss-cpu": "openai/gpt-oss-20b"}
PLACEHOLDER = "g1-local-no-credential"  # sent to the local backends; not a credential
ROLES = frozenset({"system", "user", "assistant"})
MAX_MESSAGES, MAX_CHARS, MAX_TOKENS = 8, 8192, 128
MAX_REPLY_CHARS, MAX_BODY = 16384, 65536
JOB_MEMORY = 4 << 30


class SidecarError(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise SidecarError(reason)


@dataclass(frozen=True)
class Backend:
    alias: str
    port: int
    model: str
    host: str = LOOPBACK

    @property
    def base(self):
        return f"http://{self.host}:{self.port}/v1"


def g1_backends(nanbeige_port, gptoss_port):
    return [Backend("g1-nanbeige-cpu", nanbeige_port, DEFAULT_MODELS["g1-nanbeige-cpu"]),
            Backend("g1-gptoss-cpu", gptoss_port, DEFAULT_MODELS["g1-gptoss-cpu"])]


def validate_backends(backends):
    """Exactly the two explicit aliases, distinct approved loopback ports, safe model ids."""
    require(isinstance(backends, (list, tuple)) and len(backends) == 2
            and all(type(b) is Backend for b in backends), "two Backend entries required")
    require(sorted(b.alias for b in backends) == sorted(ALIASES), "aliases must be exactly " + ", ".join(ALIASES))
    for b in backends:
        require(b.host == LOOPBACK, "backend host must be 127.0.0.1")
        require(type(b.port) is int and 1024 <= b.port <= 65535 and b.port not in FORBIDDEN_PORTS,
                "backend port outside the approved range")
        require(type(b.model) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,63}", b.model)
                and ".." not in b.model, "unsafe backend model id")
    require(backends[0].port != backends[1].port, "backends must use distinct ports")
    return tuple(sorted(backends, key=lambda b: b.alias))


def render_config(backends):
    """LiteLLM config text. JSON strings are valid YAML scalars. Holds no key of any kind."""
    q = json.dumps
    rows = "".join(
        f"  - model_name: {q(b.alias)}\n    litellm_params:\n      model: {q('openai/' + b.model)}\n"
        f"      api_base: {q(b.base)}\n      api_key: {q(PLACEHOLDER)}\n"
        f"      timeout: 565\n      max_retries: 0\n      num_retries: 0\n" for b in validate_backends(backends))
    return ("# Disposable G1 side gateway. Local backends only: no fallback, retry, callback or exporter.\n"
            f"model_list:\n{rows}"
            "router_settings:\n  num_retries: 0\n  max_retries: 0\n  fallbacks: []\n  context_window_fallbacks: []\n"
            "  content_policy_fallbacks: []\n  disable_cooldowns: true\n  allowed_fails: 1000000\n"
            "litellm_settings:\n  num_retries: 0\n  request_timeout: 565\n  drop_params: false\n  telemetry: false\n"
            "  set_verbose: false\n  callbacks: []\n  success_callback: []\n  failure_callback: []\n"
            "  turn_off_message_logging: true\n"
            "general_settings:\n  master_key: os.environ/LITELLM_MASTER_KEY\n")


def verify_runtime():
    """Hash-verify the pinned interpreter, the litellm RECORD and its launch files."""
    def sha(path):
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256")
    require((PY / "python.exe").resolve() == PY / "python.exe" and sha(PY / "python.exe").hexdigest() == PY_SHA256,
            "pinned interpreter changed")
    require(sha(RECORD).hexdigest() == RECORD_SHA256, "litellm RECORD changed")
    pins = {row[0]: row[1] for row in csv.reader(RECORD.read_text(encoding="utf-8").splitlines()) if row[1:2]}
    for rel in ENTRY_FILES:
        want = pins.get(rel, "")
        got = "sha256=" + base64.urlsafe_b64encode(sha(SITE / rel).digest()).rstrip(b"=").decode()
        require(want == got, "litellm entry file changed: " + rel)


def new_key():
    return "sk-g1-" + secrets.token_urlsafe(32)


def child_env(session, key):
    """Positive allowlist: OS names via gwenv's telemetry helper, private dirs, no OTEL, no provider keys."""
    env = {k: v for k, v in gwenv.telemetry.os_environment().items()
           if k.upper() not in {"HOMEDRIVE", "HOMEPATH"}}
    sysroot = next((v for k, v in env.items() if k.upper() == "SYSTEMROOT"), r"C:\Windows")
    home, tmp = session / "home", session / "tmp"
    env.update({
        "PATH": os.pathsep.join([str(PY), sysroot + r"\System32", sysroot]),
        "TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp), "HOME": str(home), "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData/Roaming"), "LOCALAPPDATA": str(home / "AppData/Local"),
        "NO_PROXY": LOOPBACK + ",localhost", "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1", "DO_NOT_TRACK": "1", "OTEL_SDK_DISABLED": "true",
        "OTEL_TRACES_EXPORTER": "none", "OTEL_METRICS_EXPORTER": "none", "OTEL_LOGS_EXPORTER": "none",
        "LITELLM_MASTER_KEY": key, "LITELLM_LOCAL_MODEL_COST_MAP": "True", "LITELLM_TELEMETRY": "False",
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "DISABLE_ADMIN_UI": "True",
        "CUSTOM_TIKTOKEN_CACHE_DIR": str(RUNTIME / "tiktoken-cache"), "TIKTOKEN_CACHE_DIR": str(RUNTIME / "tiktoken-cache"),
    })
    return env


# ---- Job Object (reuses tools/windows_isolation structures; kill-on-close, whole tree) ----

def spawn_in_job(argv, env, cwd, log):
    """Start suspended, assign to a kill-on-close job, then resume. Returns (Popen, job handle)."""
    import ctypes as C
    import windows_isolation as wi
    job = wi.checked(wi.bind(wi.kernel, "CreateJobObjectW", wi.P, wi.P, wi.P)(None, None))
    proc = None
    try:
        limits = wi.Limits()
        limits.basic.flags = 0x2000 | 0x200  # kill-on-close | job memory
        limits.job_memory = JOB_MEMORY
        wi.checked(wi.bind(wi.kernel, "SetInformationJobObject", wi.W.BOOL, wi.P, wi.D, wi.P, wi.D)(
            job, 9, wi.ref(limits), C.sizeof(limits)))
        with log.open("xb") as stream:
            # NO_WINDOW | SUSPENDED | NEW_PROCESS_GROUP; the venv shim must not escape before assignment
            proc = subprocess.Popen(list(map(str, argv)), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    stdout=stream, stderr=stream, creationflags=0x08000000 | 0x4 | 0x200)
        wi.checked(wi.bind(wi.kernel, "AssignProcessToJobObject", wi.W.BOOL, wi.P, wi.P)(job, int(proc._handle)))
        resume = C.WinDLL("ntdll").NtResumeProcess
        resume.argtypes, resume.restype = [wi.P], C.c_long
        require(resume(int(proc._handle)) == 0, "resume failed")
        return proc, job
    except BaseException:
        if proc:
            proc.kill()
        wi.close(job)
        raise


def job_pids(job):
    import ctypes as C
    import windows_isolation as wi

    class Pids(C.Structure):
        _fields_ = [("assigned", wi.D), ("listed", wi.D), ("ids", C.c_size_t * 64)]
    out = Pids()
    wi.checked(wi.bind(wi.kernel, "QueryInformationJobObject", wi.W.BOOL, wi.P, wi.D, wi.P, wi.D, wi.P)(
        job, 3, wi.ref(out), C.sizeof(out), None))
    return sorted(out.ids[:out.listed])


def _alive(pid):
    import ctypes as C
    h = C.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = C.c_ulong()
    C.windll.kernel32.GetExitCodeProcess(h, C.byref(code))
    C.windll.kernel32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def _http(port, method, path, *, key=None, body=None, timeout=10.0, cap=MAX_BODY):
    """One bounded loopback request. http.client never follows redirects and ignores proxy settings."""
    conn = http.client.HTTPConnection(LOOPBACK, port, timeout=timeout)
    end = time.monotonic() + timeout
    try:
        headers = {"Accept": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        if body is not None:
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body, headers)
        resp, data = conn.getresponse(), b""
        while True:
            require(time.monotonic() < end and len(data) <= cap, "response too slow or too large")
            chunk = resp.read1(8192)
            if not chunk:
                return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
            data += chunk
    finally:
        conn.close()


def check_request(alias, messages, max_tokens, temperature, allowed=ALIASES):
    require(alias in allowed, "unknown alias")
    require(type(messages) is list and 1 <= len(messages) <= MAX_MESSAGES, "message count")
    total = 0
    for m in messages:
        require(type(m) is dict and m.keys() == {"role", "content"} and m["role"] in ROLES
                and type(m["content"]) is str and m["content"], "message shape")
        total += len(m["content"])
    require(total <= MAX_CHARS, "content too long")
    require(type(max_tokens) is int and 1 <= max_tokens <= MAX_TOKENS, "max_tokens")
    require(temperature is None or (type(temperature) in (int, float) and 0 <= temperature <= 2), "temperature")
    body = {"model": alias, "messages": messages, "max_tokens": max_tokens, "stream": False}
    if temperature is not None:
        body["temperature"] = temperature
    return json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def check_reply(raw, alias, headers, expected_base):
    try:
        reply = json.loads(raw)
        choice, = reply["choices"][:1]
        text, finish = choice["message"]["content"], choice.get("finish_reason")
    except (ValueError, KeyError, TypeError, IndexError):
        raise SidecarError("malformed completion") from None
    require(type(text) is str and len(text) <= MAX_REPLY_CHARS and (finish is None or type(finish) is str),
            "invalid completion text")
    routed = headers.get("x-litellm-model-api-base")
    require(routed is None or routed.rstrip("/") == expected_base, "served by an unexpected backend")
    usage = reply.get("usage") if type(reply.get("usage")) is dict else {}
    return dict(alias=alias, text=text, finish_reason=finish, routed_base=routed,
                usage={k: usage[k] for k in ("prompt_tokens", "completion_tokens") if type(usage.get(k)) is int})


class Sidecar:
    """Context-managed disposable gateway. Not thread-safe; one owner."""

    def __init__(self, backends, scratch_root=SCRATCH, start_timeout=180.0, check_ports=True):
        self.backends = validate_backends(backends)
        self.scratch_root, self.start_timeout, self.check_ports = Path(scratch_root), start_timeout, check_ports
        self.port = self.session = self.proc = self.job = self._key = None
        self.evidence = None

    # -- lifecycle --
    def __enter__(self):
        try:
            return self.start()
        except BaseException:
            self.close()
            raise

    def __exit__(self, *exc):
        self.close()

    def start(self):
        require(self.proc is None and self.evidence is None, "single use")
        require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode, "pinned launcher: python -IB")
        require(not any(os.path.lexists(p / "STOP") for p in (ROOT, ROOT / "ledger/overseer")), "STOP")
        verify_runtime()
        if self.check_ports:  # TCP connect only: the parent must already have bound each approved port
            for b in self.backends:
                try:
                    socket.create_connection((b.host, b.port), timeout=2).close()
                except OSError:
                    raise SidecarError("backend not bound: " + b.alias) from None
        self.scratch_root.mkdir(parents=True, exist_ok=True)
        self.session = self.scratch_root.resolve() / ("s-" + secrets.token_hex(6))
        for sub in ("", "home", "tmp", "cwd"):
            (self.session / sub).mkdir(parents=True)
        (self.session / "config.yaml").write_text(render_config(self.backends), encoding="utf-8")
        # Restrict the disposable listener to the reviewed G1 policy range.
        # Verify actual listener ownership before transmitting the master key.
        for port in secrets.SystemRandom().sample(range(4010, 4100), 90):
            if port in {b.port for b in self.backends}:
                continue
            try:
                with socket.socket() as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    s.bind((LOOPBACK, port))
                self.port = port
                break
            except OSError:
                continue
        require(self.port is not None, "no G1 loopback port available")
        require(self.port not in FORBIDDEN_PORTS and self.port not in {b.port for b in self.backends}, "port clash")
        self._key = new_key()
        argv = [PY / "python.exe", "-I", "-B", "-X", "utf8", "-c",
                "from litellm.proxy.proxy_cli import run_server; run_server()",
                "--config", self.session / "config.yaml", "--host", LOOPBACK, "--port", self.port, "--num_workers", 1]
        self.proc, self.job = spawn_in_job(argv, child_env(self.session, self._key), self.session / "cwd",
                                           self.session / "server.log")
        end = time.monotonic() + self.start_timeout
        while True:
            require(self.proc.poll() is None, "gateway exited during start: " + self._tail())
            require(time.monotonic() < end, "gateway start timeout")
            try:
                if _http(self.port, "GET", "/health/liveliness", timeout=2)[0] == 200:
                    break
            except (OSError, SidecarError):
                time.sleep(.5)
        self.probe()
        return self

    @property
    def url(self):
        return f"http://{LOOPBACK}:{self.port}"

    def _tail(self):
        try:
            text = (self.session / "server.log").read_text(encoding="utf-8", errors="replace")[-600:]
        except OSError:
            return ""
        return text.replace(self._key, "[key]") if self._key else text

    def check_owner(self):
        import psutil
        pids = set(job_pids(self.job))
        owners = {c.pid for c in psutil.net_connections(kind="tcp4")
                  if c.status == psutil.CONN_LISTEN and c.laddr == (LOOPBACK, self.port)}
        require(len(owners) == 1 and owners <= pids, "unexpected listener owner")

    def probe(self):
        """Liveliness, unauthenticated and wrong-key refusal, exact alias list. No completion."""
        require(self.proc and self.proc.poll() is None, "gateway not running")
        live = _http(self.port, "GET", "/health/liveliness")[0]
        anon = _http(self.port, "GET", "/v1/models")[0]
        wrong = _http(self.port, "GET", "/v1/models", key="sk-g1-wrong")[0]
        self.check_owner()
        status, _, raw = _http(self.port, "GET", "/v1/models", key=self._key)
        require(live == 200 and anon in (401, 403) and wrong in (401, 403) and status == 200, "probe: auth or liveness")
        try:
            listed = sorted(m["id"] for m in json.loads(raw)["data"])
        except (ValueError, KeyError, TypeError):
            raise SidecarError("probe: malformed model list") from None
        require(listed == sorted(ALIASES), "probe: unexpected aliases")
        return dict(url=self.url, aliases=listed, liveliness=live, anonymous=anon, wrong_key=wrong)

    def complete(self, alias, messages, max_tokens=MAX_TOKENS, temperature=None, timeout=60.0):
        """One validated, bounded, non-streaming chat completion through the gateway. No redirect, no retry."""
        require(self.proc and self.proc.poll() is None, "gateway not running")
        require(type(timeout) in (int, float) and 0 < timeout <= 600, "timeout")
        self.check_owner()
        body = check_request(alias, messages, max_tokens, temperature)
        base, = (b.base for b in self.backends if b.alias == alias)
        status, headers, raw = _http(self.port, "POST", "/v1/chat/completions", key=self._key, body=body, timeout=timeout)
        if status != 200:
            raise SidecarError(f"gateway refused: HTTP {status}")  # body deliberately not echoed
        return check_reply(raw, alias, headers, base)

    def audit_network(self):
        """Every TCP socket owned by the job's processes: listeners only on the sidecar port, peers loopback."""
        pids = set(job_pids(self.job))
        out = subprocess.run([str(NETSTAT), "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=20,
                             env={"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows")}).stdout
        rows = [line.split() for line in out.splitlines() if line.split()[:1] == ["TCP"]]
        mine = [(r[1], r[2], r[3]) for r in rows if len(r) >= 5 and r[4].isdigit() and int(r[4]) in pids]
        loop = lambda addr: addr.rsplit(":", 1)[0] in (LOOPBACK, "[::1]")
        bad = [m for m in mine if not (loop(m[1]) or m[1].startswith("0.0.0.0:0")) or
               (m[2] == "LISTENING" and m[0] != f"{LOOPBACK}:{self.port}")]
        return dict(pids=len(pids), sockets=len(mine), non_loopback=bad, ok=not bad and bool(pids))

    def close(self):
        """Kill the job tree, delete the session directory, return evidence. Idempotent."""
        if self.evidence is not None:
            return self.evidence
        import windows_isolation as wi
        ev = dict(started=self.proc is not None, key_in_files=False, scratch_removed=True)
        if self.proc is not None:
            pids = []
            if self.job:
                pids = job_pids(self.job)
                wi.close(self.job)  # kill-on-close ends the whole tree
                self.job = None
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            ev["exit"] = self.proc.returncode
            end = time.monotonic() + 15  # descendants die asynchronously; wait before deleting their cwd/log
            while any(_alive(p) for p in pids) and time.monotonic() < end:
                time.sleep(.2)
            ev["tree_gone"] = not any(_alive(p) for p in pids)
            ev["port_closed"] = False
            while not ev["port_closed"] and time.monotonic() < end + 5:
                try:
                    socket.create_connection((LOOPBACK, self.port), timeout=1).close()
                    time.sleep(.2)
                except OSError:
                    ev["port_closed"] = True
        if self.session is not None and self.session.exists():
            root = self.scratch_root.resolve()
            require(self.session.parent == root and self.session.name.startswith("s-"), "refusing to delete outside scratch")
            if self._key:
                needle = self._key.encode()
                ev["key_in_files"] = any(needle in p.read_bytes() for p in self.session.rglob("*") if p.is_file())
            for _ in range(20):
                shutil.rmtree(self.session, ignore_errors=True)
                if not self.session.exists():
                    break
                time.sleep(.25)
            ev["scratch_removed"] = not self.session.exists()
        self._key = None
        self.evidence = ev
        return ev
