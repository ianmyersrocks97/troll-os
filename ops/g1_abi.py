"""EXTEND the b12977 worker checks with a sealed x64 ABI measurement. No model calls.

check() is a read-only receipt and source check for the broker. prove() rebuilds
two tiny probes offline. Only the reflection entry point runs in the C# assembly.
No llama.cpp library is linked, loaded or invoked by either probe.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "receipts/g1_abi.json"
ORIGINAL = Path("D:/Plans/hexGenieOS/runtime")
PYTHON = ORIGINAL / "python-no-build-s0-02-fix/Scripts/python.exe"
ARCHIVE = ORIGINAL / "downloads/llama-b12977-bin-win-cuda-13.5-x64.zip"
PUBLISHER = "9498ee96fc0f1864422d0d9cc82edb0d5e604e3dc1b4dc80560d356a5d623a6e"
CACHE = Path("D:/hive-work/genesis-checks-1217/abi")
COMMIT = "1579b02545274244eb159d204218d8dfab37baf0"
HEADERS = {
    "llama.h": "c959c06ffe64453f92101420bcd152dae5874a7751232b84679bb637322580a0",
    "ggml.h": "b9d78326a718c78caadb2d64663026853f3995587bbce6faf1a35baf1057cbc1",
    "ggml-alloc.h": "d114067f9099c4a0e2bbc0625c676d4894d9cf0ea27168ee072c7de0e71bb51d",
    "ggml-backend.h": "31879e16308b7894f2156d34d0fb4fbf62e919c11799ebe656e5f9b2d2415052",
    "ggml-cpu.h": "316279e004cdeb8e6ef78599acb602bf79a8abdf897fed9fd1914808c1518c6e",
    "ggml-opt.h": "3586de1bc8a934b5c72339e2b6937b0641e8f149b512231e666f67de0736eea2",
    "gguf.h": "108cb431b4e2c04e1ff1f1f21a8588a019da7d1f24ceca610d0d1ff0e24769fa",
}
SOURCES = {
    "g1_worker.cs": "d56efca593fd937b65d9899d1be1bb073c64a0fef6f4dc18fc042333c88aa232",
    "g1_worker_completion.cs": "7d5290b1ae82c6f5ce0979d66ec9d87c27897c305dde675f5bb3b8f89e1de010",
    "g1_abi_probe.cpp": "fd65fd85c5812211acb3a991720bc0981cfdbe98ac67829d40663ce956e5858a",
}
MSVC = Path("C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Tools/MSVC/14.44.35207")
BIN = MSVC / "bin/Hostx64/x64"
SDK = Path("C:/Program Files (x86)/Windows Kits/10")
SDK_VERSION = "10.0.26100.0"
CSC = Path("C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe")
TOOLS = {
    PYTHON: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
    CSC: "eca02e6b15cde93009a59a3d129d5a77fb5008f2e1cf62cf573b6737c747ecc3",
    BIN / "cl.exe": "fe251ef50a1545b1b0835ee17b1e785459712b38d79e45b5c1d3d28970a36619",
    BIN / "link.exe": "a364af801a8539e4324d9489313dbf001d959128451fc99a27b24676bbac058f",
    BIN / "c1xx.dll": "b96238e05dcc5fd9aa2614ab5e29ee2f9d3fd775fe41ce0a2202875956f383ed",
    BIN / "c2.dll": "b057a18570f712ffb535e227825a291706620f3337e5b13d896d6586fb6b3cec",
}
PROOF_SHA256 = "2c1459f949511978116ccdf8480ab1363e1acc8e9831e076964cf94cb8f3aff9"
# Reflection reads the actual compiled definitions. Never call Worker.Main or any P/Invoke.
MANAGED = r"""using System;
using System.Reflection;
using System.Runtime.InteropServices;

internal static class AbiProbe {
    [StructLayout(LayoutKind.Sequential)] struct Aligned<T> { public byte first; public T value; }
    static string TypeName(ParameterInfo arg) {
        var m=(MarshalAsAttribute)Attribute.GetCustomAttribute(arg, typeof(MarshalAsAttribute));
        return (arg.IsOut ? "out " : "") + arg.ParameterType.Name + (m==null ? "" : ":"+m.Value);
    }
    static void Function(string kind, string name, string library, MethodInfo m) {
        Console.WriteLine("P|{0}|{1}|{2}|{3}|{4}", kind, library, name, TypeName(m.ReturnParameter),
            String.Join(", ", Array.ConvertAll(m.GetParameters(), TypeName)));
    }
    public static void Main() {
        if (IntPtr.Size!=8 || !BitConverter.IsLittleEndian) throw new Exception("x64 only");
        foreach(var owner in new Type[] {typeof(Worker), typeof(Completion)}) {
            foreach(var t in owner.GetNestedTypes(BindingFlags.Public | BindingFlags.NonPublic)) {
                if (t.Name=="Logger") {
                    var attr=(UnmanagedFunctionPointerAttribute)Attribute.GetCustomAttribute(t, typeof(UnmanagedFunctionPointerAttribute));
                    if (attr.CallingConvention!=CallingConvention.Cdecl) throw new Exception(t.Name);
                    Function(owner.Name, t.Name, "callback", t.GetMethod("Invoke"));
                }
                if (!t.IsValueType || t.IsEnum) continue;
                if (!t.IsLayoutSequential || t.StructLayoutAttribute.Pack!=0 && t.StructLayoutAttribute.Pack!=8)
                    throw new Exception(t.Name);
                var aligned=typeof(Aligned<>).MakeGenericType(t);
                Console.WriteLine("S|{0}|{1}|{2}",t.Name,Marshal.SizeOf(t),Marshal.OffsetOf(aligned,"value"));
                foreach(var f in t.GetFields(BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public)) {
                    if (Attribute.IsDefined(f, typeof(MarshalAsAttribute))) throw new Exception(f.Name);
                    Console.WriteLine("F|{0}|{1}|{2}|{3}",f.Name,Marshal.OffsetOf(t,f.Name),Marshal.SizeOf(f.FieldType),f.FieldType.Name);
                }
            }
            foreach(var m in owner.GetMethods(BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public)) {
                var attr=(DllImportAttribute)Attribute.GetCustomAttribute(m, typeof(DllImportAttribute));
                if (attr==null) continue;
                if(attr.EntryPoint!=m.Name || attr.CallingConvention!=CallingConvention.Cdecl || !attr.PreserveSig ||
                   attr.CharSet!=CharSet.None && attr.CharSet!=CharSet.Ansi) throw new Exception(m.Name);
                Function(owner.Name,m.Name,attr.Value,m);
            }
        }
    }
}
"""


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_pin(path, expected, source=False):
    require(path.is_file() and path.resolve() == path, f"missing or indirect {path.name}")
    data = path.read_bytes()
    if source:
        data = data.replace(b"\r\n", b"\n")
    require(sha(data) == expected, f"pin changed: {path.name}")
    return data


def guard():
    require(sys.platform == "win32" and sys.maxsize == 2**63-1 and __debug__ and
            sys.flags.isolated and sys.dont_write_bytecode and Path(sys.executable) == PYTHON and
            Path.cwd() == ROOT and ROOT.parent == Path("D:/hive-work") and (ROOT / ".git").is_file(),
            "launch from a linked worktree with the pinned Windows x64 Python -IB")
    for folder in [ROOT, ROOT/"runtime", ROOT/"ledger/overseer", ROOT/"profile", ROOT/"profile/state",
                   ROOT/"ledger/overseer/packets/HX-MASTER/a2", ROOT/"ledger/overseer/packets/W31-BOX/a1"]:
        require(folder.resolve() == folder and not os.path.lexists(folder/"STOP"), "STOP or indirect root")


def sources():
    return {name: read_pin(ROOT/"ops"/name, digest, True) for name, digest in SOURCES.items()}


def guard_work(work):
    guard()
    require(work.resolve() == work and work.parent == ROOT/"runtime" and work.name.startswith("g1-abi-")
            and not os.path.lexists(work/"STOP"), "unsafe probe directory")


def _run(work, *args):
    guard_work(work)
    require(args[0] in (BIN/"cl.exe", BIN/"link.exe", CSC, work/"native.exe", work/"managed.exe"),
            "unknown ABI executable")
    # No inherited CL, LINK, SDK search path, compiler plugins, proxy or credential variables.
    env = {"SystemRoot": "C:/Windows", "PATH": str(BIN)+";C:/Windows/System32", "VSLANG": "1033",
           "TMP": str(work), "TEMP": str(work)}
    p = subprocess.run(args, cwd=work, env=env, capture_output=True, stdin=subprocess.DEVNULL,
                       timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    require(p.returncode == 0, f"{Path(args[0]).name} failed: {(p.stdout+p.stderr)[:800]!r}")
    return p.stdout.decode("ascii", "replace").splitlines()


def probe(work):
    guard_work(work)
    for path, expected in TOOLS.items():
        read_pin(path, expected)
    for name, data in sources().items():
        (work/name).write_bytes(data)
    for name, digest in HEADERS.items():
        (work/name).write_bytes(read_pin(CACHE/name, digest))
    (work/"probe.cs").write_text(MANAGED, encoding="ascii")
    _run(work, BIN/"cl.exe", "/nologo", "/MT", "/W3", "/WX", "/std:c++17", "/utf-8", "/Gd", "/X",
        "/I"+str(MSVC/"include"), "/I"+str(SDK/"Include"/SDK_VERSION/"ucrt"), "g1_abi_probe.cpp",
        "/Fe:native.exe", "/link", "/MACHINE:X64", "/INCREMENTAL:NO", "/LIBPATH:"+str(MSVC/"lib/x64"),
        "/LIBPATH:"+str(SDK/"Lib"/SDK_VERSION/"ucrt/x64"), "/LIBPATH:"+str(SDK/"Lib"/SDK_VERSION/"um/x64"))
    _run(work, CSC, "/noconfig", "/nologo", "/target:exe", "/platform:x64", "/main:AbiProbe",
        "/reference:"+str(CSC.parent/"System.dll"), "/out:managed.exe", "probe.cs",
        "g1_worker.cs", "g1_worker_completion.cs")
    return _run(work, work/"native.exe"), _run(work, work/"managed.exe")

# Byte is used for the one-byte C bool. Worker alone uses a marshaled I1 return.
def clr(kind):
    if kind.endswith("*") or kind in {"intptr_t", "ggml_backend_dev_t", "ggml_backend_reg_t",
                                      "llama_progress_callback", "ggml_backend_sched_eval_callback",
                                      "ggml_abort_callback"}:
        return "IntPtr"
    if kind.startswith("enum ") or kind in ("int", "int32_t", "llama_token"):
        return "Int32"
    table = {"void": "Void", "float": "Single", "bool": "Byte", "int64_t": "Int64",
             "size_t": "UIntPtr", "uint32_t": "UInt32", "ggml_log_callback": "Logger",
             "ggml_init_params": "Init", "llama_model_params": "ModelParams",
             "llama_context_params": "ContextParams", "llama_batch": "Batch"}
    require(kind in table, "unknown ABI type")
    return table[kind]


def compare(native, managed):
    """Compare every reflected property. Equal aggregate sizes alone are insufficient."""
    layouts, functions, expected = {}, {}, set()
    active = None
    for line in native:
        tag, *values = line.split("|")
        if tag == "S":
            name, active, size, alignment = values
            require(active == clr(name) and active not in layouts and int(alignment) == 8, "native layout")
            layouts[active] = dict(native=name, size=int(size), alignment=int(alignment), fields={})
            expected.add(f"S|{active}|{size}|{alignment}")
        elif tag == "F":
            name, field, offset, size, kind = values
            fields = layouts[active]["fields"]
            require(field not in fields and not any(v["native"] == name for v in fields.values()), "duplicate field")
            fields[field] = dict(native=name, offset=int(offset), size=int(size), type=kind, managed=clr(kind))
            expected.add(f"F|{active}|{field}|{offset}|{size}|{clr(kind)}")
        else:
            require(tag == "P", "native record")
            dll, name, result, args = values
            require(name not in functions, "duplicate function")
            params = [] if args == "void" else args.split(", ")
            types = [clr(arg) for arg in params]
            if name == "llama_tokenize":
                require(params[1] == "const char*" and params[3] == "llama_token*", "token buffers")
                types[1], types[3] = "Byte[]", "out Int32[]"
            elif name in ("_fdopen", "ggml_backend_load"):
                require(params[-1] == "const char*", "narrow string")
                types[-1] = "String"
            owners = []
            shared = name.startswith("ggml_backend_") or name in (
                "llama_backend_init", "llama_backend_free", "llama_supports_gpu_offload")
            tensor = name.startswith("ggml_") and name != "ggml_log_set"
            if shared or tensor:
                owners.append("Worker")
            if shared or not tensor:
                owners.append("Completion")
            managed_signatures = {}
            for owner in owners:
                ret = clr(result)
                if name == "llama_supports_gpu_offload" and owner == "Worker":
                    require(result == "bool", "boolean return")
                    ret = "Boolean:I1"
                arguments = ", ".join(types)
                expected.add(f"P|{owner}|{dll}|{name}|{ret}|{arguments}")
                managed_signatures[owner] = f"{ret}({arguments})"
            functions[name] = dict(dll=dll, native=f"{result}({args})", managed=managed_signatures)
    expected.add("P|Completion|callback|Logger|Void|Int32, IntPtr, IntPtr")
    actual = set()
    active = None
    for line in managed:
        if line.startswith("S|"):
            active = line.split("|")[1]
        elif line.startswith("F|"):
            line = "F|" + active + "|" + line[2:]
        require(line in expected and line not in actual, f"managed ABI mismatch: {line}")
        actual.add(line)
    require(actual == expected, "missing managed declaration: " + str(sorted(expected-actual)[:1]))
    require({k: v["size"] for k, v in layouts.items()} ==
            {"Init": 24, "ModelParams": 80, "ContextParams": 176, "Batch": 56}, "struct sizes")
    require(sum(len(s["fields"]) for s in layouts.values()) == 65 and len(functions) == 38 and
            sum(len(s["managed"]) for s in functions.values()) == 45, "ABI coverage")
    return layouts, functions


def verify_exports(lines, dll, required):
    # LINK /dump reads the PE file as data. Reject forwarded or missing exports.
    require(any("8664 machine (x64)" in line for line in lines), "not x64: " + dll)
    exported = {m[1] for line in lines if (m := re.fullmatch(
        r"\s*\d+\s+[A-F0-9]+\s+[A-F0-9]{8}\s+(\w+)\s*", line))}
    require(required <= exported, f"{dll} missing {sorted(required-exported)}")


def verify_stdio(lines, dll):
    # A FILE* produced by ucrtbase._fdopen cannot be handed to a different C runtime.
    current, found = "", set()
    for line in lines:
        if line.strip().lower().endswith(".dll"):
            current = line.strip().lower()
            require(current != "msvcrt.dll", "legacy C runtime")
        elif current == "api-ms-win-crt-stdio-l1-1-0.dll":
            match = re.fullmatch(r"\s*[A-F0-9]+\s+(\w+)\s*", line)
            if match:
                found.add(match[1])
    required = {"fread", "fclose", "_fseeki64"}
    if dll == "llama.dll":
        required.update(("_fileno", "_get_osfhandle"))
    require(required <= found, "UCRT stream imports missing from " + dll)


def exports(work, functions):
    guard_work(work)
    require(ARCHIVE.resolve() == ARCHIVE, "indirect release archive")
    result = {}
    with ARCHIVE.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PUBLISHER, "release archive pin")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            for dll in sorted({v["dll"] for v in functions.values()}):
                if dll == "ucrtbase.dll":
                    data = Path("C:/Windows/System32/ucrtbase.dll").read_bytes()
                else:
                    items = [item for item in archive.infolist() if Path(item.filename).name == dll]
                    require(len(items) == 1, "missing or duplicate library: " + dll)
                    data = archive.read(items[0])
                # Never stage anything under a loadable dependency's filename.
                (work/"image.dat").write_bytes(data)
                lines = _run(work, BIN/"link.exe", "/dump", "/nologo", "/headers", "/exports", "image.dat")
                required = {name for name, v in functions.items() if v["dll"] == dll}
                verify_exports(lines, dll, required)
                if dll in ("llama.dll", "ggml-base.dll"):
                    verify_stdio(_run(work, BIN/"link.exe", "/dump", "/nologo", "/imports", "image.dat"), dll)
                result[dll] = dict(sha256=sha(data), matched=len(required))
    return result


def digest(evidence):
    return sha(json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode())


def prove():
    """Offline measurement. The receipt contains no executable, user data or absolute paths."""
    guard()
    with tempfile.TemporaryDirectory(prefix="g1-abi-", dir=ROOT/"runtime") as tmp:
        work = Path(tmp)
        native, managed = probe(work)
        layouts, functions = compare(native, managed)
        libraries = exports(work, functions)
    evidence = dict(
        schema="g1-abi-v1", verdict="PASS", build="b12977", commit=COMMIT, archive_sha256=PUBLISHER,
        platform="windows-x64", convention="cdecl", model_calls=0, worker_entry_executed=False,
        header_sha256=HEADERS, sources=SOURCES, managed_probe_sha256=sha(MANAGED.encode("ascii")),
        tool_sha256={p.name: h for p, h in TOOLS.items()}, msvc=MSVC.name, windows_sdk=SDK_VERSION,
        layouts=layouts, functions=functions, libraries=libraries,
        logger="void(enum ggml_log_level, const char*, void*) -> Void(Int32, IntPtr, IntPtr)",
        constants=dict(LLAMA_SPLIT_MODE_NONE=0, LLAMA_LOAD_MODE_NONE=0, LLAMA_LAZY_MODE_OFF=0,
                       GGML_BACKEND_DEVICE_TYPE_CPU=0, GGML_TYPE_F32=0, GGML_STATUS_SUCCESS=0,
                       O_RDONLY=0, O_BINARY=32768),
    )
    return dict(evidence, proof_sha256=digest(evidence))


def formatted(result):
    return (json.dumps(result, sort_keys=True, indent=2)+"\n").encode()


def validate(raw):
    try:
        result = json.loads(raw)
        require(isinstance(result, dict) and formatted(result) == raw, "noncanonical ABI receipt")
        proof = result.pop("proof_sha256", None)
        require(digest(result) == proof == PROOF_SHA256 and result["verdict"] == "PASS" and
                result["commit"] == COMMIT and result["sources"] == SOURCES and
                result["header_sha256"] == HEADERS and result["archive_sha256"] == PUBLISHER and
                result["managed_probe_sha256"] == sha(MANAGED.encode("ascii")), "ABI receipt pin")
        return dict(result, proof_sha256=proof)
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise RuntimeError("malformed ABI receipt") from exc


def check():
    """Broker check of a pinned offline receipt and the exact worker/probe sources."""
    guard()
    try:
        sources()
        require(RECEIPT.resolve() == RECEIPT and RECEIPT.stat().st_size < 100000, "unsafe ABI receipt")
        return validate(RECEIPT.read_bytes().replace(b"\r\n", b"\n"))
    except OSError as exc:
        raise RuntimeError("unavailable ABI inputs") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prove", action="store_true", help="repeat both probes and compare with the pinned receipt")
    parser.add_argument("--write", action="store_true", help="create the receipt if absent after a full proof")
    options = parser.parse_args()
    if options.prove or options.write:
        fresh = formatted(prove())
        validate(fresh)
        if options.write and not RECEIPT.exists():
            require(RECEIPT.resolve() == RECEIPT, "indirect ABI receipt")
            with RECEIPT.open("xb") as out:
                out.write(fresh)
        require(formatted(check()) == fresh, "stored ABI proof disagrees with measurement")
    result = check()
    print("PASS", result["build"], result["proof_sha256"], "65 fields, 45 P/Invokes, 38 exports, one callback")
