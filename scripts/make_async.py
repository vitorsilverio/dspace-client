"""Make the methods of AsyncDSpaceClient, in dspace/_async, from the ones of DSpaceClient.

Usage: make_async.py [--check]

The methods are written once, in dspace/*.py. This finds the ones that wait for the server and puts the async and await
in them. Constants and functions outside of the classes are not copied: the new modules import them from the original
ones. --check changes nothing, and fails when dspace/_async is not up to date.
"""

import ast
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "dspace"
CORE = "_http"
# The clients themselves are written by hand, because they start in different ways
CLIENT = "dspace_client"

# What waits by itself, and how it is written in async code
CALLS = {
    "self.__client.get": "self.__client.get",
    "self.__client.post": "self.__client.post",
    "self.__client.request": "self.__client.request",
    "self.__client.send": "self.__client.send",
    "self.__client.close": "self.__client.aclose",
    "response.read": "response.aread",
    "time.sleep": "asyncio.sleep",
}
BLOCKS = {"self.__client.stream": "self.__client.stream"}
LOOPS = {"response.iter_bytes": "response.aiter_bytes"}
# These can only block, so they go to a thread
THREADS = {"_browser.wait_for_token"}
NAMES = {
    "Client": "AsyncClient",
    "contextmanager": "asynccontextmanager",
    "Iterator": "AsyncIterator",
}


@dataclass
class Methods:
    """The methods that wait, by how they are used."""

    calls: set[str] = field(default_factory=set)
    blocks: set[str] = field(default_factory=set)
    loops: set[str] = field(default_factory=set)

    def kind(self, call: ast.expr, class_name: str) -> str | None:
        if not isinstance(call, ast.Call):
            return None
        name = ast.unparse(call.func)
        for kind, known in ("calls", CALLS), ("blocks", BLOCKS), ("loops", LOOPS):
            if name in known or qualified(name, class_name) in getattr(self, kind):
                return kind
        return "calls" if name in THREADS else None


def qualified(name: str, class_name: str) -> str:
    # Names with __ belong to one class, and several classes can have the same one
    return f"{class_name}.{name}" if name.startswith("self.__") else name


def classes(tree: ast.Module) -> Iterator[ast.ClassDef]:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and (node.name == "DSpaceHttp" or node.name.endswith("Mixin")):
            yield node


def functions(tree: ast.Module) -> Iterator[tuple[ast.ClassDef, ast.FunctionDef]]:
    for owner in classes(tree):
        for node in owner.body:
            if isinstance(node, ast.FunctionDef):
                yield owner, node


def find_methods(trees: list[ast.Module]) -> Methods:
    """Every method that waits, because it calls something that does."""
    methods = Methods()
    while True:
        before = len(methods.calls) + len(methods.blocks) + len(methods.loops)
        for tree in trees:
            for owner, function in functions(tree):
                if any(methods.kind(node, owner.name) for node in ast.walk(function)):
                    name = qualified(f"self.{function.name}", owner.name)
                    if any(ast.unparse(decorator) == "contextmanager" for decorator in function.decorator_list):
                        methods.blocks.add(name)
                    elif any(isinstance(node, ast.Yield) for node in ast.walk(function)):
                        methods.loops.add(name)
                    else:
                        methods.calls.add(name)
        # A block that runs what the caller wants has to be async too, even when it doesn't wait
        methods.blocks |= {"self.acting_as"}
        if len(methods.calls) + len(methods.blocks) + len(methods.loops) == before:
            return methods


class Writer:
    """Writes the async version of a module, with changes in the text of the original."""

    def __init__(self, path: Path, tree: ast.Module, methods: Methods):
        self.path = path
        self.tree = tree
        self.methods = methods
        self.source = path.read_bytes()
        self.starts = [0]
        for line in self.source.splitlines(keepends=True):
            self.starts.append(self.starts[-1] + len(line))
        self.changes: list[tuple[int, int, str]] = []
        self.parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}

    def fail(self, node: ast.AST, reason: str):
        sys.exit(f"{self.path}:{node.lineno}: {reason}")

    def span(self, node: ast.AST) -> tuple[int, int]:
        return (
            self.starts[node.lineno - 1] + node.col_offset,
            self.starts[node.end_lineno - 1] + node.end_col_offset,
        )

    def replace(self, node: ast.AST, text: str):
        self.changes.append((*self.span(node), text))

    def insert(self, position: int, text: str):
        self.changes.append((position, position, text))

    def write(self) -> str:
        parts = [self.imports()]
        for owner in classes(self.tree):
            for node in owner.body:
                if isinstance(node, ast.FunctionDef):
                    self.function(owner, node)
            start, end = self.span(owner)
            self.replace(owner.bases[0], f"Async{ast.unparse(owner.bases[0])}") if owner.bases else None
            name = start + len("class ")
            self.insert(name, "Async")
            parts.append(self.changed(start, end))
        return "\n\n\n".join(parts) + "\n"

    def changed(self, start: int, end: int) -> str:
        text = self.source[start:end]
        # From the end, so that the positions before a change stay the same
        for first, last, new in sorted(self.changes, key=lambda change: change[:2], reverse=True):
            if start <= first and last <= end:
                text = text[: first - start] + new.encode() + text[last - start :]
        return text.decode()

    def imports(self) -> str:
        """The imports of the module that the classes use, and what they use from the module itself."""
        used = {
            node.id
            for owner in classes(self.tree)
            for node in ast.walk(owner)
            if isinstance(node, ast.Name) and node not in {base for base in owner.bases}
        }
        lines = [
            f"# Made from dspace/{self.path.name} by scripts/make_async.py. Change that file instead of this one",
            "",
            "import asyncio",
        ]
        own = f"dspace.{self.path.stem}"
        for node in self.tree.body:
            if isinstance(node, ast.Import):
                lines += [f"import {alias.name}" for alias in node.names if alias.name.split(".")[0] in used]
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name in used:
                        lines.append(f"from {node.module} import {NAMES.get(alias.name, alias.name)}")
            elif isinstance(node, ast.FunctionDef | ast.ClassDef) and node.name in used:
                lines.append(f"from {own} import {node.name}")
            elif isinstance(node, ast.Assign) and node.targets[0].id in used:
                lines.append(f"from {own} import {node.targets[0].id}")
        for owner in classes(self.tree):
            if owner.bases:
                lines.append(f"from dspace._async.{CORE} import Async{ast.unparse(owner.bases[0])}")
        return "\n".join(lines)

    def function(self, owner: ast.ClassDef, function: ast.FunctionDef):
        name = qualified(f"self.{function.name}", owner.name)
        waits = any(name in known for known in (self.methods.calls, self.methods.blocks, self.methods.loops))
        for node in ast.walk(function):
            if kind := self.methods.kind(node, owner.name):
                self.call(function, node, kind)
            elif isinstance(node, ast.Name) and node.id == "Client":
                self.replace(node, NAMES[node.id])
        if not waits:
            return
        # The position of a function is the one of its def, after the decorators
        self.insert(self.span(function)[0], "async ")
        for decorator in function.decorator_list:
            if ast.unparse(decorator) in NAMES:
                self.replace(decorator, NAMES[ast.unparse(decorator)])
        if function.returns is not None:
            for node in ast.walk(function.returns):
                if isinstance(node, ast.Name) and node.id == "Iterator":
                    self.replace(node, NAMES[node.id])
        self.docstring(function)

    def call(self, function: ast.FunctionDef, node: ast.Call, kind: str):
        name = ast.unparse(node.func)
        parent = self.parents[node]
        if kind == "blocks":
            if not isinstance(parent, ast.withitem) or len(self.parents[parent].items) > 1:
                self.fail(node, f"{name} needs a with of its own")
            self.insert(self.span(self.parents[parent])[0], "async ")
        elif kind == "loops":
            if not isinstance(parent, ast.For):
                self.fail(node, f"{name} can only be used in a for")
            self.insert(self.span(parent)[0], "async ")
            self.replace(node.func, LOOPS.get(name, name))
        else:
            above = parent
            while above is not function:
                if isinstance(above, ast.GeneratorExp | ast.Lambda | ast.FunctionDef):
                    self.fail(node, f"{name} can't wait inside of a {type(above).__name__}")
                above = self.parents[above]
            start, end = self.span(node)
            # await comes after what follows the call, such as .json()
            inside = isinstance(parent, ast.Attribute | ast.Subscript)
            self.insert(start, "(await " if inside else "await ")
            if inside:
                self.insert(end, ")")
            if name in THREADS:
                self.replace(node.func, "asyncio.to_thread")
                self.insert(self.span(node.args[0])[0], f"{name}, ")
            elif name in CALLS:
                self.replace(node.func, CALLS[name])

    def docstring(self, function: ast.FunctionDef):
        """Put the await in the examples too, which are written with ``client``."""
        first = function.body[0]
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)):
            return
        start, end = self.span(first)
        text = self.source[start:end].decode()
        new = text.replace("``with`` block", "``async with`` block")
        for method in sorted(self.methods.calls):
            new = new.replace(method.replace("self.", "client.") + "(", f"await {method.replace('self.', 'client.')}(")
        for method in sorted(self.methods.loops):
            call = method.replace("self.", "client.") + "("
            new = new.replace(f"``for item in {call}", f"``async for item in {call}")
        if new != text:
            self.replace(first, new)


def make_modules() -> dict[str, str]:
    """The text of each module of dspace/_async."""
    trees = {path: ast.parse(path.read_bytes()) for path in sorted(PACKAGE.glob("*.py")) if path.stem != CLIENT}
    trees = {path: tree for path, tree in trees.items() if any(classes(tree))}
    methods = find_methods(list(trees.values()))
    modules = {}
    for path, tree in trees.items():
        text = Writer(path, tree, methods).write()
        for command in (["check", "--quiet", "--select=I,F401", "--fix"], ["format", "--quiet"]):
            name = str(PACKAGE / "_async" / path.name)
            ruff = [sys.executable, "-m", "ruff", *command, "--stdin-filename", name, "-"]
            text = subprocess.run(ruff, input=text, capture_output=True, text=True, check=True).stdout
        modules[path.name] = text
    return modules


def main():
    folder = PACKAGE / "_async"
    modules = make_modules()
    old = {path.name: path.read_text() for path in folder.glob("*.py") if path.name != "__init__.py"}
    if "--check" in sys.argv:
        if modules != old:
            sys.exit("dspace/_async is not up to date. Run scripts/make_async.py")
        return
    folder.mkdir(exist_ok=True)
    for name in old.keys() - modules.keys():
        (folder / name).unlink()
    for name, text in modules.items():
        (folder / name).write_text(text)


if __name__ == "__main__":
    main()
