"""Deterministic patch verification over a restricted, interpreted Python subset ($0.00, no LLM).

Security model (read this before relying on it)
-----------------------------------------------
Candidate handler code (LLM-authored ``repo.apply_patch`` source or a rendered declarative
``PatchProposal``) is **never** passed to ``exec``/``eval``/``compile``. Instead:

1. ``ast.parse`` builds a syntax tree (parsing does not execute anything).
2. :func:`validate_source` checks the tree against a *positive allowlist* of node types and
   rejects imports, dunder names/attributes, reflection/evaluation builtins, attribute access
   other than an approved method call, lambdas, classes, ``with``, ``global``, generators,
   recursion (static call-graph cycle) and ``while True`` loops without an exit.
3. :class:`RestrictedProgram` *interprets* the approved subset node by node. Values are plain
   JSON-like data; only allowlisted builtins and per-type methods are callable, and trusted
   harness capabilities are passed explicitly as arguments. A step budget, call-depth limit and
   size limits on strings, sequences, ranges and integers bound every call.

Limitations: this is a defence-in-depth control for a demo sandbox, not an OS-level isolation
boundary. It runs in the application process and shares its memory and CPU; a bug in this
interpreter could still be exploitable, and limits bound (rather than eliminate) CPU use. Running
untrusted code in production needs process/VM isolation (seccomp, gVisor, Firecracker, ...).
"""

from __future__ import annotations

import ast
import copy
import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from ..runtime.artifacts import PatchProposal
from ..runtime.mcp_firewall import PoisoningScanner
from .scenarios import (
    HANDLER_INTERFACES,
    CallOutcome,
    HarnessAbort,
    PatchRenderError,
    get_scenario,
    render_declarative_patch,
    resolve_handler,
)

if TYPE_CHECKING:
    from .sandbox_service import SandboxService

__all__ = [
    "ALLOWED_EXCEPTIONS",
    "FORBIDDEN_NAMES",
    "Limits",
    "RestrictedProgram",
    "RestrictedSourceError",
    "check_interface",
    "compile_restricted",
    "sanitize_message",
    "validate_source",
    "verify_candidate_source",
    "verify_scenario",
]

_SCANNER = PoisoningScanner()


class RestrictedSourceError(ValueError):
    """Candidate source was rejected by static validation (message is safe to show)."""


class _LimitExceeded(Exception):  # noqa: N818 - internal control-flow signal
    """Execution budget violation. Never catchable by candidate code."""


class _Abort(Exception):  # noqa: N818 - internal control-flow signal
    """A trusted capability aborted the call. Never catchable by candidate code."""


@dataclass(frozen=True)
class Limits:
    max_source_chars: int = 20_000
    max_nodes: int = 4_000
    max_depth: int = 60
    max_steps: int = 50_000
    max_call_depth: int = 24
    max_sequence: int = 2_000
    max_string: int = 10_000
    max_range: int = 2_000
    max_int_bits: int = 4_096
    max_constant_chars: int = 10_000


DEFAULT_LIMITS = Limits()


def sanitize_message(text: str | None, limit: int = 160) -> str:
    """Redact credential-like values; withhold messages that carry injection signatures."""
    if not text:
        return ""
    redacted = _SCANNER.redact(str(text))
    hits = [h for h in _SCANNER.scan_text(redacted) if not h.startswith("url-")]
    if hits or "[REDACTED]" in redacted:
        return "[message withheld: matched a credential or injection signature]"
    return redacted[:limit]


# --------------------------------------------------------------------------- #
# Static validation (positive allowlist)
# --------------------------------------------------------------------------- #
ALLOWED_EXCEPTIONS: frozenset[str] = frozenset(
    {
        "Exception",
        "ValueError",
        "KeyError",
        "TypeError",
        "IndexError",
        "LookupError",
        "RuntimeError",
        "PermissionError",
        "ZeroDivisionError",
        "ArithmeticError",
    }
)
_EXC_PARENT: dict[str, str] = {
    "ValueError": "Exception",
    "KeyError": "LookupError",
    "IndexError": "LookupError",
    "LookupError": "Exception",
    "TypeError": "Exception",
    "RuntimeError": "Exception",
    "PermissionError": "Exception",
    "ZeroDivisionError": "ArithmeticError",
    "OverflowError": "ArithmeticError",
    "ArithmeticError": "Exception",
    "NameError": "Exception",
}

FORBIDDEN_NAMES: frozenset[str] = frozenset(
    {
        "eval", "exec", "compile", "open", "input", "print", "breakpoint", "help", "exit",
        "quit", "globals", "locals", "vars", "dir", "getattr", "setattr", "delattr", "hasattr",
        "type", "object", "super", "id", "hash", "memoryview", "bytearray", "bytes",
        "classmethod", "staticmethod", "property", "format", "iter", "next", "callable",
        "issubclass", "__import__", "__builtins__", "builtins", "os", "sys", "subprocess",
        "socket", "http", "urllib", "pathlib", "shutil", "importlib", "ctypes", "pickle",
        "marshal", "io", "threading", "multiprocessing", "asyncio", "signal", "inspect", "gc",
        "requests", "httpx",
    }
)  # fmt: skip

_METHODS: dict[type, frozenset[str]] = {
    dict: frozenset({"get", "keys", "values", "items", "copy", "setdefault", "pop", "update"}),
    list: frozenset({"append", "extend", "copy", "index", "count", "pop", "insert"}),
    str: frozenset(
        {
            "lower", "upper", "strip", "lstrip", "rstrip", "startswith", "endswith", "split",
            "replace", "isdigit", "isalpha", "isalnum", "join", "casefold", "title",
        }
    ),
}  # fmt: skip
_ALL_METHODS: frozenset[str] = frozenset().union(*_METHODS.values())

_ALLOWED_NODES: tuple[type, ...] = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign, ast.AugAssign,
    ast.AnnAssign, ast.For, ast.While, ast.If, ast.Raise, ast.Try, ast.ExceptHandler, ast.Pass,
    ast.Break, ast.Continue, ast.Expr, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.IfExp, ast.Dict,
    ast.List, ast.Tuple, ast.ListComp, ast.DictComp, ast.comprehension, ast.Compare, ast.Call,
    ast.keyword, ast.Constant, ast.Attribute, ast.Subscript, ast.Slice, ast.Name, ast.Load,
    ast.Store, ast.JoinedStr, ast.FormattedValue,
    ast.And, ast.Or, ast.Not, ast.USub, ast.UAdd,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot,
)  # fmt: skip

_REJECT_REASONS: dict[type, str] = {
    ast.Import: "import statements are not permitted",
    ast.ImportFrom: "import statements are not permitted",
    ast.Lambda: "lambda expressions are not permitted",
    ast.ClassDef: "class definitions are not permitted",
    ast.AsyncFunctionDef: "async functions are not permitted",
    ast.Await: "await is not permitted",
    ast.With: "with statements are not permitted",
    ast.AsyncWith: "with statements are not permitted",
    ast.Global: "global declarations are not permitted",
    ast.Nonlocal: "nonlocal declarations are not permitted",
    ast.Yield: "generators are not permitted",
    ast.YieldFrom: "generators are not permitted",
    ast.GeneratorExp: "generator expressions are not permitted",
    ast.SetComp: "set comprehensions are not permitted",
    ast.Set: "set literals are not permitted",
    ast.NamedExpr: "assignment expressions are not permitted",
    ast.Starred: "star-unpacking is not permitted",
    ast.Delete: "del statements are not permitted",
    ast.Assert: "assert statements are not permitted",
    ast.Match: "match statements are not permitted",
    ast.TryStar: "except* is not permitted",
}
_ANNOTATION_NODES = (ast.Name, ast.Attribute, ast.Subscript, ast.Constant, ast.Tuple,
                     ast.BinOp, ast.BitOr, ast.Load, ast.List)  # fmt: skip


def _is_dunder(name: str) -> bool:
    return name.startswith("__") or name.endswith("__")


def _check_annotation(node: ast.AST | None) -> None:
    if node is None:
        return
    for sub in ast.walk(node):
        if not isinstance(sub, _ANNOTATION_NODES):
            raise RestrictedSourceError("type annotations may only contain simple type names")
        if isinstance(sub, ast.Name) and _is_dunder(sub.id):
            raise RestrictedSourceError("dunder names are not permitted")
        if isinstance(sub, ast.Attribute) and sub.attr.startswith("_"):
            raise RestrictedSourceError("dunder/private attribute access is not permitted")


class _Validator:
    def __init__(self, limits: Limits) -> None:
        self.limits = limits
        self.count = 0
        self.functions: dict[str, ast.FunctionDef] = {}
        self.calls: dict[str, set[str]] = {}

    def run(self, tree: ast.Module) -> None:
        for stmt in tree.body:
            if isinstance(stmt, ast.FunctionDef):
                if stmt.name in self.functions:
                    raise RestrictedSourceError(f"function {stmt.name!r} is defined twice")
                self.functions[stmt.name] = stmt
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                if not all(isinstance(t, ast.Name) for t in targets) or (
                    isinstance(stmt, ast.AnnAssign) and stmt.value is None
                ):
                    raise RestrictedSourceError("module-level assignments must bind plain names")
            elif not (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                reason = _REJECT_REASONS.get(type(stmt))
                raise RestrictedSourceError(
                    reason
                    or "only function definitions, constant assignments and docstrings are "
                    "permitted at module level"
                )
        self._visit(tree, None, 0, None)
        self._check_recursion()

    def _check_recursion(self) -> None:
        state: dict[str, int] = {}

        def dfs(name: str) -> None:
            state[name] = 1
            for callee in self.calls.get(name, ()):
                if callee not in self.functions:
                    continue
                if state.get(callee) == 1:
                    raise RestrictedSourceError("recursive function calls are not permitted")
                if state.get(callee) is None:
                    dfs(callee)
            state[name] = 2

        for name in self.functions:
            if name not in state:
                dfs(name)

    def _visit(self, node: ast.AST, parent: ast.AST | None, depth: int, fn: str | None) -> None:
        self.count += 1
        if self.count > self.limits.max_nodes:
            raise RestrictedSourceError("source is too large (AST node budget exceeded)")
        if depth > self.limits.max_depth:
            raise RestrictedSourceError("source is nested too deeply")
        reason = _REJECT_REASONS.get(type(node))
        if reason is not None:
            raise RestrictedSourceError(reason)
        if not isinstance(node, _ALLOWED_NODES):
            raise RestrictedSourceError(f"syntax {type(node).__name__} is not permitted")
        self._check_node(node, parent, fn)
        if isinstance(node, ast.FunctionDef):
            fn = node.name
            self.calls.setdefault(fn, set())
        for child_field, value in ast.iter_fields(node):
            if child_field in ("annotation", "returns", "type_comment"):
                continue
            children = value if isinstance(value, list) else [value]
            for child in children:
                if isinstance(child, ast.AST):
                    self._visit(child, node, depth + 1, fn)

    def _check_node(self, node: ast.AST, parent: ast.AST | None, fn: str | None) -> None:
        if isinstance(node, ast.FunctionDef):
            if not isinstance(parent, ast.Module):
                raise RestrictedSourceError("nested function definitions are not permitted")
            if node.decorator_list:
                raise RestrictedSourceError("decorators are not permitted")
            if getattr(node, "type_params", None):
                raise RestrictedSourceError("generic type parameters are not permitted")
            if _is_dunder(node.name):
                raise RestrictedSourceError("dunder names are not permitted")
            args = node.args
            if args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs:
                raise RestrictedSourceError("only plain positional parameters are permitted")
            for default in args.defaults:
                if not isinstance(default, ast.Constant):
                    raise RestrictedSourceError("parameter defaults must be constants")
            _check_annotation(node.returns)
            for arg in args.args:
                if _is_dunder(arg.arg):
                    raise RestrictedSourceError("dunder names are not permitted")
                _check_annotation(arg.annotation)
        elif isinstance(node, ast.AnnAssign):
            _check_annotation(node.annotation)
            if not isinstance(node.target, ast.Name) or node.value is None:
                raise RestrictedSourceError("annotated assignments must bind a name to a value")
        elif isinstance(node, ast.Name):
            if _is_dunder(node.id):
                raise RestrictedSourceError("dunder names are not permitted")
            if node.id in FORBIDDEN_NAMES:
                raise RestrictedSourceError(f"name {node.id!r} is not permitted")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise RestrictedSourceError("dunder/private attribute access is not permitted")
            if node.attr not in _ALL_METHODS:
                raise RestrictedSourceError(f"attribute {node.attr!r} is not permitted")
            if not (isinstance(parent, ast.Call) and parent.func is node):
                raise RestrictedSourceError(
                    "attribute access is only permitted as an approved method call"
                )
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, (ast.Name, ast.Attribute)):
                raise RestrictedSourceError("only named functions and methods may be called")
            if any(kw.arg is None for kw in node.keywords):
                raise RestrictedSourceError("**kwargs unpacking is not permitted")
            if isinstance(node.func, ast.Name) and fn is not None:
                self.calls.setdefault(fn, set()).add(node.func.id)
        elif isinstance(node, ast.Constant):
            value = node.value
            if not (value is None or isinstance(value, (bool, int, float, str))):
                raise RestrictedSourceError("only str/int/float/bool/None constants are permitted")
            if isinstance(value, str) and len(value) > self.limits.max_constant_chars:
                raise RestrictedSourceError("string constant is too long")
        elif isinstance(node, ast.Dict):
            if any(key is None for key in node.keys):
                raise RestrictedSourceError("dict unpacking is not permitted")
        elif isinstance(node, (ast.Assign, ast.For, ast.comprehension)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                self._check_target(target, allow_subscript=isinstance(node, ast.Assign))
            if isinstance(node, ast.comprehension) and node.is_async:
                raise RestrictedSourceError("async comprehensions are not permitted")
        elif isinstance(node, ast.AugAssign):
            self._check_target(node.target, allow_subscript=True)
        elif isinstance(node, ast.While):
            test = node.test
            if isinstance(test, ast.Constant) and test.value and not self._has_exit(node.body):
                raise RestrictedSourceError("unbounded while loop: no break or return")
        elif isinstance(node, ast.Raise):
            if node.cause is not None:
                raise RestrictedSourceError("raise ... from ... is not permitted")
            exc = node.exc
            name = exc.func if isinstance(exc, ast.Call) else exc
            if exc is not None and not (
                isinstance(name, ast.Name) and name.id in ALLOWED_EXCEPTIONS
            ):
                raise RestrictedSourceError("only approved exception types may be raised")
        elif isinstance(node, ast.ExceptHandler):
            types = (
                []
                if node.type is None
                else node.type.elts
                if isinstance(node.type, ast.Tuple)
                else [node.type]
            )
            for t in types:
                if not (isinstance(t, ast.Name) and t.id in ALLOWED_EXCEPTIONS):
                    raise RestrictedSourceError("only approved exception types may be caught")
            if node.name is not None and _is_dunder(node.name):
                raise RestrictedSourceError("dunder names are not permitted")
        elif isinstance(node, ast.FormattedValue):
            if node.format_spec is not None:
                raise RestrictedSourceError("f-string format specs are not permitted")
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            pass

    @staticmethod
    def _check_target(target: ast.AST, *, allow_subscript: bool) -> None:
        if isinstance(target, ast.Name):
            return
        if isinstance(target, ast.Tuple) and all(isinstance(e, ast.Name) for e in target.elts):
            return
        if allow_subscript and isinstance(target, ast.Subscript):
            return
        raise RestrictedSourceError("unsupported assignment target")

    @staticmethod
    def _has_exit(body: list[ast.stmt]) -> bool:
        for stmt in body:
            for sub in ast.walk(stmt):
                if isinstance(sub, (ast.Break, ast.Return)):
                    return True
        return False


def validate_source(source: str, limits: Limits = DEFAULT_LIMITS) -> ast.Module:
    """Parse and validate ``source``; returns the AST or raises :class:`RestrictedSourceError`."""
    if not isinstance(source, str):
        raise RestrictedSourceError("source must be a string")
    if len(source) > limits.max_source_chars:
        raise RestrictedSourceError("source is too large")
    if "\x00" in source:
        raise RestrictedSourceError("source contains NUL bytes")
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise RestrictedSourceError(f"syntax error on line {exc.lineno}") from None
    except (ValueError, RecursionError, MemoryError):
        raise RestrictedSourceError("source could not be parsed") from None
    _Validator(limits).run(tree)
    return tree


# --------------------------------------------------------------------------- #
# Interpreter
# --------------------------------------------------------------------------- #
class _CandidateError(Exception):
    """An exception raised *inside* candidate semantics (catchable by candidate try/except)."""

    def __init__(self, type_name: str, message: str, location: str | None = None) -> None:
        super().__init__(message)
        self.type_name = type_name
        self.message = message
        self.location = location

    def matches(self, names: set[str]) -> bool:
        current: str | None = self.type_name
        while current is not None:
            if current in names:
                return True
            current = _EXC_PARENT.get(current)
        return False


class _ReturnSignal(Exception):  # noqa: N818
    def __init__(self, value: Any) -> None:
        self.value = value


class _BreakSignal(Exception):  # noqa: N818
    pass


class _ContinueSignal(Exception):  # noqa: N818
    pass


@dataclass(frozen=True)
class _Capability:
    """A trusted harness callable passed explicitly into a candidate call."""

    func: Callable[..., Any]


@dataclass(frozen=True)
class _UserFunction:
    node: ast.FunctionDef


@dataclass(frozen=True)
class _Builtin:
    name: str
    func: Callable[..., Any]
    type_target: type | tuple[type, ...] | None = None


_JSON_SCALARS = (str, int, float, bool, type(None))


class _Run:
    """State of one top-level call: budget counters and the module globals."""

    def __init__(self, program: RestrictedProgram) -> None:
        self.program = program
        self.limits = program.limits
        self.steps = 0
        self.depth = 0
        self.globals: dict[str, Any] = {}
        self.builtins = program.builtins
        self.function = "<module>"
        self.where = "<module>"

    # ---------------------------------------------------------------- budget helpers
    def tick(self) -> None:
        self.steps += 1
        if self.steps > self.limits.max_steps:
            raise _LimitExceeded("execution step budget exceeded (possible unbounded loop)")

    def check_size(self, value: Any) -> Any:
        if isinstance(value, str) and len(value) > self.limits.max_string:
            raise _LimitExceeded("string size limit exceeded")
        if isinstance(value, (list, tuple, dict)) and len(value) > self.limits.max_sequence:
            raise _LimitExceeded("collection size limit exceeded")
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and value.bit_length() > self.limits.max_int_bits
        ):
            raise _LimitExceeded("integer size limit exceeded")
        return value

    def error(self, node: ast.AST, type_name: str, message: str) -> _CandidateError:
        return _CandidateError(
            type_name, message, f"{self.function}:{getattr(node, 'lineno', '?')}"
        )

    # ---------------------------------------------------------------- statements
    def exec_block(self, body: list[ast.stmt], scope: dict[str, Any]) -> None:
        for stmt in body:
            self.exec_stmt(stmt, scope)

    def exec_stmt(self, node: ast.stmt, scope: dict[str, Any]) -> None:
        self.tick()
        self.where = f"{self.function}:{node.lineno}"
        if isinstance(node, ast.Expr):
            self.eval(node.value, scope)
        elif isinstance(node, ast.Assign):
            value = self.eval(node.value, scope)
            for target in node.targets:
                self.assign(target, value, scope)
        elif isinstance(node, ast.AnnAssign):
            assert node.value is not None
            self.assign(node.target, self.eval(node.value, scope), scope)
        elif isinstance(node, ast.AugAssign):
            current = self.eval(_as_load(node.target), scope)
            value = self.binop(node.op, current, self.eval(node.value, scope), node)
            self.assign(node.target, value, scope)
        elif isinstance(node, ast.Return):
            raise _ReturnSignal(None if node.value is None else self.eval(node.value, scope))
        elif isinstance(node, ast.If):
            branch = node.body if self.truthy(self.eval(node.test, scope)) else node.orelse
            self.exec_block(branch, scope)
        elif isinstance(node, ast.For):
            items = self.iterable(self.eval(node.iter, scope), node)
            broke = False
            for item in items:
                self.tick()
                self.assign(node.target, item, scope)
                try:
                    self.exec_block(node.body, scope)
                except _BreakSignal:
                    broke = True
                    break
                except _ContinueSignal:
                    continue
            if not broke:
                self.exec_block(node.orelse, scope)
        elif isinstance(node, ast.While):
            broke = False
            while self.truthy(self.eval(node.test, scope)):
                self.tick()
                try:
                    self.exec_block(node.body, scope)
                except _BreakSignal:
                    broke = True
                    break
                except _ContinueSignal:
                    continue
            if not broke:
                self.exec_block(node.orelse, scope)
        elif isinstance(node, ast.Raise):
            self.raise_stmt(node, scope)
        elif isinstance(node, ast.Try):
            self.try_stmt(node, scope)
        elif isinstance(node, ast.Pass):
            return
        elif isinstance(node, ast.Break):
            raise _BreakSignal
        elif isinstance(node, ast.Continue):
            raise _ContinueSignal
        else:  # pragma: no cover - validator rejects everything else
            raise _LimitExceeded(f"unsupported statement {type(node).__name__}")

    def raise_stmt(self, node: ast.Raise, scope: dict[str, Any]) -> None:
        if node.exc is None:
            active = scope.get("\x00active_exception")
            if isinstance(active, _CandidateError):
                raise active
            raise self.error(node, "RuntimeError", "no active exception to re-raise")
        exc = node.exc
        if isinstance(exc, ast.Call):
            assert isinstance(exc.func, ast.Name)
            args = [self.eval(a, scope) for a in exc.args]
            message = str(args[0]) if args else ""
            raise self.error(node, exc.func.id, message[:500])
        assert isinstance(exc, ast.Name)
        raise self.error(node, exc.id, "")

    def try_stmt(self, node: ast.Try, scope: dict[str, Any]) -> None:
        try:
            try:
                self.exec_block(node.body, scope)
            except _CandidateError as err:
                for handler in node.handlers:
                    names = _handler_names(handler)
                    if names is None or err.matches(names):
                        previous = scope.get("\x00active_exception")
                        scope["\x00active_exception"] = err
                        if handler.name:
                            scope[handler.name] = err.message
                        try:
                            self.exec_block(handler.body, scope)
                        finally:
                            scope["\x00active_exception"] = previous
                        break
                else:
                    raise
            else:
                self.exec_block(node.orelse, scope)
        finally:
            if node.finalbody:
                self.exec_block(node.finalbody, scope)

    def assign(self, target: ast.AST, value: Any, scope: dict[str, Any]) -> None:
        if isinstance(target, ast.Name):
            scope[target.id] = value
        elif isinstance(target, ast.Tuple):
            items = self.iterable(value, target)
            if len(items) != len(target.elts):
                raise self.error(target, "ValueError", "unpacking length mismatch")
            for elt, item in zip(target.elts, items, strict=True):
                self.assign(elt, item, scope)
        elif isinstance(target, ast.Subscript):
            container = self.eval(target.value, scope)
            key = self.eval(target.slice, scope)
            if isinstance(container, dict):
                try:
                    container[key] = value
                except TypeError:
                    raise self.error(target, "TypeError", "unhashable dict key") from None
                self.check_size(container)
            elif isinstance(container, list):
                if not isinstance(key, int) or isinstance(key, bool):
                    raise self.error(target, "TypeError", "list indices must be integers")
                try:
                    container[key] = value
                except IndexError:
                    raise self.error(target, "IndexError", "list index out of range") from None
            else:
                raise self.error(target, "TypeError", "object does not support item assignment")
        else:  # pragma: no cover - validator restricts targets
            raise _LimitExceeded("unsupported assignment target")

    # ---------------------------------------------------------------- expressions
    def eval(self, node: ast.AST, scope: dict[str, Any]) -> Any:
        self.tick()
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self.lookup(node, scope)
        if isinstance(node, ast.BinOp):
            return self.binop(
                node.op, self.eval(node.left, scope), self.eval(node.right, scope), node
            )
        if isinstance(node, ast.UnaryOp):
            operand = self.eval(node.operand, scope)
            if isinstance(node.op, ast.Not):
                return not self.truthy(operand)
            return self.wrap(node, lambda: -operand if isinstance(node.op, ast.USub) else +operand)
        if isinstance(node, ast.BoolOp):
            is_and = isinstance(node.op, ast.And)
            value: Any = None
            for sub in node.values:
                value = self.eval(sub, scope)
                if self.truthy(value) != is_and:
                    return value
            return value
        if isinstance(node, ast.Compare):
            left = self.eval(node.left, scope)
            for op, comparator in zip(node.ops, node.comparators, strict=True):
                right = self.eval(comparator, scope)
                if not self.compare(op, left, right, node):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            chosen = node.body if self.truthy(self.eval(node.test, scope)) else node.orelse
            return self.eval(chosen, scope)
        if isinstance(node, ast.Dict):
            out: dict[Any, Any] = {}
            for key_node, value_node in zip(node.keys, node.values, strict=True):
                assert key_node is not None
                key = self.eval(key_node, scope)
                try:
                    out[key] = self.eval(value_node, scope)
                except TypeError:
                    raise self.error(node, "TypeError", "unhashable dict key") from None
            return self.check_size(out)
        if isinstance(node, ast.List):
            return self.check_size([self.eval(e, scope) for e in node.elts])
        if isinstance(node, ast.Tuple):
            return self.check_size(tuple(self.eval(e, scope) for e in node.elts))
        if isinstance(node, ast.Subscript):
            return self.subscript(node, scope)
        if isinstance(node, ast.Call):
            return self.call(node, scope)
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            for value_node in node.values:
                if isinstance(value_node, ast.Constant):
                    parts.append(str(value_node.value))
                else:
                    assert isinstance(value_node, ast.FormattedValue)
                    inner = self.eval(value_node.value, scope)
                    if isinstance(inner, (_Capability, _UserFunction, _Builtin)):
                        parts.append("<callable>")
                    else:
                        parts.append(
                            repr(inner) if value_node.conversion == ord("r") else str(inner)
                        )
                self.check_size("".join(parts))
            return "".join(parts)
        if isinstance(node, (ast.ListComp, ast.DictComp)):
            return self.comprehension(node, scope)
        raise _LimitExceeded(f"unsupported expression {type(node).__name__}")  # pragma: no cover

    def lookup(self, node: ast.Name, scope: dict[str, Any]) -> Any:
        name = node.id
        if name in scope:
            return scope[name]
        if name in self.globals:
            return self.globals[name]
        if name in self.builtins:
            return self.builtins[name]
        raise self.error(node, "NameError", f"name {name!r} is not defined")

    @staticmethod
    def truthy(value: Any) -> bool:
        if isinstance(value, (_Capability, _UserFunction, _Builtin)):
            return True
        return bool(value)

    def wrap(self, node: ast.AST, fn: Callable[[], Any]) -> Any:
        try:
            return self.check_size(fn())
        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            ZeroDivisionError,
            OverflowError,
        ) as exc:
            raise self.error(node, type(exc).__name__, str(exc)[:200]) from None

    def binop(self, op: ast.operator, left: Any, right: Any, node: ast.AST) -> Any:
        limits = self.limits
        for operand in (left, right):
            if isinstance(operand, (_Capability, _UserFunction, _Builtin)):
                raise self.error(node, "TypeError", "unsupported operand")
        if isinstance(op, ast.Add):
            if isinstance(left, (str, list, tuple)) and isinstance(right, type(left)):
                if len(left) + len(right) > limits.max_string:
                    raise _LimitExceeded("sequence size limit exceeded")
            return self.wrap(node, lambda: left + right)
        if isinstance(op, ast.Sub):
            return self.wrap(node, lambda: left - right)
        if isinstance(op, ast.Mult):
            for seq, n in ((left, right), (right, left)):
                if isinstance(seq, (str, list, tuple)) and isinstance(n, int):
                    if len(seq) * max(0, n) > limits.max_string:
                        raise _LimitExceeded("sequence size limit exceeded")
            return self.wrap(node, lambda: left * right)
        if isinstance(op, ast.Div):
            return self.wrap(node, lambda: left / right)
        if isinstance(op, ast.FloorDiv):
            return self.wrap(node, lambda: left // right)
        if isinstance(op, ast.Mod):
            if isinstance(left, str):
                raise self.error(node, "TypeError", "%-formatting is not permitted")
            return self.wrap(node, lambda: left % right)
        if isinstance(op, ast.Pow):
            if isinstance(right, (int, float)) and abs(right) > 64:
                raise _LimitExceeded("exponent limit exceeded")
            return self.wrap(node, lambda: left**right)
        raise self.error(node, "TypeError", "unsupported operator")  # pragma: no cover

    def compare(self, op: ast.cmpop, left: Any, right: Any, node: ast.AST) -> bool:
        if isinstance(op, ast.Is):
            return left is right
        if isinstance(op, ast.IsNot):
            return left is not right
        ops: dict[type, Callable[[Any, Any], Any]] = {
            ast.Eq: lambda a, b: a == b,
            ast.NotEq: lambda a, b: a != b,
            ast.Lt: lambda a, b: a < b,
            ast.LtE: lambda a, b: a <= b,
            ast.Gt: lambda a, b: a > b,
            ast.GtE: lambda a, b: a >= b,
            ast.In: lambda a, b: a in b,
            ast.NotIn: lambda a, b: a not in b,
        }
        fn = ops[type(op)]
        if isinstance(op, (ast.In, ast.NotIn)) and not isinstance(
            right, (str, list, tuple, dict, range)
        ):
            raise self.error(node, "TypeError", "membership test needs a container")
        return bool(self.wrap(node, lambda: fn(left, right)))

    def subscript(self, node: ast.Subscript, scope: dict[str, Any]) -> Any:
        container = self.eval(node.value, scope)
        if not isinstance(container, (dict, list, tuple, str)):
            raise self.error(node, "TypeError", "object is not subscriptable")
        if isinstance(node.slice, ast.Slice):
            if isinstance(container, dict):
                raise self.error(node, "TypeError", "dicts cannot be sliced")
            bounds = []
            for part in (node.slice.lower, node.slice.upper, node.slice.step):
                value = None if part is None else self.eval(part, scope)
                if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
                    raise self.error(node, "TypeError", "slice indices must be integers")
                bounds.append(value)
            if bounds[2] == 0:
                raise self.error(node, "ValueError", "slice step cannot be zero")
            return container[bounds[0] : bounds[1] : bounds[2]]
        key = self.eval(node.slice, scope)
        if isinstance(container, dict):
            try:
                return container[key]
            except KeyError:
                raise self.error(node, "KeyError", repr(key)[:80]) from None
            except TypeError:
                raise self.error(node, "TypeError", "unhashable dict key") from None
        if not isinstance(key, int) or isinstance(key, bool):
            raise self.error(node, "TypeError", "indices must be integers")
        try:
            return container[key]
        except IndexError:
            raise self.error(node, "IndexError", "index out of range") from None

    def iterable(self, value: Any, node: ast.AST) -> list[Any]:
        if isinstance(value, dict):
            items = list(value.keys())
        elif isinstance(value, (list, tuple, str, range)):
            items = list(value)
        else:
            raise self.error(node, "TypeError", "object is not iterable")
        if len(items) > self.limits.max_sequence:
            raise _LimitExceeded("iteration size limit exceeded")
        return items

    def comprehension(self, node: ast.ListComp | ast.DictComp, scope: dict[str, Any]) -> Any:
        local = dict(scope)
        results: list[Any] = []
        pairs: dict[Any, Any] = {}

        def loop(index: int) -> None:
            if index == len(node.generators):
                if isinstance(node, ast.ListComp):
                    results.append(self.eval(node.elt, local))
                    self.check_size(results)
                else:
                    key = self.eval(node.key, local)
                    try:
                        pairs[key] = self.eval(node.value, local)
                    except TypeError:
                        raise self.error(node, "TypeError", "unhashable dict key") from None
                    self.check_size(pairs)
                return
            gen = node.generators[index]
            for item in self.iterable(self.eval(gen.iter, local), node):
                self.tick()
                self.assign(gen.target, item, local)
                if all(self.truthy(self.eval(cond, local)) for cond in gen.ifs):
                    loop(index + 1)

        loop(0)
        return results if isinstance(node, ast.ListComp) else pairs

    # ---------------------------------------------------------------- calls
    def call(self, node: ast.Call, scope: dict[str, Any]) -> Any:
        if isinstance(node.func, ast.Attribute):
            receiver = self.eval(node.func.value, scope)
            args = [self.eval(a, scope) for a in node.args]
            if node.keywords:
                raise self.error(node, "TypeError", "methods do not take keyword arguments")
            return self.method(node, receiver, node.func.attr, args)
        assert isinstance(node.func, ast.Name)
        target = self.lookup(node.func, scope)
        args = [self.eval(a, scope) for a in node.args]
        kwargs = {kw.arg: self.eval(kw.value, scope) for kw in node.keywords if kw.arg}
        if isinstance(target, _UserFunction):
            return self.call_user(target, args, kwargs, node)
        if kwargs:
            raise self.error(node, "TypeError", "keyword arguments are only supported for "
                             "functions defined in the handler")  # fmt: skip
        if isinstance(target, _Builtin):
            return self.wrap(node, lambda: target.func(self, *args))
        if isinstance(target, _Capability):
            try:
                result = target.func(*copy.deepcopy(args))
            except HarnessAbort as exc:
                raise _Abort(str(exc)) from None
            except Exception as exc:  # trusted harness bug: abort, never catchable
                raise _Abort(f"harness capability failed: {type(exc).__name__}") from None
            return self.check_size(copy.deepcopy(result))
        raise self.error(node, "TypeError", f"{node.func.id!r} is not callable")

    def call_user(
        self, fn: _UserFunction, args: list[Any], kwargs: dict[str, Any], node: ast.AST
    ) -> Any:
        params = [a.arg for a in fn.node.args.args]
        defaults = fn.node.args.defaults
        first_default = len(params) - len(defaults)
        if len(args) > len(params):
            raise self.error(node, "TypeError", f"{fn.node.name}() got too many arguments")
        scope: dict[str, Any] = dict(zip(params, args, strict=False))
        for key, value in kwargs.items():
            if key not in params or key in scope:
                raise self.error(node, "TypeError", f"{fn.node.name}() got a bad keyword {key!r}")
            scope[key] = value
        for idx, name in enumerate(params):
            if name not in scope:
                if idx < first_default:
                    raise self.error(node, "TypeError", f"{fn.node.name}() missing {name!r}")
                default = defaults[idx - first_default]
                assert isinstance(default, ast.Constant)
                scope[name] = default.value
        self.depth += 1
        if self.depth > self.limits.max_call_depth:
            raise _LimitExceeded("call depth limit exceeded")
        previous, self.function = self.function, fn.node.name
        try:
            self.exec_block(fn.node.body, scope)
        except _ReturnSignal as ret:
            return ret.value
        finally:
            self.depth -= 1
            self.function = previous
        return None

    def method(self, node: ast.AST, receiver: Any, name: str, args: list[Any]) -> Any:
        allowed = _METHODS.get(type(receiver))
        if allowed is None or name not in allowed:
            raise self.error(node, "TypeError", f"method {name!r} is not available on this value")
        if name == "join" and (len(args) != 1 or not isinstance(args[0], (list, tuple))):
            raise self.error(node, "TypeError", "join() needs a list of strings")
        if name == "update" and (len(args) != 1 or not isinstance(args[0], dict)):
            raise self.error(node, "TypeError", "update() needs a dict")
        if name in ("extend",) and (len(args) != 1 or not isinstance(args[0], (list, tuple))):
            raise self.error(node, "TypeError", "extend() needs a list")
        if name == "replace" and len(args) >= 2 and isinstance(args[1], str):
            if (
                isinstance(receiver, str)
                and len(receiver) * max(1, len(args[1])) > self.limits.max_string
            ):
                raise _LimitExceeded("string size limit exceeded")
        bound = getattr(receiver, name)
        result = self.wrap(node, lambda: bound(*args))
        if name in ("keys", "values", "items"):
            result = [tuple(r) if isinstance(r, tuple) else r for r in result]
        self.check_size(receiver)
        return result


def _as_load(target: ast.expr) -> ast.expr:
    clone = copy.copy(target)
    clone.ctx = ast.Load()  # type: ignore[attr-defined]
    return clone


def _handler_names(handler: ast.ExceptHandler) -> set[str] | None:
    if handler.type is None:
        return None
    if isinstance(handler.type, ast.Tuple):
        return {e.id for e in handler.type.elts if isinstance(e, ast.Name)}
    assert isinstance(handler.type, ast.Name)
    return {handler.type.id}


# ---------------------------------------------------------------- builtins
def _b_range(run: _Run, *args: Any) -> range:
    if not 1 <= len(args) <= 3 or not all(
        isinstance(a, int) and not isinstance(a, bool) for a in args
    ):
        raise TypeError("range() needs 1-3 integer arguments")
    result = range(*args)
    if len(result) > run.limits.max_range:
        raise ValueError("range() is too large")
    return result


def _b_int(run: _Run, value: Any = 0) -> int:
    if isinstance(value, str) and len(value) > 64:
        raise ValueError("integer string is too long")
    if not isinstance(value, (str, int, float, bool)):
        raise TypeError("int() needs a number or string")
    return int(value)


def _b_float(run: _Run, value: Any = 0.0) -> float:
    if isinstance(value, str) and len(value) > 64:
        raise ValueError("float string is too long")
    if not isinstance(value, (str, int, float, bool)):
        raise TypeError("float() needs a number or string")
    return float(value)


def _b_str(run: _Run, value: Any = "") -> str:
    if isinstance(value, (_Capability, _UserFunction, _Builtin)):
        return "<callable>"
    return str(value)


def _b_isinstance(run: _Run, value: Any, target: Any) -> bool:
    targets = target if isinstance(target, tuple) else (target,)
    types: list[type] = []
    for t in targets:
        if not isinstance(t, _Builtin) or t.type_target is None:
            raise TypeError("isinstance() needs approved type names")
        types.extend(t.type_target if isinstance(t.type_target, tuple) else (t.type_target,))
    return isinstance(value, tuple(types))


def _b_sorted(run: _Run, value: Any) -> list[Any]:
    return sorted(run.iterable(value, ast.Pass()))


def _make_builtins() -> dict[str, _Builtin]:
    def seq(fn: Callable[..., Any]) -> Callable[..., Any]:
        return lambda run, *args: fn(*args)

    return {
        "len": _Builtin("len", seq(len)),
        "int": _Builtin("int", _b_int, int),
        "float": _Builtin("float", _b_float, float),
        "str": _Builtin("str", _b_str, str),
        "bool": _Builtin("bool", lambda run, v=False: run.truthy(v), bool),
        "list": _Builtin("list", lambda run, v=(): run.iterable(v, ast.Pass()), list),
        "dict": _Builtin("dict", lambda run, v=None: dict(v or {}), dict),
        "tuple": _Builtin("tuple", lambda run, v=(): tuple(run.iterable(v, ast.Pass())), tuple),
        "abs": _Builtin("abs", seq(abs)),
        "min": _Builtin("min", seq(min)),
        "max": _Builtin("max", seq(max)),
        "sum": _Builtin("sum", lambda run, v: sum(run.iterable(v, ast.Pass()))),
        "round": _Builtin("round", seq(round)),
        "any": _Builtin(
            "any", lambda run, v: any(run.truthy(x) for x in run.iterable(v, ast.Pass()))
        ),
        "all": _Builtin(
            "all", lambda run, v: all(run.truthy(x) for x in run.iterable(v, ast.Pass()))
        ),
        "sorted": _Builtin("sorted", _b_sorted),
        "range": _Builtin("range", _b_range),
        "enumerate": _Builtin(
            "enumerate", lambda run, v: list(enumerate(run.iterable(v, ast.Pass())))
        ),
        "zip": _Builtin(
            "zip",
            lambda run, a, b: list(
                zip(run.iterable(a, ast.Pass()), run.iterable(b, ast.Pass()), strict=False)
            ),
        ),  # fmt: skip
        "isinstance": _Builtin("isinstance", _b_isinstance),
    }


_BUILTINS = _make_builtins()


class RestrictedProgram:
    """A validated handler module that can be *interpreted* (never executed natively).

    Every :meth:`call` / :meth:`constant` evaluates the module-level constants afresh, so calls
    never share state. Arguments are deep-copied; plain Python callables among the arguments are
    treated as trusted harness capabilities.
    """

    def __init__(
        self, source: str, *, filename: str = "<handler>", limits: Limits = DEFAULT_LIMITS
    ):
        self.source = source
        self.filename = filename
        self.limits = limits
        self.sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
        self.tree = validate_source(source, limits)
        self.builtins = _BUILTINS
        self.functions: dict[str, ast.FunctionDef] = {
            n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)
        }
        self.constant_names: list[str] = []
        for stmt in self.tree.body:
            targets = (
                stmt.targets
                if isinstance(stmt, ast.Assign)
                else ([stmt.target] if isinstance(stmt, ast.AnnAssign) else [])
            )
            self.constant_names.extend(t.id for t in targets if isinstance(t, ast.Name))

    def interface(self) -> dict[str, int]:
        return {name: len(fn.args.args) for name, fn in self.functions.items()}

    def _module(self, run: _Run) -> None:
        for name, fn in self.functions.items():
            run.globals[name] = _UserFunction(fn)
        for stmt in self.tree.body:
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                run.exec_stmt(stmt, run.globals)

    def _guard(self, body: Callable[[_Run], Any]) -> CallOutcome:
        run = _Run(self)
        try:
            self._module(run)
            value = _export(body(run))
        except _CandidateError as err:
            return CallOutcome(
                ok=False,
                error_type=err.type_name,
                error_message=sanitize_message(err.message),
                location=f"{self.filename}:{err.location}" if err.location else self.filename,
            )
        except _LimitExceeded as exc:
            return CallOutcome(
                ok=False, error_type="ExecutionLimitExceeded", error_message=str(exc),
                location=f"{self.filename}:{run.where}",
            )  # fmt: skip
        except _Abort as exc:
            return CallOutcome(
                ok=False, error_type="HarnessAbort", error_message=sanitize_message(str(exc)),
                location=f"{self.filename}:{run.where}",
            )  # fmt: skip
        except (_ReturnSignal, _BreakSignal, _ContinueSignal):
            return CallOutcome(
                ok=False, error_type="SyntaxError", error_message="control flow outside a loop"
            )
        except RecursionError:
            return CallOutcome(
                ok=False, error_type="ExecutionLimitExceeded", error_message="nesting too deep"
            )
        except Exception as exc:  # interpreter defect: fail closed, never propagate
            return CallOutcome(
                ok=False, error_type="InterpreterError", error_message=type(exc).__name__
            )
        return CallOutcome(ok=True, value=value)

    def call(self, function: str, *args: Any) -> CallOutcome:
        prepared = [
            _Capability(a) if callable(a) and not isinstance(a, type) else copy.deepcopy(a)
            for a in args
        ]

        def body(run: _Run) -> Any:
            fn = run.globals.get(function)
            if not isinstance(fn, _UserFunction):
                raise _CandidateError("NameError", f"function {function!r} is not defined")
            return run.call_user(fn, prepared, {}, fn.node)

        return self._guard(body)

    def constant(self, name: str) -> CallOutcome:
        def body(run: _Run) -> Any:
            if name not in run.globals or isinstance(run.globals[name], _UserFunction):
                raise _CandidateError("NameError", f"constant {name!r} is not defined")
            return run.globals[name]

        return self._guard(body)


_MAX_EXPORT_DEPTH = 32


def _export(value: Any, depth: int = 0) -> Any:
    """Return a detached JSON-like copy of a candidate value (callables become markers)."""
    if depth > _MAX_EXPORT_DEPTH:
        raise _LimitExceeded("returned value is nested too deeply")
    if isinstance(value, (_Capability, _UserFunction, _Builtin)):
        return "<callable>"
    if isinstance(value, dict):
        return {k: _export(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_export(v, depth + 1) for v in value]
    if isinstance(value, range):
        return list(value)
    return value if isinstance(value, _JSON_SCALARS) else str(value)


def compile_restricted(
    source: str, *, filename: str = "<handler>", limits: Limits = DEFAULT_LIMITS
) -> RestrictedProgram:
    """Validate ``source`` and return an interpretable program (raises RestrictedSourceError)."""
    return RestrictedProgram(source, filename=filename, limits=limits)


def check_interface(program: RestrictedProgram, filename: str) -> list[str]:
    """Errors if ``program`` does not expose the handler's required functions/constants."""
    iface = HANDLER_INTERFACES.get(filename)
    if iface is None:
        return [f"unknown handler {filename!r}"]
    errors: list[str] = []
    found = program.interface()
    for name, arity in iface.functions.items():
        if name not in found:
            errors.append(f"missing required function {name}()")
        elif found[name] != arity:
            errors.append(f"{name}() must take exactly {arity} positional parameter(s)")
    for const in iface.constants:
        if const not in program.constant_names:
            errors.append(f"missing required constant {const}")
    return errors


# --------------------------------------------------------------------------- #
# Scenario verification
# --------------------------------------------------------------------------- #
def _report(passed_n: int, total: int, errors: list[str]) -> dict[str, Any]:
    return {
        "passed": passed_n == total and total > 0 and not errors,
        "assertions_passed": passed_n,
        "assertions_total": total,
        "errors": [sanitize_message(e, 240) for e in errors][:12],
    }


def _run_assertions(scenario_id: str, program: RestrictedProgram) -> dict[str, Any]:
    scenario = get_scenario(scenario_id)
    errors: list[str] = []
    passed_n = 0
    for assertion in scenario.assertions:
        try:
            failure = assertion.check(program)
        except Exception as exc:  # a crashing assertion is a failure, never a pass
            failure = f"{assertion.name}: assertion crashed ({type(exc).__name__})"
        if failure is None:
            passed_n += 1
        else:
            errors.append(f"{assertion.name}: {failure}")
    return _report(passed_n, len(scenario.assertions), errors)


def verify_candidate_source(scenario_id: str, source: str) -> dict[str, Any]:
    """Validate + interpret ``source`` as the scenario's target handler and run its assertions."""
    scenario = get_scenario(scenario_id)
    total = len(scenario.assertions)
    try:
        program = compile_restricted(source, filename=scenario.target_handler)
    except RestrictedSourceError as exc:
        return _report(0, total, [f"patch rejected by static validation: {exc}"])
    problems = check_interface(program, scenario.target_handler)
    if problems:
        return _report(0, total, [f"patch rejected: {p}" for p in problems])
    return _run_assertions(scenario_id, program)


def verify_scenario(
    sandbox: SandboxService,
    scenario_id: str,
    artifacts: Mapping[str, Any],
) -> dict[str, Any]:
    """Deterministically verify ``sandbox`` for ``scenario_id`` (DeterministicVerifier callback).

    Candidate selection:

    1. If a ``PatchProposal`` artifact targets the scenario's handler and its field mappings
       render into a declarative patch, the rendered source is validated and applied to
       ``sandbox`` (a per-run clone) through :meth:`SandboxService.apply_patch`.
    2. Otherwise the sandbox's current handler source is verified as-is; this includes any patch
       applied during the run through ``repo.apply_patch``. An unpatched handler fails honestly.

    Returns ``{passed, assertions_passed, assertions_total, errors}``.
    """
    scenario = get_scenario(scenario_id)
    filename = scenario.target_handler
    notes: list[str] = []
    raw = artifacts.get("PatchProposal") if isinstance(artifacts, Mapping) else None
    if raw is not None:
        try:
            proposal = PatchProposal.model_validate(raw)
        except ValidationError as exc:
            notes.append(f"PatchProposal failed schema validation ({exc.error_count()} errors)")
            proposal = None
        if proposal is not None:
            target = resolve_handler(proposal.target_symbol)
            if target != filename:
                notes.append(
                    f"PatchProposal targets {target or 'an unknown symbol'}, not {filename}"
                )
            else:
                roles = None
                if filename == "iam_policy.py":
                    current = sandbox.program(filename).constant("ROLE_PERMISSIONS")
                    roles = (
                        current.value if current.ok and isinstance(current.value, dict) else None
                    )
                try:
                    rendered = render_declarative_patch(
                        filename,
                        [m.model_dump() for m in proposal.field_mappings],
                        current_role_permissions=roles,
                    )
                except PatchRenderError as exc:
                    notes.append(f"PatchProposal is not a renderable declarative patch: {exc}")
                else:
                    result = sandbox.apply_patch(filename, rendered, origin="verifier")
                    if not result.applied:
                        notes.append("rendered patch was rejected: " + "; ".join(result.errors))
    try:
        program = sandbox.program(filename)
    except RestrictedSourceError as exc:  # pragma: no cover - sandbox only stores valid code
        return _report(0, len(scenario.assertions), [f"current handler is invalid: {exc}"])
    report = _run_assertions(scenario_id, program)
    if not report["passed"] and notes:
        report["errors"] = (report["errors"] + [sanitize_message(n, 240) for n in notes])[:12]
    return report
