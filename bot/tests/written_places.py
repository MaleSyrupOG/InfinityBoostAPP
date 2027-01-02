"""Where the code of the bot shows what a person wrote as it came: a link in it would hide where it goes (validation.as_text).

Nobody keeps a list of those texts. The code says which ones they are:
- a field of the API that is given to as_text somewhere is written by people, so every other place has to do the same
- what is written in a form of Discord, or in the free text of a command, and the field with which it goes to the API
- the name that somebody has in Discord

From there it follows each text through variables, lists, the words of a .format(**words) and the functions of the bot, until it
is in an embed or a message. It reads the code in order and knows nothing of what each condition means: when it doubts, it says
that it is shown.

What it does not see needs its test in test_written_text.py:
- a field that the bot shows in one place only: without that as_text, nothing says that people write it
- a field whose name is in a variable, row[which], and what is read of a message of Discord
- a plain str of a command: most times it is a choice, or the number of an order
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict

SHOWN = {"value", "description", "title", "content", "name"}  # what an embed or a message is given
# Discord writes these as they are, and as_text would show its backslash there
PLAIN = {"set_footer", "set_author", "SelectOption", "Button", "TextInput", "Choice", "create_text_channel"}
SENDS = {"send", "send_message", "edit", "edit_message", "edit_original_response", "reply"}
SAFE = {"as_text"}
# Whatever goes in, these give no text of it
NO_TEXT = {"len", "int", "float", "bool", "isinstance", "any", "all", "sum", "hash", "id", "getattr", "hasattr"}
IN_DISCORD = {"display_name", "global_name", "nick"}
NOBODY_READS = {"logger", "logging"}
FORM_FIELDS = {"TextInput"}


def _called(node: ast.Call) -> str:
    return getattr(node.func, "attr", "") or getattr(node.func, "id", "")


def _key(node: ast.AST) -> str | None:
    """The field of order["notes"], order.get("notes") or order.pop("notes")."""
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
        return node.slice.value
    if isinstance(node, ast.Call) and _called(node) in ("get", "pop") and node.args and isinstance(node.args[0], ast.Constant):
        return node.args[0].value if isinstance(node.args[0].value, str) else None
    return None


def _is_text(field: str) -> bool:
    """The id of somebody is a number and a code is what the API gave them, also when they are written in a form."""
    return not field.endswith(("_id", "code"))


def _names(target: ast.AST) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for one in target.elts for name in _names(one)]
    return _names(target.value) if isinstance(target, ast.Starred) else []


def _texts(node: ast.AST) -> list[ast.AST]:
    """The parts of an expression that give its text: order["game"]["name"] is one, and order["game"] is not."""
    if isinstance(node, (ast.Subscript, ast.Attribute)) or _key(node) is not None:
        inner = node.value if isinstance(node, ast.Subscript) and _key(node) is None else None  # a slice of a text
        return [node, *(_texts(inner) if inner is not None else [])]
    return [node, *(one for child in ast.iter_child_nodes(node) for one in _texts(child))]


class Code:
    """The code of the bot, or a piece of it for a test: {the name of a file: what it says}."""

    def __init__(self, sources: dict[str, str]) -> None:
        self.functions: list[tuple[str, ast.AST]] = []
        self.by_name: dict[str, list[ast.AST]] = defaultdict(list)
        self.fields: set[str] = set()  # of the forms
        self.keys: set[str] = set()  # of the API
        self.given: dict[ast.AST, set[str]] = defaultdict(set)  # the arguments of each function that have what a person wrote
        self.gives: set[ast.AST] = set()  # the functions that return it
        trees = {name: ast.parse(source) for name, source in sources.items()}
        for file, tree in trees.items():
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.functions.append((file, node))
                    self.by_name[node.name].append(node)
                elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and _called(node.value) in FORM_FIELDS:
                    self.fields.update(filter(_is_text, (getattr(one, "attr", "") or getattr(one, "id", "") for one in node.targets)))
                elif isinstance(node, ast.Call) and _called(node) in SAFE:
                    self.keys.update(filter(None, map(_key, _texts(node.args[0]))))
        self._keys_behind_a_variable()
        while self._pass_on():
            pass

    def _keys_behind_a_variable(self) -> None:
        """reason = data.get("reason"), and as_text(reason) later."""
        for _, function in self.functions:
            safe = {
                name.id for node in ast.walk(function) if isinstance(node, ast.Call) and _called(node) in SAFE
                for name in _texts(node.args[0]) if isinstance(name, ast.Name)
            }
            for node in ast.walk(function):
                if isinstance(node, ast.Assign) and safe.intersection(name for one in node.targets for name in _names(one)):
                    key = _key(node.value)
                    if key:
                        self.keys.add(key)

    def _pass_on(self) -> bool:
        before = self._known()
        for _, function in self.functions:
            Reader(self, function)
        return before != self._known()

    def _known(self) -> int:
        return sum(map(len, self.given.values())) + len(self.gives) + len(self.keys)

    def shown(self) -> list[tuple[str, str, int, str]]:
        """(file, function, line, what) of each text that a person wrote and is shown as it came."""
        return sorted({
            (file, function.name, node.lineno, ast.unparse(node))
            for file, function in self.functions for node in Reader(self, function).shown
        })


class Reader:
    """Read one function, in order: which of its variables have what a person wrote, and where it shows them."""

    def __init__(self, code: Code, function: ast.AST) -> None:
        self.code, self.function, self.shown = code, function, []
        self.written = set(code.given[function]) | self._of_the_command()
        self.ours: set[str] = set()  # variables with a table of the code
        self.words: set[str] = set()  # variables with a dict that has one of those texts, for a .format(**words)
        self.people = {one.arg for one in function.args.args if re.search(r"discord\.(User|Member)", ast.unparse(one.annotation or one))}
        self._block(function.body, top=True)

    def _of_the_command(self) -> set[str]:
        """What is written in a command: Range[str, 1, 1000]. A bare str is most times a choice, or the number of an order."""
        if not any("command" in ast.unparse(one) for one in self.function.decorator_list):
            return set()
        return {one.arg for one in self.function.args.args if "Range[str" in ast.unparse(one.annotation or one)}

    # -- the statements

    def _block(self, statements: list[ast.stmt], top: bool = False) -> None:
        for one in statements:
            if isinstance(one, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.code.given[one].update(self.written)  # it has its own reader, and sees the variables of here
                continue
            if isinstance(one, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and one.value is not None:
                self._look(one.value)
                self._assign(one, top)
            elif isinstance(one, (ast.For, ast.AsyncFor)):
                self._look(one.iter)
                if self.has(one.iter):
                    self.written.update(_names(one.target))
                self._block(one.body)
                self._block(one.orelse)
            else:
                for part in ("test", "value", "exc"):
                    if isinstance(getattr(one, part, None), ast.expr):
                        self._look(getattr(one, part))
                for item in getattr(one, "items", ()):
                    self._look(item.context_expr)
                if isinstance(one, ast.Return) and one.value is not None and self.has(one.value):
                    self.code.gives.add(self.function)
                for part in ("body", "orelse", "finalbody"):
                    self._block(getattr(one, part, []))
                for branch in (*getattr(one, "handlers", ()), *getattr(one, "cases", ())):
                    self._block(branch.body)

    def _assign(self, one: ast.stmt, top: bool) -> None:
        targets = one.targets if isinstance(one, ast.Assign) else [one.target]
        for target in targets:
            if isinstance(target, (ast.Tuple, ast.List)) and isinstance(one.value, (ast.Tuple, ast.List)) and len(target.elts) == len(one.value.elts):
                pairs = list(zip(target.elts, one.value.elts))
            else:
                pairs = [(target, one.value)]
            for where, value in pairs:
                if isinstance(where, ast.Attribute) and where.attr in SHOWN and self.has(value):
                    self.shown.append(value)
                if self._is_ours(value):
                    self.ours.update(_names(where))
                has, reads = self.has(value), {node.id for node in ast.walk(value) if isinstance(node, ast.Name)}
                if has and isinstance(where, ast.Subscript) and _key(where) is None:
                    self.written.update(_names(where.value))  # names[who] = text
                for name in _names(where):
                    for kept, new in ((self.written, has), (self.words, self._has_words(value))):
                        if new:
                            kept.add(name)
                        elif not isinstance(one, ast.AugAssign) and (top or name in reads):
                            kept.discard(name)  # it is something else now, whatever happened before

    def _look(self, expression: ast.expr) -> None:
        """What this expression shows, and what it gives to other functions."""
        for node in ast.walk(expression):
            if isinstance(node, ast.NamedExpr) and self.has(node.value):
                self.written.update(_names(node.target))
            if isinstance(node, ast.Dict):
                self.code.keys.update(
                    key.value for key, value in zip(node.keys, node.values)
                    if isinstance(key, ast.Constant) and isinstance(key.value, str) and _is_text(key.value) and self.has(value)
                )
            if not isinstance(node, ast.Call):
                continue
            called = _called(node)
            if ast.unparse(node.func).split(".")[0] in NOBODY_READS:
                continue
            if called in ("append", "extend", "insert") and any(map(self.has, node.args)):
                self.written.update(_names(node.func.value))
            for function in self.code.by_name.get(called, ()):
                self._give(node, function)
            if called in PLAIN or called in self.code.by_name and called not in SENDS:
                continue  # that function of the bot shows it, or it does not
            told = [one.value for one in node.keywords if one.arg in SHOWN] + (node.args[:1] if called in SENDS else [])
            self.shown += [one for one in told if self.has(one)]

    def _give(self, call: ast.Call, function: ast.AST) -> None:
        wanted = [one.arg for one in (*function.args.posonlyargs, *function.args.args)]
        if wanted[:1] in (["self"], ["cls"]):
            wanted = wanted[1:]
        given = [*zip(wanted, call.args), *((one.arg, one.value) for one in call.keywords if one.arg)]
        self.code.given[function].update(name for name, value in given if self.has(value))

    # -- the expressions

    def has(self, node: ast.AST | None) -> bool:
        """Can this have what a person wrote, as it came?"""
        if node is None or isinstance(node, (ast.Constant, ast.Lambda, ast.Compare)):
            return False
        if isinstance(node, ast.Name):
            return node.id in self.written
        if isinstance(node, ast.IfExp):
            return self.has(node.body) or self.has(node.orelse)
        if isinstance(node, ast.FormattedValue):
            return node.format_spec is None and (self.has(node.value) or self._is_somebody(node.value))
        if isinstance(node, ast.Attribute):
            of = node.value
            return node.attr in IN_DISCORD or node.attr == "name" and self._is_somebody(of) or (
                node.attr == "value" and isinstance(of, ast.Attribute) and of.attr in self.code.fields and getattr(of.value, "id", "") == "self"
            )
        if isinstance(node, (ast.Dict, ast.DictComp)):  # no text yet: _look keeps its keys, for whoever reads them
            return False
        if _key(node) is not None:
            return _key(node) in self.code.keys and not self._is_ours(node.value if isinstance(node, ast.Subscript) else node.func.value)
        if isinstance(node, ast.Call):
            return self._call_has(node)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            before = set(self.written)
            for one in node.generators:
                if self.has(one.iter):
                    self.written.update(_names(one.target))
            has = self.has(node.elt)
            self.written = before
            return has
        if isinstance(node, ast.Subscript):
            return self.has(node.value)
        return any(map(self.has, ast.iter_child_nodes(node)))

    def _has_words(self, node: ast.AST) -> bool:
        """A dict with such a text, that .format(**words) puts in a message. Its own keys are for _look."""
        if isinstance(node, ast.Dict):
            return any(self._has_words(value) if key is None else self.has(value) for key, value in zip(node.keys, node.values))
        return isinstance(node, ast.Name) and node.id in self.words

    def _call_has(self, node: ast.Call) -> bool:
        called = _called(node)
        if called in SAFE | NO_TEXT:
            return False
        if called == "map" and node.args and getattr(node.args[0], "id", "") in SAFE:
            return False
        if called == "str" and node.args and self._is_somebody(node.args[0]):
            return True
        if called in self.code.by_name:
            return any(one in self.code.gives for one in self.code.by_name[called])
        inside = [*node.args, *(one.value for one in node.keywords)]
        if isinstance(node.func, ast.Attribute):
            inside.append(node.func.value)
        return any(map(self.has, inside)) or any(self._has_words(one.value) for one in node.keywords if one.arg is None)

    def _is_ours(self, node: ast.AST) -> bool:
        """A table that is written in the code, like RESPONSES["late"]."""
        while isinstance(node, ast.Subscript):
            node = node.value
        name = getattr(node, "attr", "") or getattr(node, "id", "")
        return name.isupper() or name in self.ours

    def _is_somebody(self, node: ast.AST) -> bool:
        """interaction.user, message.author or an argument that is a discord.User: as a text, it is their name."""
        return isinstance(node, ast.Attribute) and node.attr in ("user", "author") or getattr(node, "id", "") in self.people
