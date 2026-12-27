"""Small, side-effect-free numeric functions for the development tools.

Read Python syntax and interpret a closed expression subset. No pasted module
is imported, compiled into a callable, run as a shell command or evaluated.
"""
from __future__ import annotations

import ast
import keyword
import operator
import re

from .productivity_base import entries, integer, require, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
COMPARE = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Gt: operator.gt,
           ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le}
RANGE = 1_000_000


def identifier(value):
    require(type(value) is str and re.fullmatch("[a-z][a-z0-9_]{0,31}", value)
            and not keyword.iskeyword(value), "Choose a lowercase function name.")
    return value


def number(x):
    return integer(x, -RANGE, RANGE)


def _tree(source, *, mode="exec"):
    text(source, 4096, multiline=True)
    require(source.isascii() and source.count("(") < 64, "Use a short numeric expression.")
    try:
        tree = ast.parse(source, mode=mode)
    except (SyntaxError, RecursionError):
        raise ValueError("Use a well-formed numeric function.") from None
    require(len(list(ast.walk(tree))) <= 120, "Split large expressions into smaller rules.")
    return tree


def _validate(node, name):
    if isinstance(node, ast.IfExp):
        require(isinstance(node.test, ast.Compare) and len(node.test.ops) == 1
                and type(node.test.ops[0]) in COMPARE)
        for part in (node.test.left, node.test.comparators[0], node.body, node.orelse):
            _validate(part, name)
    elif isinstance(node, ast.Name):
        require(node.id == name, "Use only the named input variable.")
    elif isinstance(node, ast.Constant):
        number(node.value)
    elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.USub, ast.UAdd):
        _validate(node.operand, name)
    elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
        _validate(node.left, name)
        _validate(node.right, name)
    else:
        raise ValueError("Choose integer arithmetic or a conditional expression. No imports, calls or attributes.")


def evaluate(node, x, branches):
    if isinstance(node, ast.IfExp):
        condition = node.test
        yes = COMPARE[type(condition.ops[0])](evaluate(condition.left, x, branches),
                                               evaluate(condition.comparators[0], x, branches))
        branches.append((condition.lineno, yes))
        return evaluate(node.body if yes else node.orelse, x, branches)
    if isinstance(node, ast.Name):
        return x
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp):
        y = evaluate(node.operand, x, branches)
        return -y if isinstance(node.op, ast.USub) else y
    if not isinstance(node, ast.BinOp):
        raise ValueError("Invalid numeric operation.")
    left = evaluate(node.left, x, branches)
    right = evaluate(node.right, x, branches)
    return integer(OPS[type(node.op)](left, right), -(10**15), 10**15)


class Rule:
    def __init__(self, source):
        tree = _tree(source)
        require(len(tree.body) == 1 and type(tree.body[0]) is ast.FunctionDef,
                "Use one numeric function with a single argument.")
        fn = tree.body[0]
        a = fn.args
        require(not (fn.decorator_list or fn.returns or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg
                     or a.defaults or getattr(fn, "type_params", None))
                and len(a.args) == 1 and not a.args[0].annotation
                and len(fn.body) == 1 and type(fn.body[0]) is ast.Return)
        self.name = identifier(fn.name)
        self.arg = identifier(a.args[0].arg)
        self.node = fn.body[0].value
        _validate(self.node, self.arg)
        self.line = fn.body[0].lineno
        self.conditions = sum(type(n) is ast.IfExp for n in ast.walk(self.node))

    @classmethod
    def build(cls, name, expression):
        return cls(f"def {identifier(name)}(x):\n    return {text(expression, 512)}\n")

    def code(self, *, arg=None, name=None):
        arg = self.arg if arg is None else identifier(arg)
        name = self.name if name is None else identifier(name)
        value = re.sub(rf"\b{re.escape(self.arg)}\b", arg, ast.unparse(self.node))
        return f"def {name}({arg}):\n    return {value}\n"

    def run(self, x, branches=None):
        return evaluate(self.node, number(x), branches if branches is not None else [])

    def results(self, inputs):
        return [self.run(x) for x in entries(inputs, 256)]

    def cases(self, tests):
        report = []
        for row in entries(tests, 128):
            x = number(row["x"])
            expected = integer(row["expected"], -(10**15), 10**15)
            try:
                actual = self.run(x)
                report.append(dict(input=x, expected=expected, actual=actual, passed=actual == expected))
            except ZeroDivisionError:
                report.append(dict(input=x, expected=expected, actual=None, passed=False, error="ZeroDivisionError"))
        return report
