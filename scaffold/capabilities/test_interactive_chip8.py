"""Compatibility, save integrity, STOP and real keyboard checks for HIVE-367."""
from collections import deque
import json
import os
from pathlib import Path

import pytest

from scaffold.capabilities import interactive_chip8 as chip
from scaffold.capabilities.execution import execute
from scaffold.capabilities.interactive import TOOLS
from scaffold.capabilities.media_base import digest
from scaffold.capabilities.media_language import ActionError, parse

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
GAME = next(t for t in TOOLS if t.number == 367)


def test_original_chip8_rom_pause_collision_and_complete_display():
    machine = chip._Chip8()
    assert len(machine.ram) == 4096 and machine.ram[0x200:0x320] == chip._CARTRIDGE
    assert machine.pc == 0x230 and machine.ram[machine.pc:machine.pc+2] == b"\xf2\x0a"
    assert machine.ticks == 24 and len(machine.screen) == 256
    assert machine.screen == chip._expected("")[-1]
    # Try every direction from each reachable cell. Include boundary hits,
    # collision rollbacks and a real path to the terminal frame.
    seen = {}
    queue = deque([""])
    while queue:
        path = queue.popleft()
        x, y, won, pixels = chip._expected(path)
        vm = chip._replay(path)
        assert vm.pc == 0x230 and vm.v[:2] == bytes((x, y)) and vm.v[7] == int(won)
        assert vm.screen == pixels
        if (x, y) not in seen:
            seen[x, y] = path
            if not won:
                queue.extend(path+key for key in "2468")
    assert len(seen) == 26 and len(seen[56, 0]) == len(chip.WIN) == 16
    winner = chip._replay(chip.WIN)
    assert (winner.ticks, winner.i, winner.v[7]) == (336, 0x318, 1)
    with pytest.raises(ValueError):
        winner.tap("2")


def test_chip8_cannot_execute_arbitrary_rom_or_restore_untrusted_ram(tmp_path):
    first = chip._save(chip._replay("466"), "466")
    save = tmp_path / "save.json"
    save.write_bytes(first)
    for settings in ({"rom": "game.ch8"}, {"game": "another"}, {"config": "custom"}, {"bios": "bios"},
                     {"ram": [0]}, {"pc": 0}, {"save": "../save.json"}, {"save": "save.json:stream"},
                     {"save": "game.ch8"}, {"keys": 2}, {"keys": "2220"}, {"keys": "8"*257},
                     {"keys": chip.WIN+"4"}, {"save": "save.json", "keys": "4"*254}):
        with pytest.raises((ValueError, FileNotFoundError)):
            GAME.run({**chip.CONFIG, **settings}, tmp_path)
        assert save.read_bytes() == first and list(tmp_path.iterdir()) == [save]
    for data in (b"{", b"null", b"[]", b" " * 4097, b'{"keys":"466","keys":"466"}',
                 first.replace(b'"pc":560', b'"pc":0'), first.replace(b'"keys":"466"', b'"keys":"266"'),
                 first.replace(b'"display":"', b'"display":"F'), first.replace(b'"registers":"', b'"registers":"F'),
                 first.replace(b'"rom_sha256":"', b'"rom_sha256":"F')):
        assert data != first
        save.write_bytes(data)
        with pytest.raises(ValueError):
            GAME.run({**chip.CONFIG, "save": save.name}, tmp_path)
        assert save.read_bytes() == data and list(tmp_path.iterdir()) == [save]


def test_lumen_relay_carries_state_across_two_jobs_and_detects_changed_outputs(tmp_path):
    start, end = tmp_path/"first", tmp_path/"next"
    start.mkdir()
    end.mkdir()
    prefix, suffix = chip.WIN[:7], chip.WIN[7:]
    inputs = {**chip.CONFIG, "keys": prefix}
    result = GAME.run(inputs, start)
    assert GAME.verify(inputs, result, start) and result["status"] == "playing"
    save = end/"lumen-save.json"
    original = (start/save.name).read_bytes()
    save.write_bytes(original)
    settings = {**chip.CONFIG, "save": save.name, "keys": suffix}
    finished = GAME.run(settings, end)
    assert GAME.verify(settings, finished, end) and finished["status"] == "won"
    assert save.read_bytes() == original and finished["files"] == ["lumen-relay.html", "lumen-next.json"]
    final = (end/"lumen-next.json").read_bytes()
    assert final == chip._save(chip._replay(chip.WIN), chip.WIN) and json.loads(final)["instructions"] == 336
    for name, tamper in [("lumen-next.json", original), ("lumen-relay.html", chip._page("666"))]:
        path = end/name
        before = path.read_bytes()
        path.write_bytes(tamper)
        finished["sha256"][name] = digest(path)
        assert not GAME.verify(settings, finished, end)
        path.write_bytes(before)
        finished["sha256"][name] = digest(path)
    assert GAME.verify(settings, finished, end)


def test_stop_interrupts_replay_before_outputs(tmp_path):
    count = 0
    def stop():
        nonlocal count
        count += 1
        return count > 90
    with pytest.raises(InterruptedError):
        execute(GAME, {**chip.CONFIG, "keys": "4"*256}, tmp_path, check=stop)
    assert count == 91 and not list(tmp_path.iterdir())


def test_chip8_language_routes_only_the_builtin_game_and_valid_save_selections():
    for prompt in ("TEE, play Lumen Relay", "Play a CHIP-8 game", "Start the chip eight game", "Emulate a legacy game"):
        assert parse(prompt, []) == (367, chip.CONFIG)
    for prompt in ("Resume my Lumen Relay save", "Play Lumen Relay from my save", "Load Lumen Relay using run.json"):
        assert parse(prompt, ["run.json"]) == (367, {**chip.CONFIG, "save": "run.json"})
    for prompt, names in [("Resume Lumen Relay", []), ("Play a chip-8 game from the web", []),
                          ("Emulate my legacy game", ["test.ch8"]), ("Open Lumen Relay", ["test.bmp", "test.json"]),
                          ("Resume Lumen Relay", ["one.json", "two.json"]), ("Load my CHIP-8 game", ["external.rom"])]:
        with pytest.raises(ActionError):
            parse(prompt, names)
    assert parse("Play a VR game", []) is None


# The package under test has no browser dependency. Only the isolated interaction
# check uses the existing pinned Playwright-core pack and a disposable profile.
_CHECK = r'''"use strict";
const {chromium}=require(process.argv[2]),assert=require("node:assert/strict"),fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({executablePath:process.argv[3],headless:true,chromiumSandbox:true,args:[
    "--disable-background-networking","--disable-gpu","--disable-extensions","--disable-sync",
    "--disable-component-update","--disable-default-apps","--host-resolver-rules=MAP * ~NOTFOUND"]});
 const requests=[],errors=[];
 try{
   const page=await browser.newPage({viewport:{width:360,height:800},offline:true,serviceWorkers:"block"});
   page.setDefaultTimeout(8000);
   page.on("pageerror",err=>errors.push(String(err)));
   await page.route("**/*",r=>{requests.push("attempted");return r.abort()});
   await page.setContent(fs.readFileSync("lumen-relay.html","utf8"));
   const steps=page.locator("#moves"),status=page.locator("#status"),hint=page.locator("#hint");
   const save=async()=>{
     const [file]=await Promise.all([page.waitForEvent("download",{timeout:30000}),page.locator("#save").click()]);
     assert.equal(file.suggestedFilename(),"lumen-save.json");
     const stream=await file.createReadStream(),parts=[];
     for await(const chunk of stream)parts.push(chunk);
     return Buffer.concat(parts).toString("utf8");
   };
   const load=async raw=>page.locator("#load").setInputFiles({name:"lumen-save.json",
         mimeType:"application/json",buffer:Buffer.from(raw)});
   assert.deepEqual(errors,[]);
   assert.equal(await steps.textContent(),"0 taps");
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   const start=await save();
   await page.keyboard.down("ArrowRight");
   await page.keyboard.down("ArrowRight");
   assert.equal(await steps.textContent(),"0 taps");
   await page.keyboard.up("ArrowRight");
   assert.equal(await steps.textContent(),"1 taps");
   await page.locator('[data-key="6"]').click();
   assert.equal(await steps.textContent(),"2 taps");
   assert.equal(await status.textContent(),"Column 2 / Row 4");
   await page.locator("#restart").click();
   assert.equal(await save(),start);
   for(const key of "wwwddd8")await page.keyboard.press(key);
   const mid=await save();
   assert.equal(JSON.parse(mid).keys,"2226668");
   await page.locator("#restart").click();
   await load(mid.replace('"pc":560','"pc":0'));
   await page.getByText(/failed verification/).waitFor();
   assert.equal(await save(),start);
   await load(mid);
   await page.getByText(/Save verified/).waitFor();
   assert.equal(await save(),mid);
   for(const key of "886666222")await page.keyboard.press(key);
   assert.equal(await status.textContent(),"Beacon lit");
   const won=await save();
   await page.keyboard.press("w");
   assert.equal(await save(),won);
   await page.locator("#restart").click();
   assert.equal(await save(),start);
   await page.setViewportSize({width:1024,height:720});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   assert.deepEqual(requests,[]);assert.deepEqual(errors,[]);
   process.stdout.write(JSON.stringify([start,mid,won]));
 }finally{await browser.close();}
})().catch(err=>{process.stderr.write(String(err));process.exitCode=1;});
'''


@pytest.mark.skipif(os.name!="nt", reason="Interaction test uses the admitted Windows Chrome pack.")
def test_browser_keydown_release_edited_save_restore_win_restart(tmp_path):
    from scaffold.capabilities.app_web import _MODULE_GUARD, _browser_command
    from scaffold.capabilities.buildkit import offline_env, isolated
    node = Path("C:/Program Files/nodejs/node.exe")
    chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    core = Path(os.getenv("CITY_ROOT", "C:/Repos/hexgenie-city"))/"node_modules/playwright-core"
    if not node.is_file() or not chrome.is_file() or not core.is_absolute() or not core.is_dir():
        pytest.skip("Installed Chrome/Node and the approved local Playwright pack are required for the UI test.")
    result = GAME.run(dict(chip.CONFIG), tmp_path)
    assert GAME.verify(dict(chip.CONFIG), result, tmp_path)
    command = _browser_command(tmp_path, tmp_path/"test.cjs")
    (tmp_path/"test.cjs").write_bytes((_MODULE_GUARD + _CHECK).encode())
    env = offline_env(tmp_path)
    for key, rel in (("HOME","home"), ("USERPROFILE","home"), ("LOCALAPPDATA","home/AppData/Local"),
                     ("APPDATA","home/AppData/Roaming"), ("TEMP","scratch"), ("TMP","scratch")):
        (tmp_path/rel).mkdir(parents=True,exist_ok=True)
        env[key] = str(tmp_path/rel)
    env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
    process = isolated(command, tmp_path, env, 120)
    assert process.returncode == 0, process.stderr[:600]
    snapshots = json.loads(process.stdout)
    assert snapshots == [chip._save(chip._replay(keys), keys).decode() for keys in ("", chip.WIN[:7], chip.WIN)]
