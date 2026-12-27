"""Bootstrap a completely fresh interpreter without either optional CAD library."""
from pathlib import Path
import subprocess
import sys
import textwrap


def test_office_and_coordinator_without_mesh_libraries(tmp_path):
    code = """
        import sys
        from pathlib import Path
        sys.modules['manifold3d'] = None
        sys.modules['trimesh'] = None
        from fastapi.testclient import TestClient
        from scaffold.coordinator.operation_intent import prepare, run
        from scaffold.capabilities.productivity_base import cents
        from scaffold.coordinator.server import create_app
        assert cents(347) == 347
        root = Path(sys.argv[1])
        text = 'TEE, Create a Word document titled "Flowers" containing "Roses."'
        request = prepare(text, {})['params']
        assert request['key'] == 'HIVE-042'
        assert request['arguments']['title'] == 'Flowers'
        assert request['arguments']['text'] == 'Roses.'
        assert prepare('Make a PDF titled "Valley": "Check labels."', {})['params']['key'] == 'HIVE-043'
        doc = run(request, root, lambda: False)
        assert doc.read_bytes().startswith(b'PK')
        token = 'ee' * 30
        app = create_app(root / 'state', token=token, use_dbos=False)
        with TestClient(app, base_url='http://127.0.0.1:8765', headers={'X-HG-Token':token}) as c:
            assert c.post('/api/factory/mesh', json={}).status_code == 503
            assert c.get('/api/f16/3d/status').status_code == 503
            proposal = c.post('/api/comp/intent/plan', json={'text': text})
            assert proposal.status_code == 200, proposal.text
            assert 'HIVE-042' in proposal.text and 'Flowers' not in proposal.text
    """
    subprocess.run([sys.executable, "-B", "-c", textwrap.dedent(code), str(tmp_path)],
                   check=True, cwd=Path(__file__).resolve().parents[2], timeout=120)


def test_path_checks_match_the_frozen_adapter():
    import ast
    from scaffold.adapters_factory import media_paths
    path = Path(media_paths.__file__)
    def definitions(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        return {node.name: ast.dump(node) for node in tree.body if isinstance(node, ast.FunctionDef)}
    pinned = definitions(path.with_name("media_3d.py"))
    for name, tree in definitions(path).items():
        assert tree == pinned[name], name
