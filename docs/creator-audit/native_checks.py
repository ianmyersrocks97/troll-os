"""Re-run the existing native file, playback and shortcut tests with the builder's Debian Python.
No package installation, capture devices, external network or write to the builder's tree.
"""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[1]
CAPTURE=Path("/mnt/d/outputs/hive-os-first-20261226/os-path")
PYTHON_SHA="889c603f0d17cb54060951bcf4c4f9b8c9ebd9e52b392c70209bbb9755d797d9"
LD_SHA="b2df024c2ba0a5885e975534a53531a4af5294a1427deb5518ceea2280e8fdd5"
TEST_SHA="39faf8e34c5021ed50426c8705e6b791725fd1e8adf18238a2e920de4e8d887a"

def check(cond,msg):
    if not cond:
        raise RuntimeError(msg)


def pinned(p,digest):
    check(p.is_file() and p.resolve()==p and hashlib.sha256(p.read_bytes()).hexdigest()==digest,
          "Review changed input: "+p.name)


def run():
    check(sys.platform=="linux" and os.getuid()!=0 and os.environ.get("WSL_DISTRO_NAME")=="hexgenie"
          and Path.home()==Path("/home/hexgenie") and sys.flags.isolated and sys.dont_write_bytecode,
          "Dedicated hexgenie user with -IB required")
    stage=Path((CAPTURE/"linux-stage-dir.txt").read_text().strip())
    check(stage.resolve()==stage and stage.parent==Path.home() and stage.name.startswith("hx-os-first-1226-native-")
          and stage.stat().st_uid==os.getuid() and not stage.stat().st_mode&0o077
          and (stage/".owner").read_text()=="hx/os-first-1226","Unexpected stage")
    usr=stage/"root/usr"
    arch=usr/"lib/x86_64-linux-gnu"
    loader=arch/"ld-linux-x86-64.so.2"
    python=usr/"bin/python3.13"
    deps=CAPTURE/"guard-test-only.zip"
    for p,h in ((python,PYTHON_SHA),(loader,LD_SHA),(deps,TEST_SHA)):
        pinned(p,h)
    ld=":".join(str(p) for p in [arch,arch/"blas",arch/"lapack",usr/"lib/llvm-19/lib",stage/"linker",
                                 arch/"pulseaudio",stage/"media-libs"])
    os.nice(12)
    with tempfile.TemporaryDirectory(prefix="hx-test-",dir="/dev/shm") as td:
        root=Path(td)
        with zipfile.ZipFile(deps) as z:
            for m in z.infolist():
                dst=root/"test_lib"/m.filename
                check(dst.suffix==".py" and dst.resolve().is_relative_to(root/"test_lib"),"Unexpected test dependency")
                dst.parent.mkdir(parents=True,exist_ok=True)
                with dst.open("xb") as out:
                    out.write(z.read(m))
        args=[str(loader),"--inhibit-cache","--library-path",ld]
        env=dict(HOME=td,PATH=td+"/empty",TMPDIR=td,LANG="C.UTF-8",XDG_CACHE_HOME=td,XDG_CONFIG_HOME=td,
            OTEL_SDK_DISABLED="true",HF_HUB_OFFLINE="1",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",
            NUMBA_CACHE_DIR=td,PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",CUDA_VISIBLE_DEVICES="-1",
            HEXGENIE_HOST_POLICY="1",DBOS_DISABLE_TRACING="true",OPENSSL_CONF="/dev/null",
            OPENSSL_MODULES=str(arch/"ossl-modules"))
        linked=subprocess.check_output(args+["--list",str(python)],env=env,cwd=root,text=True)
        check(all(str(stage) in line or "ld-linux-" in line for line in linked.splitlines() if " => " in line),
              "Mixed runtime")
        return subprocess.run(args+[str(python),"-IBS","-u",str(Path(__file__).resolve()),"--inside",
                              str(usr),str(root)],cwd=root,env=env,timeout=480).returncode


def inside(usr,root):
    check(Path(sys.prefix)==usr and sys.version_info[:2]==(3,13) and sys.flags.isolated and sys.dont_write_bytecode
          and Path.home()==Path.cwd()==root and root.parent==Path("/dev/shm") and root.name.startswith("hx-test-"),
          "Unexpected Python runtime")
    sys.path[:0]=map(str,(root/"test_lib",usr/"lib/hexgenie/vendor",PROJECT,usr/"lib/python3/dist-packages"))
    def restrict(event,args):
        if event in ("socket.connect","socket.bind","socket.sendto","socket.getaddrinfo","subprocess.Popen","os.system"):
            raise PermissionError("No network or subprocesses in this test")
        if event=="open" and isinstance(args[0],(str,bytes)):
            name=os.fsdecode(args[0])
            if (args[2] or 0)&(os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR|os.O_APPEND):
                if name!="/dev/null" and not Path(name).absolute().is_relative_to(root):
                    raise PermissionError("Writes confined to test directory")
    sys.addaudithook(restrict)
    import pytest,numpy,PIL
    print("Debian",sys.version.split()[0],"pytest",pytest.__version__,"numpy",numpy.__version__,"Pillow",PIL.__version__)
    base=PROJECT/"os-image/debian13_desktop"
    paths=[str(base/("test_native_"+k+".py")) for k in ("files","playback","shortcuts")]
    return pytest.main(["-q","-rs","--tb=short","-p","no:cacheprovider","--basetemp",str(root/"temp"),*paths])


if __name__=="__main__":
    if sys.argv[1:2]==["--inside"]:
        raise SystemExit(inside(*map(Path,sys.argv[2:])))
    raise SystemExit(run())
