"""Source-only dependency analysis. Never import or evaluate a payload or wheel."""
import ast
from collections import defaultdict
from importlib.util import resolve_name
from pathlib import Path
import sys

import inputs as inp
from inputs import need

INVENTORY = "b4d9bc63e51a3a83eb41ff6f84621624db7ff0e0948472d3f36d7d30aa991c20"
RESOURCE = "360128a063167f853cb791f1b396b7482cc135f253b056bb59e4c7a89fdecfc1"
RUNTIME_MODULES = ("click", "croniter", "dateutil", "dbos", "greenlet", "psycopg", "psycopg_binary",
                   "six", "sqlalchemy", "typing_extensions", "yaml")


def module(path):
    base = path.removeprefix("src/").removesuffix(".py")
    return base.removesuffix("/__init__").replace("/", ".")


def imports(node, owner, package):
    if isinstance(node, ast.Import):
        return [x.name for x in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    base = node.module or ""
    if node.level:
        base = resolve_name("." * node.level + base, owner if package else owner.rpartition(".")[0])
    return [base] + [base + "." + x.name for x in node.names if x.name != "*"]


def reachable(graph, entries):
    """Straight-line module imports only. Include parents of dotted modules."""
    outside, found, todo = set(), set(), list(entries)
    while todo:
        name = todo.pop()
        if name in found:
            continue
        need(name in graph, "missing entry " + name)
        found.add(name)
        for child in graph[name]:
            if child == "linux_genie" or child.startswith("linux_genie."):
                child = "scaffold.workspace." + child
            parts = child.split(".")
            if parts[0] in sys.stdlib_module_names:
                continue
            present = {".".join(parts[:i]) for i in range(1, len(parts) + 1)} & graph.keys()
            if present:
                todo.extend(sorted(present - found))
            elif not any(known.startswith(child + ".") for known in graph):
                outside.add(parts[0])
    return sorted(found), sorted(outside)


def graph_row(tree, name, package):
    return {x for node in tree.body for x in imports(node, name, package)}


def hive_trace(files):
    pins = {path: inp.sha(data) for path, data in files.items()}
    need(inp.sha(inp.canonical(pins).rstrip(b"\n")) == INVENTORY, "product inventory")
    graph, external, lazy, operator = {}, defaultdict(set), set(), set()
    for path, data in sorted(files.items()):
        if not path.endswith(".py"):
            continue
        rel = path.removeprefix(inp.APP)
        name, package = module(rel), rel.endswith("/__init__.py")
        tree = ast.parse(data)
        graph[name] = graph_row(tree, name, package)
        for node in ast.walk(tree):
            for target in imports(node, name, package):
                top = target.split(".")[0]
                if top not in sys.stdlib_module_names and top not in ("hive", "scaffold", "linux_genie"):
                    external[top].add(name)
                if name in ("hive.pantheon_operator_adapter", "hive.pantheon_operators"):
                    operator.add(top)
            if name == "scaffold.durable.genie_workflow" and isinstance(node, ast.FunctionDef) and node.name == "execute":
                for statement in ast.walk(node):
                    lazy.update(imports(statement, name, package))
        if name == "scaffold.workspace.linux_genie":
            need(b'dbos="not_run"' in data and b'HIVE_RESOURCE_FIXTURE="1"' in data and
                 b"from scaffold.durable.linux_journey import connect" in data, "worker scope")
        if name == "scaffold.durable.linux_journey":
            need(b"wf.execute(" not in data and b"self.commit(" in data and b"self.rank(" in data, "Linux journey")
    need(len(graph) == 74 and set(external) == {"dbos", "yaml", "psutil", "gi"}
         and len(external["yaml"]) == 5 and external["psutil"] == external["dbos"] ==
         {"scaffold.durable.genie_workflow"} and external["gi"] == {"scaffold.workspace.linux_pantheon"},
         "HIVE external import inventory")
    need(operator <= sys.stdlib_module_names, "lexrank adapter dependencies")
    required = {"dbos.DBOS", "dbos.SetWorkflowID", "dbos._serialization.DBOSPortableJSON", "psutil",
                "scaffold.runner.resource_window.FLOORS", "scaffold.runner.resource_window.CEILINGS"}
    need(required <= lazy and "scaffold.runner.resource_window" not in graph, "DBOS boundary")
    resource = inp.read(inp.ROOT / "scaffold/runner/resource_window.py", 65536, RESOURCE, lf=True)
    tree = ast.parse(resource)
    need(any(isinstance(n, ast.ImportFrom) and n.module == "owned_pipeline" for n in tree.body)
         and b'os.name != "nt"' in resource, "Windows resource dependency")
    worker, needed = reachable(graph, ["scaffold.workspace.linux_genie", "scaffold.durable.linux_journey"])
    desktop, gtk = reachable(graph, ["scaffold.workspace.linux_pantheon"])
    need(needed == ["yaml"] and gtk == ["gi"], "unexpected eager dependency")
    return dict(payload_sha256=INVENTORY, payload_files=len(files), python_files=len(graph),
                direct_importers={name: sorted(files) for name, files in external.items()},
                worker_modules=worker, worker_external=needed, desktop_modules=desktop,
                desktop_external=gtk, operator_external=[], workflow_execute_lazy=sorted(required),
                missing_from_payload=["scaffold.runner.resource_window"],
                windows_resource_source=RESOURCE, linux_executes_dbos=False,
                limitations="Explicit imports and the worker initialization edge only. Runtime imports remain untested.")


def dbos_trace(archives):
    graph, names = {}, set()
    for archive in archives:
        for name in archive.namelist():
            if not name.endswith(".py") or "/tests/" in name or "/testing/" in name:
                continue
            mod = module(name)
            need(mod not in graph, "duplicate module")
            tree = ast.parse(archive.read(name))
            graph[mod] = graph_row(tree, mod, name.endswith("/__init__.py"))
            if mod == "dbos":
                names.update(alias.asname or alias.name for n in tree.body
                             if isinstance(n, ast.ImportFrom) for alias in n.names)
            elif mod == "dbos._serialization":
                names.update(n.target.id for n in tree.body if isinstance(n, ast.AnnAssign)
                             and isinstance(n.target, ast.Name))
    need({"DBOS", "SetWorkflowID", "DBOSPortableJSON"} <= names, "workflow API")
    reachable_modules, outside = reachable(graph, ["dbos", "dbos._serialization"])
    need(not outside and set(RUNTIME_MODULES) <= graph.keys(), "DBOS import roots")
    return dict(scanned=len(graph), import_roots=list(RUNTIME_MODULES),
                directly_reachable=len(reachable_modules),
                direct_roots=sorted(set(x.split(".")[0] for x in reachable_modules)),
                required_api=["dbos.DBOS", "dbos.SetWorkflowID", "dbos._serialization.DBOSPortableJSON"],
                optional_tools_excluded=["confluent_kafka", "mypy", "shapely"],
                limitations="Direct module statements only. Optional features and dynamic imports require guest checks.")
