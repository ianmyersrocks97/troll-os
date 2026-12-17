"""Extract the audited two-message branch from the pinned AST. Never execute Jinja."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify import OUT, TEMPLATE, QUESTION, sha, require
from g1_upstream import get_bytes, PINS


def derive():
    import jinja2
    import tokenizers
    require(jinja2.__version__ == '3.1.6' and tokenizers.__version__ == '0.23.3', 'version')
    repo = 'Nanbeige/Nanbeige4.3-3B'
    settings = json.loads(get_bytes(repo, 'tokenizer_config.json'))
    source = settings['chat_template']
    require(sha(source.encode()) == TEMPLATE and source.encode() == (OUT / 'nanbeige.jinja').read_bytes(), 'official template')
    require(settings['bos_token'] == '<|im_start|>', 'BOS')
    ast = jinja2.Environment().parse(source)
    sections = {node.lineno: node for node in ast.find_all(jinja2.nodes.Output)}
    # Audited no-tools, plain strings, explicit system, user, generation prompt,
    # enable_thinking=False. Resolve only literal text nodes at pinned lines.
    def parts(line):
        return [item.value for item in sections[line].find_all(jinja2.nodes.Const)]
    start, idx, end = parts(59)
    bos, role, default, newline, eos, suffix = parts(178)
    require(idx == 0 and bos == settings['bos_token'] and eos == settings['eos_token']
            and role == 'role' and default == '', 'template sections')
    assistant, = parts(183)
    thinking_off, = parts(186)
    prompt = (start + 'Answer briefly.' + end + bos + 'user' + newline + QUESTION
              + eos + suffix + assistant + thinking_off)
    require(sha(prompt.encode()) == '68a3809652fe0e62217b9b02b1681fefeeec30dd43d790ba124e4f6849da18ca',
            'fixture render mismatch')
    raw = get_bytes(repo, 'tokenizer.json')
    encoder = tokenizers.Tokenizer.from_str(raw.decode())
    ids = encoder.encode(prompt, add_special_tokens=False).ids
    require(len(ids) == 36 and ids[:2] == [166100,8481] and all(0 <= i < 166107 for i in ids), 'official ids')
    return dict(template=TEMPLATE, tokenizer=sha(raw), revision=PINS[repo][0], text=prompt, ids=ids)


if __name__ == '__main__':
    result = derive()
    data = json.dumps(result, sort_keys=True, separators=(',', ':')).encode()
    (OUT / 'official-prompt.json').write_bytes(data)
    print(sha(data), len(result['ids']), result['ids'][:2])

