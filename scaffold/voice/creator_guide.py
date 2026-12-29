"""Opt-in, fixed vocabulary hints for the private Debian dictation pack.

Only a short-lived isolated Python process loads the native decoder. The
Coordinator checks its output again before offering an editable suggestion.
There is no request parser, command execution or permission grant here.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat
import sys

_LIB = Path("/usr/lib/x86_64-linux-gnu")
_MODEL = Path("/usr/share/pocketsphinx/model/en-us")
_LIBRARIES = {
    "libsphinxbase.so.3": "161d35cd30128e31f6caf59cdc0a3b26e55b2d121e0043d5152521aca1e8774f",
    "libpocketsphinx.so.3": "2ada8b4176f7c518612e60b67d26446ceaa5a516e3ef7c4d5d50ee55d00d93d1",
}
_LIMIT = 15 * 16000 * 2

# Fixed source only. No user text, paths, filenames or labels enter the grammar.
# Give negations and second actions their own paths so the decoder has other
# choices than forcing every utterance into a positive request. Other
# nouns let the recognizer return a near miss that the parent will refuse.
_GRAMMAR = b"""#JSGF V1.0;
grammar creative;
<digit> = one | two | three | four | five | six | seven | eight | nine;
<teen> = ten | eleven | twelve | thirteen | fourteen | fifteen | sixteen | seventeen | eighteen | nineteen;
<tens> = twenty | thirty | forty | fifty | sixty | seventy | eighty | ninety;
<small> = <digit> | <teen> | <tens> [<digit>];
<number> = <small> | (one | two | three | four | five | six | seven) hundred [[and] <small>];
<color> = blue | gold | yellow | red | white | purple | green | pink | orange | black | coral | lavender | crimson | violet | teal;
<view> = (two | three) (d | dimensional);
<flower> = [<view>] [<color>] (rose | road | robe | rope | roll | nose | pose | toast | house | bird | horse) [with <small> petals];
<scene> = [short] (game | film | video | movie) (of | with | about) a <flower>;
<sound> = [a | an | some] [gentle | dark | upbeat | dreamy] (music | instrumental | loop | song | beat | soundtrack) [at <number> beats per minute] [for <small> seconds];
<example> = (run | show) (an example of | a demo of) tool [number] <number>;
<veto> = [please] (stop | cancel | no | never | [i] (do not | don't) [want [you to]] | without | [do not] use | read [aloud] [the words] | could you | can you | (why | when | how) (do | can | would) i);
<extra> = (then | and | after | but | or) [then] (open | send | put | delete | post | show | print | run | start | publish | make | draw | create | save) [it | this | that];
<math> = (calculate | what is) <number> (plus | minus | times | divided by) <number>;
<app> = (open | launch) [the] (settings | files | terminal | text editor | system monitor | gesture lab);
<ask> = [please] (((create | make | draw) (a <flower> | a <scene> | <sound>)) | <example> | <math> | <app>);
public <request> = <ask> [<extra>] | <veto> [<ask>];
"""


# A separate grammar for short, explicitly requested desktop commands.
# Decode near misses, compound commands and vetoes too so they can be refused.
_DESKTOP = _GRAMMAR.split(b"<ask> =")[0] + b"""
<thing> = (photo | video | text | image | audio | code) editor | calculator | calendar | games | game | settings | files | downloads | documents | music | pictures | photos | browser | terminal | clock | tasks | messages | gallery | notes | camera | mail | weather | maps;
<ask> = [please] (show | open | start | close | find | launch | hide | delete | send) [me] [the | my] (<thing> | names | frames | trains | chains | flames | gains);
public <request> = <ask> [<extra>] | <veto> [<ask>];
"""
_APP = re.compile(r"(?:please )?(?:show|open|start|close|find|launch|hide) (?:me )?(?:(?:the|my) )?"
                  r"(?:(?:photo|video|text|image|audio|code) editor|calculator|calendar|games?|settings|files|"
                  r"downloads|documents|music|pictures|photos|browser|terminal|clock|tasks|messages|gallery|"
                  r"notes|camera|mail|weather|maps)")


def installed() -> bool:
    """The Coordinator also requires the verified image receipt, pack and active session."""
    try:
        for folder in (_LIB, *_LIB.parents):
            info = folder.lstat()
            if info.st_uid or info.st_mode & 0o022 or not stat.S_ISDIR(info.st_mode):
                return False
        for soname, digest in _LIBRARIES.items():
            alias, path = _LIB / soname, _LIB / (soname + ".0.0")
            link = alias.lstat()
            if link.st_uid or not stat.S_ISLNK(link.st_mode) or str(alias.readlink()) != path.name:
                return False
            info = path.lstat()
            if (info.st_uid or info.st_mode & 0o022 or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or not 0 < info.st_size <= 4 << 20 or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
                return False
        return True
    except OSError:
        return False


# Keep this check independent of the native decoder. An interrupted, corrupt or
# unsupported response cannot turn into a free-form prompt or a shortcut.
_SAY = r"(?:please )?"
_CREATE = _SAY + r"(?:make|create|draw) "
_COUNT = r"([a-z]+(?: [a-z]+){0,5})"
_FLOWER = re.compile(_CREATE + r"a (?:(?:short )?(?:game|film|movie|video) (?:about|with|of) a )?"
                    r"(?:(?:two|three) (?:d|dimensional) )?"
                    r"(?:(?:blue|gold|yellow|red|white|purple|green|pink|orange|black|coral|lavender|crimson|violet|teal) )?"
                    r"rose(?: with " + _COUNT + r" petals)?")
_MUSIC = re.compile(_CREATE + r"(?:(?:a|an|some) )?(?:(?:gentle|dark|upbeat|dreamy) )?"
                   r"(?:music|instrumental|loop|song|beat|soundtrack)(?: at " + _COUNT + r" beats per minute)?"
                   r"(?: for " + _COUNT + r" seconds)?")
_EXAMPLE = re.compile(_SAY + r"(?:run|show) (?:an example|a demo) of tool (?:number )?" + _COUNT)
_ARITHMETIC = re.compile(_SAY + r"(?:calculate|what is) " + _COUNT + r" (?:plus|minus|times|divided by) " + _COUNT)
_OPEN = re.compile(_SAY + r"(?:open|launch) (?:the )?(?:settings|files|terminal|text editor|system monitor|gesture lab)")


def suggestion(result: bytes, *, desktop=False) -> str:
    """Reject weak matches, extra actions and invalid settings. A match still needs human review."""
    words, score, frames = _candidate(result, desktop=desktop)
    if score < -17.5 * frames:
        raise ValueError("I couldn't match a guided request. Try Dictate or type it.")
    return words


def _candidate(result: bytes, *, desktop=False):
    """Parse a hypothesis. This alone is never enough to offer a transcript."""
    from scaffold.capabilities.media_language import spoken_integer
    retry = "I couldn't match a guided request. Try Dictate or type it."
    try:
        if type(result) is not bytes or not 0 < len(result) <= 512:
            raise ValueError
        response = json.loads(result)
        if type(response) is not list:
            raise ValueError
        words, score, frames = response
        # This is a conservative fit check for the pinned acoustic model,
        # not a probability or an authorization score.
        if (type(words) is not str or type(score) is not int or type(frames) is not int
                or not 12 <= frames <= 1550 or score >= 0):
            raise ValueError
        if desktop:
            if _APP.fullmatch(words):
                return words, score, frames
            raise ValueError
        if _OPEN.fullmatch(words):
            return words, score, frames
        for pattern, bounds in ((_FLOWER, ((5, 36),)), (_MUSIC, ((45, 200), (2, 90))),
                                (_EXAMPLE, ((1, 720),)), (_ARITHMETIC, ((1, 799), (1, 799)))):
            match = pattern.fullmatch(words)
            if match and all(word is None or low <= spoken_integer(word) <= high
                             for word, (low, high) in zip(match.groups(), bounds, strict=True)):
                return words, score, frames
    except (TypeError, ValueError, RecursionError):
        pass
    raise ValueError(retry)


def _decode(pcm, *, desktop=False):
    import ctypes as c

    if not pcm or len(pcm) > _LIMIT or len(pcm) % 2 or not installed():
        raise ValueError
    base, lib = (c.CDLL(str(_LIB / (name + ".0.0"))) for name in _LIBRARIES)
    ptr, string, integer = c.c_void_p, c.c_char_p, c.c_int

    def bind(obj, name, result, *args):
        fn = getattr(obj, name)
        fn.restype, fn.argtypes = result, args
        return fn

    options = [b"sphinx", b"-hmm", bytes(_MODEL / "en-us"), b"-dict", bytes(_MODEL / "cmudict-en-us.dict"),
               b"-samprate", b"16000", b"-logfn", b"/dev/null"]
    argv = (string * len(options))(*options)
    parse = bind(base, "cmd_ln_parse_r", ptr, ptr, ptr, integer, c.POINTER(string), integer)
    config = parse(None, bind(lib, "ps_args", ptr)(), len(options), argv, 1)
    if not config:
        raise ValueError
    decoder = None
    try:
        decoder = bind(lib, "ps_init", ptr, ptr)(config)
        if not decoder:
            raise ValueError
        set_grammar = bind(lib, "ps_set_jsgf_string", integer, ptr, string, string)
        select = bind(lib, "ps_set_search", integer, ptr, string)
        begin = bind(lib, "ps_start_utt", integer, ptr)
        consume = bind(lib, "ps_process_raw", integer, ptr, ptr, c.c_size_t, integer, integer)
        finish = bind(lib, "ps_end_utt", integer, ptr)
        if (set_grammar(decoder, b"creator", _DESKTOP if desktop else _GRAMMAR) != 0 or select(decoder, b"creator") != 0
                or begin(decoder) != 0 or consume(decoder, c.create_string_buffer(pcm), len(pcm)//2, 0, 1) < 0
                or finish(decoder) != 0):
            raise ValueError
        score = integer()
        text = bind(lib, "ps_get_hyp", string, ptr, c.POINTER(integer))(decoder, c.byref(score))
        frames = bind(lib, "ps_get_n_frames", integer, ptr)(decoder)
        return (text or b"").decode("ascii"), score.value, frames
    finally:
        if decoder:
            bind(lib, "ps_free", integer, ptr)(decoder)
        bind(base, "cmd_ln_free_r", integer, ptr)(config)


if __name__ == "__main__":
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    if sys.argv[1:] not in ([], ["desktop"]) or not sys.flags.isolated or not sys.flags.no_site:
        sys.exit(2)
    try:
        print(json.dumps(_decode(sys.stdin.buffer.read(_LIMIT + 1), desktop=len(sys.argv) == 2)))
    except Exception:
        sys.exit(1)
