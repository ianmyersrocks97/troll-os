"""VERIFY-owned fixture loading; canary fields never enter samples or logs."""
import json, os
from pathlib import Path

def data_dir(suite, split, here):
    if split not in ('dev', 'holdout'):
        raise ValueError('split must be dev or holdout')
    if split == 'dev':
        return Path(here) / 'data'
    root = os.environ.get('HIVE_HOLDOUT_DIR')
    if not root:
        raise RuntimeError('Holdout requires VERIFY-only HIVE_HOLDOUT_DIR')
    path = Path(root).resolve()
    if path.name != suite:
        path /= suite
    code = Path(__file__).resolve().parent.parent
    if path == code or code in path.parents:
        raise RuntimeError('Holdout cannot be inside the code worktree')
    return path

def records(suite, split, here):
    root = data_dir(suite, split, here)
    return [(p, json.loads(p.read_text(encoding='utf-8'))) for p in sorted(root.glob('*/case.json'))]

def case(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))
