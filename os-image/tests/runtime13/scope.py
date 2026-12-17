"""Bound the import claim, including optional missions and dynamic loading edges."""
import ast
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inputs as inp
from inputs import need
import trace13


def examine(files):
    closure = trace13.hive_trace(files)
    sources = {trace13.module(k.removeprefix(inp.APP)): data for k, data in files.items() if k.endswith(".py")}
    modules = set(sources)
    namespaces = {key.rpartition(".")[0] for key in modules if "." in key} - modules
    packages = {trace13.module(k.removeprefix(inp.APP)) for k in files if k.endswith("/__init__.py")}
    exports = {name + "." + node.id for name in packages for node in ast.walk(ast.parse(sources[name]))
               if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
    need("hive.__version__" in exports, "unexpected package exports")
    unresolved, globals_missing, dynamic, imports = {}, {}, set(), set()
    for owner, data in sorted(sources.items()):
        tree = ast.parse(data)
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                callee = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ""
                if callee in ("spec_from_file_location", "exec_module", "import_module", "__import__", "load_module"):
                    dynamic.add(owner)
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            wanted = trace13.imports(node, owner, owner in packages)
            if isinstance(node, ast.ImportFrom):
                wanted = wanted[1:] if wanted[0] in packages | namespaces else wanted[:1]
            imports.update(name.split(".")[0] for name in wanted)
            for name in wanted:
                if not name.startswith(("hive.", "scaffold.")) or name in modules or name in exports:
                    continue
                container = node
                while container in parents and not isinstance(container, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    container = parents[container]
                if isinstance(container, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    unresolved.setdefault(name, []).append(f"{owner}.{container.name}:{node.lineno}")
                else:
                    globals_missing.setdefault(name, []).append(f"{owner}:{node.lineno}")
    need(globals_missing == {"hive.cap_history": ["hive.goal_runner:12"],
                             "hive.capcontract": ["hive.goal_runner:13"]}
         and "hive.goal_runner" not in closure["worker_modules"], "missing eager module")
    need(len(unresolved) == 24 and sum(map(len, unresolved.values())) == 80
         and unresolved["scaffold.runner.resource_window"] == ["scaffold.durable.genie_workflow.execute:559"],
         "missing modules changed")
    need(dynamic == {"hive.goal_runner", "hive.orchestrator", "hive.pantheon_operator_adapter", "hive.run_ledger",
                     "hive.site_tools", "hive.source_workflow", "scaffold.durable.executor_bridge"},
         "dynamic import sites changed")
    worker = sources["scaffold.workspace.linux_genie"]
    workflow = sources["scaffold.durable.genie_workflow"]
    need(all(token in worker for token in (b'"pantheon.lexrank"', b'("run", "verify")', b'"subprocess.Popen"',
                                            b'"unapproved operator"', b'"pantheon_operator_adapter.py"',
                                            b'"pantheon_operators.py"')), "operator allowlist")
    need(all(token in workflow for token in (b"psutil.cpu_percent(", b"psutil.disk_usage(", b"psutil.virtual_memory(",
                                              b'check_recovery(folder / "dbos.sqlite", ticket)',
                                              b"DBOS.launch()", b"DBOS.destroy()")), "workflow boundary")
    need(b"hive.harness_adapter" in sources["hive.source_workflow"] and "hive.harness_adapter" not in modules,
         "dynamic mission scope")
    for path in ("scripts/resource_profile.py", "scripts/project_run.py", "scaffold/durable/executor_dependencies.json"):
        need(inp.APP + path not in files, "unexpected owner dependency")
    return dict(payload_sha256=closure["payload_sha256"], worker_external=closure["worker_external"],
                desktop_external=closure["desktop_external"], static_missing_in_functions=unresolved,
                outside_worker_missing_at_import=globals_missing,
                dynamic_loading_callers=sorted(dynamic), operator=["pantheon.lexrank.run", "pantheon.lexrank.verify"],
                workflow_lazy=closure["workflow_execute_lazy"], linux_executes_dbos=False,
                static_import_roots=sorted(imports), scope="AST only. Dynamic code paths and imports untested.")


if __name__ == "__main__":
    print(json.dumps(examine(inp.payload()), sort_keys=True, indent=2))
