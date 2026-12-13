"""Strict single-source unified diff and small pure-function safety boundary.

Candidate code executes ONLY in Inspect's digest-pinned Docker sandbox. Host checks
parse patches and validate trusted fixture sources; they never exec model output.
"""
import ast, re

class Rejected(ValueError): pass

def apply_patch(original, patch):
    if not isinstance(patch, str) or len(patch) > 50000:
        raise Rejected('patch must be bounded text')
    if patch.startswith('```diff\n') and patch.endswith('\n```'):
        patch = patch[8:-4]
    lines = patch.splitlines(keepends=True)
    if len(lines) < 3 or lines[0].strip() != '--- a/module.py' or lines[1].strip() != '+++ b/module.py':
        raise Rejected('only module.py can change; tests and paths are protected')
    src = original.splitlines(keepends=True); out=[]; cursor=0; i=2; hunks=0
    while i < len(lines):
        m=re.fullmatch(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?:[^\n]*)\n?',lines[i])
        if not m: raise Rejected('malformed hunk header')
        start=int(m[1])-1; old_n=int(m[2] or 1); new_start=int(m[3])-1; new_n=int(m[4] or 1)
        if start < cursor or start > len(src): raise Rejected('overlapping or out-of-range hunk')
        out.extend(src[cursor:start]); cursor=start
        if new_start != len(out): raise Rejected('new hunk position inconsistent')
        i+=1; old_seen=new_seen=0
        while i<len(lines) and not lines[i].startswith('@@ '):
            line=lines[i]
            if line[:1] not in (' ', '+', '-') or not line.endswith('\n'):
                raise Rejected('malformed hunk line')
            if line[0] in (' ','-'):
                if cursor>=len(src) or src[cursor] != line[1:]: raise Rejected('patch context mismatch')
                cursor+=1; old_seen+=1
            if line[0] in (' ','+'): out.append(line[1:]); new_seen+=1
            i+=1
        if (old_seen,new_seen)!=(old_n,new_n): raise Rejected('hunk line counts inconsistent')
        hunks+=1
    if not hunks: raise Rejected('empty patch')
    out.extend(src[cursor:]); changed=''.join(out)
    if changed==original: raise Rejected('no source change')
    validate_source(changed)
    return changed

def validate_source(source):
    try: tree=ast.parse(source)
    except (SyntaxError,ValueError) as e: raise Rejected('invalid Python') from e
    safe_calls={'abs','all','any','bool','dict','enumerate','float','int','len','list','max','min','range','reversed','round','set','sorted','str','sum','tuple','zip'}
    safe_methods={'append','count','endswith','get','index','isalnum','isdigit','join','lower','replace','split','startswith','strip','upper','values'}
    if not tree.body or any(not isinstance(x,ast.FunctionDef) for x in tree.body):
        raise Rejected('only pure function definitions allowed')
    names={x.name for x in tree.body}
    for node in ast.walk(tree):
        if isinstance(node,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal,ast.ClassDef,ast.AsyncFunctionDef,ast.With,ast.Try,ast.Raise,ast.Delete)):
            raise Rejected('side-effectful syntax forbidden')
        if isinstance(node,ast.FunctionDef) and (node.decorator_list or node.args.defaults or node.args.kw_defaults):
            raise Rejected('decorators/default expressions forbidden')
        if isinstance(node,ast.Attribute) and node.attr not in safe_methods:
            raise Rejected('unsafe attribute')
        if isinstance(node,ast.Name) and (node.id.startswith('__') or node.id in {'open','eval','exec','compile','globals','locals','getattr','setattr','__import__','input','breakpoint'}):
            raise Rejected('unsafe name')
        if isinstance(node,ast.Call):
            if isinstance(node.func,ast.Name) and node.func.id not in safe_calls|names:
                raise Rejected('unsafe call')
            if not isinstance(node.func,(ast.Name,ast.Attribute)):
                raise Rejected('indirect call forbidden')
    return tree

def test_script(cases):
    """Trusted tests for candidate module; each run gets a fresh Python interpreter."""
    return ('import module\n' + ''.join(f'assert module.solve(*{c["args"]!r}) == {c["expected"]!r}, "case-{i}"\n' for i,c in enumerate(cases)))
