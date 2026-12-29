"""Use the repository-pinned Android shell and offline toolchain with no keys, signing, install or device."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import zipfile

from .app_base import application_pack, checksum, config, emit, spec
from .buildkit import isolated, offline_env
from .core import Blocked, confined
from .media_base import digest, source
from .platform_base import approved, report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SPECS={
    205:(("build a native android app","compile the offline android example"),"Unsigned API 35 APK from the reviewed HIVE offline receipt activity only. Requires the pinned local Windows SDK and JDK. No Gradle, signing, device or emulator."),
    206:(("run an android emulator",),"Trollie needs a configured Android virtual device (AVD) and permission to launch it. For a browser app without an emulator, say 'Demo of tool 188'."),
    207:(("inspect an offline apk","check android app metadata"),"Offline inspection of the approved HIVE receipt APK against the pinned native build. No signing, installation, device logs or launch."),
    208:(("package a web calculator for android","convert a web utility to an apk"),"Wrap a matching, unmodified HIVE scale page in the approved API 35 permission-free shell. Windows pinned SDK and JDK only. Unsigned and uninstalled."),
    218:(("convert a game to an android app","package a game forge apk"),"Local Game Forge grid project in the reviewed API 35 Android shell. Requires pinned Windows SDK and JDK. Unsigned. Game logic is tested separately from Android."),
}

# Subset of scaffold/interface/android-local/build.py. Deliberately exclude signing tools.
SDK=Path("D:/Tools/Android")
TOOLS_DIR=SDK/"build-tools/36.0.0"
JDK=Path("D:/Tools/android-dance/jdk-17.0.20.1+1")
PLATFORM=SDK/"platforms/android-35/android.jar"
AAPT=TOOLS_DIR/"aapt.exe"
AAPT2=TOOLS_DIR/"aapt2.exe"
ALIGN=TOOLS_DIR/"zipalign.exe"
D8=TOOLS_DIR/"lib/d8.jar"
LAMBDA=TOOLS_DIR/"core-lambda-stubs.jar"
JAVA=JDK/"bin/java.exe"
JAVAC=JDK/"bin/javac.exe"
PINNED={
    PLATFORM:"4566663c3876e022b4fa4ced8c8697c4ab1688267f090114fd92d027b32e619b",
    AAPT:"c528418af0c5152650d9532485f371e8eed98e1436d1ab1a197580b97917b561",
    AAPT2:"babf3122e515ddb954c5ac4669e085ce990536c035e3072de30127bddd6e3608",
    ALIGN:"c503c7da88bd4f6cddbcc8d3febd41e1e5022a525147f05f8caf4602353409c0",
    LAMBDA:"2feb8df434cae3218ed9ffe9bae01ddec101d1dc5e12824c4209f61e283e0d3d",
    D8:"4097ff9c46c185c6e7214da7fe9b1befb5adeea5cc9ca349270e0249904f9240",
    JAVA:"1977f302375adbb920d41dac65c7e22eb9c2ed8e1e8d6258964154ff16f14406",
    JAVAC:"9c71eee841aeebb723bfc2cceca7d72c6c1988fb679402f4123aa4d0e86aa549",
    JDK/"lib/modules":"a587ac5c7c093f0b17fb940d0bf46aca152c6013449a485538d43f136f5b92a8",
}
REPO=Path(__file__).resolve().parents[1]
NATIVE={
    "android/AndroidManifest.xml":"9801696516d708c69708ebcc6eb96f65973b94a22e7e8e881245f4bc51db9648",
    "android/HandoffActivity.java":"ac8b719250bc0da01f72b846f569541b065aaaa473a753c27b6e081631caf35b",
    "android/HandoffClient.java":"b17457fb7b55c92cef5160b277a524cb3eba8b017235466459efed9886903ec4",
    "android/OfflineDemo.java":"d65f834a5dfd1d532ad20945882aabe80da3e9ed97b06b16b6252f47e621f4e9",
    "android/AndroidJournal.java":"021e3be564a412009b354e306b7dfd7ddfcebaeb6bedbe29b8f7fc2632ca3e19",
    "android/PairedReceipt.java":"9838b404d1bd45dbf0f762e1371ce77ee2f2f94c1a6f1972f68a880610cc5a69",
    "creative/w28-event.json":"564a98d5361b5c6daf8c4772e230122c342020a85722c2e5a57617669b7993bd",
}
WEB={
    "interface/android-local/AndroidManifest.xml":"9887409dc9da7fbd0990dd234e41d444459f23ad4f4b9634cdaaba9c074ddcd7",
    "interface/android-local/DeskActivity.java":"a217ba54bbe9cb2d70a82dfe5ec34fda04d308622d193e5f69e4a74e3aecbf0f",
    "interface/android-local/res/xml/deny_transfer.xml":"b601a7867fd83d8e150122008c056ec800610357d46f2a9fb6a1dd0811707eba",
}
WEB_COMPONENTS={
    "AndroidManifest.xml":"083b6ed9e1eb8462c9be85e5ed0e449d45d2fe3237d7276bcb89c101e6a10e6b",
    "res/xml/deny_transfer.xml":"757f2049fb0d70af338a3e505fca6fa81f3f5bf62bf313ca34d75a64b7a3cd1e",
    "resources.arsc":"d605368663b4e8ff6c039242940a5bdffa73cad99492477917717d34c6b19bb7",
    "classes.dex":"8d54bc32ae351446639f2167de011b752197dd3d7e1e4fff1acd4d62821fab24",
}
NATIVE_COMPONENTS={
    "AndroidManifest.xml":"cd52dabe5ddf4536200dda5549886cab1ccc0597d873e020b1a85e627962d94c",
    "resources.arsc":"1fa3cb291285348ec1b33c85e7317d989467707f4791c4e5302f2d312d1e18c8",
    "classes.dex":"c39d4fbcce679879e09e4e8aa80ef04ed9ba2725e423986c68c6d3f1352b7127",
}
ASSET="assets/HexGenieOS.html"
NATIVE_PACKAGE="org.hexgenie.hive.offline"
WEB_PACKAGE="dev.hexgenie.offlineproof"


def _prepare(scratch,native):
    if os.name!="nt":
        raise Blocked("This proof requires the pinned Windows SDK 36.0.0, Android 35 and JDK 17.")
    for file,pin in PINNED.items():
        if not file.is_file() or file.is_symlink() or digest(file)!=pin:
            raise Blocked(f"The reviewed Android toolchain is missing or changed at {file.name}.")
    for key,pin in (NATIVE if native else WEB).items():
        source_path=REPO/key
        if not source_path.is_file() or source_path.is_symlink():
            raise Blocked("The reviewed Android source package is unavailable.")
        raw=source_path.read_bytes().replace(b"\r\n",b"\n")
        if checksum(raw)!=pin:
            raise Blocked("The approved Android template changed and needs independent review.")
        if key.endswith("w28-event.json"):
            row=json.loads(raw)
            if (not re.fullmatch("wo-[a-f0-9]{16}",row["job"]) or not re.fullmatch("[a-f0-9]{64}",row["artifact"])
                    or row["state"]!="ACCEPTED" or row["withdrawn_after_test"] is not True):
                raise ValueError("The fixed synthetic W28 reference is invalid.")
            text=('package org.hexgenie.hive;\nfinal class W28Receipt {\n'
                  '    static final String JOB = "'+row["job"]+'";\n'
                  '    static final String RESULT = "'+row["artifact"]+'";\n}\n')
            (scratch/"W28Receipt.java").write_bytes(text.encode("ascii"))
        elif key.endswith("deny_transfer.xml"):
            (scratch/"res/xml").mkdir(parents=True)
            (scratch/"res/xml/deny_transfer.xml").write_bytes(raw)
        else:
            (scratch/source_path.name).write_bytes(raw)


def _compile(scratch,html):
    native=html is None
    _prepare(scratch,native)
    env=offline_env(scratch)
    def run(*args):
        child=isolated(args,scratch,env,120)
        if child.returncode:
            raise Blocked(f"The pinned Android tool {Path(args[0]).name} failed with exit {child.returncode}.")
        return child.stdout
    classes,dex,assets=(scratch/name for name in ("classes","dex","assets"))
    for directory in (classes,dex,assets):
        directory.mkdir()
    base=scratch/"base.apk"
    aligned=scratch/"aligned.apk"
    resources=scratch/"compiled.zip"
    link=[AAPT2,"link","-I",PLATFORM,"--manifest",scratch/"AndroidManifest.xml"]
    if native:
        run(*link,"-o",base)
    else:
        if not 0<len(html)<=8<<20:
            raise ValueError("The Android template has no page or exceeds the size limit.")
        (scratch/ASSET).write_bytes(html)
        run(AAPT2,"compile","--dir",scratch/"res","-o",resources)
        run(*link,"-A",assets,"-o",base,resources)
    run(JAVAC,"-J-Duser.home="+str(scratch),"-J-Djava.io.tmpdir="+str(scratch),"-J-XX:-UsePerfData",
        "-J-XX:ActiveProcessorCount=2","-encoding","UTF-8","-proc:none","-source","8","-target","8",
        "-bootclasspath",os.pathsep.join(map(str,(LAMBDA,PLATFORM))),"-d",classes,*sorted(scratch.glob("*.java")))
    run(JAVA,"-Duser.home="+str(scratch),"-Djava.io.tmpdir="+str(scratch),"-Duser.language=en","-Duser.country=US",
        "-XX:ActiveProcessorCount=2","-XX:-UsePerfData","-cp",D8,"com.android.tools.r8.D8","--min-api","26",
        "--lib",PLATFORM,"--output",dex,*sorted(classes.rglob("*.class")))
    with zipfile.ZipFile(base,"a") as package:
        package.writestr(zipfile.ZipInfo("classes.dex"),(dex/"classes.dex").read_bytes())
    run(ALIGN,"-P","16","4",base,aligned)
    run(ALIGN,"-c","-P","16","4",aligned)
    badging=run(AAPT,"dump","badging",aligned).decode("utf-8")
    package=NATIVE_PACKAGE if native else WEB_PACKAGE
    activity="org.hexgenie.hive.HandoffActivity" if native else WEB_PACKAGE+".DeskActivity"
    if (f"package: name='{package}'" not in badging or "sdkVersion:'26'" not in badging or
            "targetSdkVersion:'35'" not in badging or "uses-permission" in badging or
            f"launchable-activity: name='{activity}'" not in badging or "versionCode='1'" not in badging):
        raise ValueError("The compiled Android identity, launcher, permissions or API levels differ from the approved template.")
    inventory=_check_apk(aligned,html)
    result={"package":package,"activity":activity,"version_code":1,"min_api":26,"target_api":35,"components":inventory,
            "sha256":digest(aligned),"permissions":[],"alignment_checked":True,"signed":False,"installed":False,"launched":False}
    return aligned.read_bytes(),result


def _check_apk(path,html):
    with zipfile.ZipFile(path) as package:
        names=package.namelist()
        if len(names)!=len(set(names)) or len(names)>5 or any(i.file_size>8<<20 for i in package.infolist()):
            raise ValueError("Unexpected package layout.")
        if html is not None:
            if set(names)!={ASSET,*WEB_COMPONENTS} or package.read(ASSET)!=html:
                raise ValueError("The packaged web page did not match its approved input.")
            if any(checksum(package.read(name))!=pin for name,pin in WEB_COMPONENTS.items()):
                raise ValueError("The Android shell no longer matches its independently pinned build.")
        elif set(names)!=set(NATIVE_COMPONENTS) or any(checksum(package.read(k))!=v for k,v in NATIVE_COMPONENTS.items()):
            raise ValueError("The native Android components differ from the pinned build.")
        if not package.read("classes.dex").startswith(b"dex\n") or package.testzip() is not None:
            raise ValueError("The compiled APK is corrupt.")
        return {name:checksum(package.read(name)) for name in names}


def _web_input(n,data,root):
    if n==208:
        from .app_web import utility_page
        html=utility_page(config(data)).encode()
        if source(root,data.get("page"),(".html",),1<<20).read_bytes()!=html:
            raise ValueError("Use the unmodified HIVE mobile page matching the declared formula.")
        return html
    if n==218:
        from scaffold.game_forge import STRICT_GAME_CSP,build_html_game
        from .interactive_games import load_game,regression
        game=load_game(root,data.get("project"))
        regression(game)
        html,_=build_html_game(game)
        if STRICT_GAME_CSP not in html:
            raise ValueError("The generated game needs a local-only content policy.")
        return html.encode("utf-8")
    return None


def _build(html,root):
    with tempfile.TemporaryDirectory(dir=root,prefix=".apk-") as tmp:
        return _compile(Path(tmp).resolve(),html)


def run(n,data,root):
    if n==206:
        raise Blocked(SPECS[n][1])
    approved(data)
    if data.get("api")!=35 or data.get("unsigned") is not True:
        raise Blocked("Only unsigned local API 35 test artifacts are available.")
    if n in (205,207) and data.get("preset")!="offline-receipt":
        raise ValueError("Use the reviewed HIVE offline receipt preset.")
    html=_web_input(n,data,root)
    if n==207:
        candidate=source(root,data.get("apk"),(".apk",),4<<20)
        reference,metadata=_build(None,root)
        if candidate.read_bytes()!=reference:
            raise ValueError("The candidate does not match the reviewed, locally compiled offline APK.")
        return report(root,{**metadata,"inspected":True,"device_logs":False})
    payload,metadata=_build(html,root)
    name={205:"offline-receipt",208:"scale",218:"game"}[n]+"-unsigned.apk"
    return report(root,metadata,emit(root,name,payload))


def example(n,root):
    common={"api":35,"unsigned":True,"authorized":True}
    if n==206:
        return {"mode":"availability"}
    if n==208:
        from .app_web import utility_page
        profile=spec()
        return {**common,**profile,"page":emit(root,"mobile.html",utility_page(config(profile)))}
    if n==218:
        from .interactive_games import sample
        return {**common,"project":sample(root)}
    if n==207:
        payload,_=_build(None,root)
        common["apk"]=emit(root,"input.apk",payload)
    return {**common,"preset":"offline-receipt"}


def verify(n,d,b,files,root):
    if n==206:
        return False
    html=_web_input(n,d,root)
    if n==207:
        if files or not b["inspected"] or b["device_logs"]:
            return False
        path=confined(root,d["apk"])
    else:
        if len(files)!=1 or not files[0].endswith("-unsigned.apk"):
            return False
        path=confined(root,files[0])
    return (b["sha256"]==digest(path) and b["components"]==_check_apk(path,html)
            and b["version_code"]==1 and b["min_api"]==26 and b["target_api"]==35 and b["permissions"]==[]
            and b["package"]==(NATIVE_PACKAGE if html is None else WEB_PACKAGE)
            and b["activity"]==("org.hexgenie.hive.HandoffActivity" if html is None else WEB_PACKAGE+".DeskActivity")
            and b["alignment_checked"] and not b["signed"] and not b["installed"] and not b["launched"])


TOOLS=application_pack(SPECS,run,example,verify)
