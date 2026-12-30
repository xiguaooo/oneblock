"""ScratchDSL (code.scratchdsl) parser/validator.

Implements the grammar from AgentWarp docs `scratch-ir-dsl.md` (the richer
EBNF) and accepts the subset spellings used in OneBlock `data-types.md`
(e.g. `control.if`, `var x = 0;` inside a block, `~expr`, `#KIND:"name"`).

This is a real recursive-descent parser: anything it cannot parse raises
DSLError with a 1-based line/column. Unknown opcodes raise code 4002,
undeclared extension categories 4003, bad @pos metadata 4005.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# Core opcode whitelist: category -> known opcode names (Scratch 3 / TurboWarp
# core categories). Not exhaustive over every TurboWarp addon; anything else
# must go through @raw(...) or it is rejected as UNKNOWN_OPCODE (4002).
CORE_OPCODES = {
    "motion": {
        "move_steps", "turn_right", "turn_left", "go_to", "go_to_xy",
        "glide_to", "glide_secs_to_xy", "point_in_direction",
        "point_towards", "change_x_by", "set_x", "change_y_by", "change_y",
        "set_y", "if_on_edge_bounce", "set_rotation_style", "x_position",
        "y_position", "direction",
    },
    "looks": {
        "say_for_secs", "say", "think_for_secs", "think", "show", "hide",
        "switch_costume_to", "next_costume", "switch_backdrop_to",
        "next_backdrop", "change_size_by", "set_size_to",
        "change_effect_by", "set_effect_to", "clear_graphic_effects",
        "go_to_front_back", "go_forward_backward_layers", "costume",
        "backdrop", "size",
    },
    "sound": {
        "play_until_done", "play", "stop_all_sounds",
        "change_effect_by", "set_effect_to", "clear_effects",
        "change_volume_by", "set_volume_to", "volume",
    },
    "event": {
        "when_green_flag", "when_key_pressed", "when_this_sprite_clicked",
        "when_stage_clicked", "when_backdrop_switches_to",
        "when_greater_than", "when_broadcast_received", "broadcast",
        "broadcast_and_wait",
    },
    "control": {
        "wait", "repeat", "forever", "if_then", "if", "if_else",
        "wait_until", "repeat_until", "stop", "start_as_clone",
        "create_clone_of", "delete_this_clone",
    },
    "sensing": {
        "touching_object", "touching_color", "color_is_touching_color",
        "distance_to", "ask_and_wait", "answer", "mouse_x", "mouse_y",
        "mouse_down", "key_pressed", "loudness", "timer", "reset_timer",
        "of", "current", "days_since_2000", "username",
    },
    "operator": {
        "add", "subtract", "multiply", "divide", "random", "gt", "lt",
        "equals", "and", "or", "not", "join", "letter_of", "length",
        "contains", "mod", "round", "math_op",
    },
    "data": {
        "set_variable", "change_variable_by", "show_variable",
        "hide_variable", "add_to_list", "delete_of_list",
        "delete_all_of_list", "insert_at_list", "replace_item_of_list",
        "item_of_list", "item_num_of_list", "length_of_list",
        "list_contains_item", "show_list", "hide_list",
    },
    "procedures": {"call", "definition"},
}

# Known Scratch extension categories: using them without a project
# declaration is EXTENSION_NOT_DECLARED (4003), not UNKNOWN_OPCODE.
EXTENSION_CATEGORIES = {
    "pen", "music", "video_sensing", "text2speech", "translate",
    "makeymakey", "microbit", "ev3", "boost", "wedo2", "gdxfor",
}

C_OPCODES = {
    "control.if_then", "control.if", "control.if_else", "control.repeat",
    "control.repeat_until", "control.forever",
}


class DSLError(Exception):
    def __init__(self, code: int, message: str, line: int, col: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.line = line
        self.col = col


@dataclass
class Token:
    kind: str  # IDENT NUMBER STRING SYMBOL EOF
    value: str
    line: int
    col: int


_TOKEN_RE = re.compile(
    r"""
    (?P<ws>[ \t\r]+)
  | (?P<comment>//[^\n]*)
  | (?P<nl>\n)
  | (?P<string>"(?:\\.|[^"\\])*")
  | (?P<number>-?\d+(?:\.\d+)?)
  | (?P<ident>[A-Za-z_][A-Za-z0-9_-]*)
  | (?P<symbol>[{}();,=@#$%~.:])
    """,
    re.VERBOSE,
)


def tokenize(src: str) -> list[Token]:
    tokens: list[Token] = []
    pos, line, line_start = 0, 1, 0
    while pos < len(src):
        m = _TOKEN_RE.match(src, pos)
        if not m:
            raise DSLError(4001, f"unexpected character {src[pos]!r}",
                           line, pos - line_start + 1)
        kind = m.lastgroup
        text = m.group()
        col = pos - line_start + 1
        if kind == "nl":
            line += 1
            line_start = m.end()
        elif kind in ("ws", "comment"):
            pass
        elif kind == "string":
            tokens.append(Token("STRING", text, line, col))
        elif kind == "number":
            tokens.append(Token("NUMBER", text, line, col))
        elif kind == "ident":
            tokens.append(Token("IDENT", text, line, col))
        else:
            tokens.append(Token("SYMBOL", text, line, col))
        pos = m.end()
    tokens.append(Token("EOF", "", line, pos - line_start + 1))
    return tokens


@dataclass
class ParseResult:
    blocks_count: int = 0
    scripts: int = 0
    declarations: list = field(default_factory=list)
    custom_defs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


class Parser:
    def __init__(self, src: str, declared_extensions=()):
        self.src = src
        self.tokens = tokenize(src)
        self.i = 0
        self.result = ParseResult()
        self.declared_extensions = set(declared_extensions)

    # -- token helpers -------------------------------------------------
    def peek(self, ahead: int = 0) -> Token:
        return self.tokens[min(self.i + ahead, len(self.tokens) - 1)]

    def next(self) -> Token:
        tok = self.tokens[self.i]
        if tok.kind != "EOF":
            self.i += 1
        return tok

    def error(self, msg: str, tok: Token | None = None, code: int = 4001):
        tok = tok or self.peek()
        raise DSLError(code, msg, tok.line, tok.col)

    def expect_symbol(self, sym: str, code: int = 4001) -> Token:
        tok = self.peek()
        if tok.kind != "SYMBOL" or tok.value != sym:
            self.error(f"expected {sym!r}, got {tok.value!r}", tok, code)
        return self.next()

    def accept_symbol(self, sym: str) -> bool:
        tok = self.peek()
        if tok.kind == "SYMBOL" and tok.value == sym:
            self.next()
            return True
        return False

    def expect_ident(self, what: str = "identifier") -> Token:
        tok = self.peek()
        if tok.kind != "IDENT":
            self.error(f"expected {what}, got {tok.value!r}", tok)
        return self.next()

    # -- entry ---------------------------------------------------------
    def parse(self) -> ParseResult:
        while self.peek().kind != "EOF":
            self.top_item()
        return self.result

    def top_item(self):
        tok = self.peek()
        if tok.kind == "IDENT" and tok.value in ("var", "list", "broadcast"):
            self.declaration()
            return
        # annotations then hat
        while self.peek().kind == "SYMBOL" and self.peek().value == "@":
            nxt = self.peek(1)
            if nxt.kind == "IDENT" and nxt.value == "pos":
                self.pos_annotation()
            elif nxt.kind == "IDENT" and nxt.value == "note":
                self.note_annotation()
            else:
                break
        self.script()

    def declaration(self):
        kw = self.next()  # var|list|broadcast
        name = self.expect_ident("declaration name")
        if self.accept_symbol("="):
            self.literal()
        # optional @cloud / @monitor(...)
        while self.accept_symbol("@"):
            ann = self.expect_ident("declaration annotation")
            if ann.value == "monitor":
                self.expect_symbol("(")
                self.kv_list()
                self.expect_symbol(")")
            elif ann.value != "cloud":
                self.error(f"unknown declaration annotation @{ann.value}", ann)
        self.expect_symbol(";")
        self.result.declarations.append(
            {"kind": kw.value, "name": name.value, "line": kw.line})

    def pos_annotation(self):
        at = self.next()  # @
        self.next()  # pos
        try:
            self.expect_symbol("(", code=4005)
            x = self.peek()
            if x.kind != "NUMBER" or "." in x.value:
                self.error("@pos x must be an integer", x, code=4005)
            self.next()
            self.expect_symbol(",", code=4005)
            y = self.peek()
            if y.kind != "NUMBER" or "." in y.value:
                self.error("@pos y must be an integer", y, code=4005)
            self.next()
            self.expect_symbol(")", code=4005)
        except DSLError as e:
            if e.code != 4005:
                raise DSLError(4005, f"invalid @pos metadata: {e.message}",
                               at.line, at.col)
            raise

    def note_annotation(self):
        self.next()  # @
        self.next()  # note
        self.expect_symbol("(")
        tok = self.peek()
        if tok.kind != "STRING":
            self.error("@note expects a string literal", tok, code=4005)
        self.next()
        self.expect_symbol(")")

    def script(self):
        at = self.peek()
        if not (at.kind == "SYMBOL" and at.value == "@"):
            self.error("expected @event.* hat or @custom.define", at)
        self.next()  # @
        first = self.expect_ident("hat opcode")
        if first.value == "custom":
            self.expect_symbol(".")
            define = self.expect_ident("'define'")
            if define.value != "define":
                self.error("expected @custom.define", define)
            name = self.expect_ident("custom block name")
            self.expect_symbol("(")
            self.param_list()
            self.expect_symbol(")")
            if self.peek().kind == "IDENT" and self.peek().value == "warp":
                self.next()
            self.result.custom_defs.append(name.value)
        else:
            self.expect_symbol(".")
            second = self.expect_ident("hat opcode name")
            opcode = f"{first.value}.{second.value}"
            self.check_opcode(opcode, first)
            self.expect_symbol("(")
            self.arg_list()
            self.expect_symbol(")")
        self.result.blocks_count += 1
        self.result.scripts += 1
        self.block_body()

    def param_list(self):
        if self.peek().kind == "SYMBOL" and self.peek().value == ")":
            return
        while True:
            tok = self.peek()
            # agentwarp grammar: (num_str|bool) ident [= literal]
            # oneblock grammar: plain ident list. Accept both.
            if tok.kind == "IDENT" and tok.value in ("num_str", "bool"):
                self.next()
                self.expect_ident("parameter name")
            else:
                self.expect_ident("parameter name")
            if self.accept_symbol("="):
                self.literal()
            if not self.accept_symbol(","):
                break

    def block_body(self):
        if self.accept_symbol("{"):
            while not (self.peek().kind == "SYMBOL"
                       and self.peek().value == "}"):
                if self.peek().kind == "EOF":
                    self.error("unterminated block, expected '}'")
                self.statement()
            self.next()  # }
        else:
            # brace-less body (agentwarp grammar allows { statement });
            # only valid until next top item / EOF -- require at least the
            # caller to have consumed a hat; statements are self-delimiting.
            while self.peek().kind != "EOF" and not self._starts_top_item():
                self.statement()

    def _starts_top_item(self) -> bool:
        tok = self.peek()
        if tok.kind == "IDENT" and tok.value in ("var", "list", "broadcast"):
            # ambiguous with in-block var; top-level only after a script,
            # treat as statement to be safe
            return False
        if tok.kind == "SYMBOL" and tok.value == "@":
            nxt = self.peek(1)
            return nxt.kind == "IDENT" and nxt.value in (
                "pos", "note", "event", "custom")
        return False

    def statement(self):
        while (self.peek().kind == "SYMBOL" and self.peek().value == "@"
               and self.peek(1).kind == "IDENT"
               and self.peek(1).value == "note"):
            self.note_annotation()
        tok = self.peek()
        if tok.kind == "SYMBOL" and tok.value == "@":
            # @raw(...)
            self.next()
            raw = self.expect_ident("'raw'")
            if raw.value != "raw":
                self.error(f"unexpected @{raw.value} in statement", raw)
            self.raw_args()
            self.expect_symbol(";")
            self.result.blocks_count += 1
            return
        if tok.kind == "IDENT" and tok.value == "var":
            # in-block var statement (oneblock data-types grammar)
            self.next()
            self.expect_ident("variable name")
            self.expect_symbol("=")
            self.expr()
            self.expect_symbol(";")
            return
        if tok.kind == "IDENT" and tok.value == "call":
            self.next()
            self.expect_ident("custom block name")
            self.expect_symbol("(")
            self.arg_list()
            self.expect_symbol(")")
            self.expect_symbol(";")
            self.result.blocks_count += 1
            return
        # qualified opcode: c-block or simple statement
        first = self.expect_ident("opcode category")
        self.expect_symbol(".")
        second = self.expect_ident("opcode name")
        opcode = f"{first.value}.{second.value}"
        self.check_opcode(opcode, first)
        self.expect_symbol("(")
        self.arg_list()
        self.expect_symbol(")")
        self.result.blocks_count += 1
        if opcode in C_OPCODES:
            if opcode == "control.forever" and self.peek().value != "{":
                pass  # forever may have empty arg list then block
            self.expect_symbol("{")
            while not (self.peek().kind == "SYMBOL"
                       and self.peek().value == "}"):
                if self.peek().kind == "EOF":
                    self.error("unterminated C-block, expected '}'")
                self.statement()
            self.next()  # }
            if self.peek().kind == "IDENT" and self.peek().value == "else":
                self.next()
                self.expect_symbol("{")
                while not (self.peek().kind == "SYMBOL"
                           and self.peek().value == "}"):
                    if self.peek().kind == "EOF":
                        self.error("unterminated else block, expected '}'")
                    self.statement()
                self.next()
        else:
            self.expect_symbol(";")

    def raw_args(self):
        self.expect_symbol("(")
        tok = self.peek()
        if tok.kind != "STRING":
            self.error("@raw expects an opcode string", tok)
        self.next()
        self.expect_symbol(",")
        self.json_object()
        self.expect_symbol(")")

    def json_object(self):
        # Re-scan the raw source slice for a balanced JSON object and parse
        # it with json.loads so payloads are truly validated.
        tok = self.peek()
        if not (tok.kind == "SYMBOL" and tok.value == "{"):
            self.error("@raw payload must be a JSON object", tok)
        # Find byte offset of this token by line/col
        lines = self.src.split("\n")
        offset = sum(len(l) + 1 for l in lines[:tok.line - 1]) + tok.col - 1
        depth = 0
        in_str = False
        esc = False
        i = offset
        while i < len(self.src):
            ch = self.src[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth != 0:
            self.error("unterminated @raw JSON object", tok)
        text = self.src[offset:i + 1]
        try:
            json.loads(text)
        except json.JSONDecodeError as e:
            self.error(f"invalid @raw JSON payload: {e.msg}", tok)
        # advance token cursor past tokens inside the object
        end_line = tok.line + text.count("\n")
        last_nl = text.rfind("\n")
        end_col = (len(text) - last_nl) if last_nl >= 0 else tok.col + len(text)
        while True:
            t = self.peek()
            if t.kind == "EOF" or (t.line, t.col) >= (end_line, end_col):
                break
            self.next()

    def arg_list(self):
        if self.peek().kind == "SYMBOL" and self.peek().value == ")":
            return
        seen = set()
        while True:
            # named arg? ident '=' (but not a reporter/variable expr)
            if (self.peek().kind == "IDENT"
                    and self.peek(1).kind == "SYMBOL"
                    and self.peek(1).value == "="):
                name = self.next()
                if name.value in seen:
                    self.error(f"duplicate argument {name.value!r}",
                               name, code=4004)
                seen.add(name.value)
                self.next()  # =
            self.expr()
            if not self.accept_symbol(","):
                break

    def kv_list(self):
        while True:
            self.expect_ident("key")
            self.expect_symbol("=")
            self.literal()
            if not self.accept_symbol(","):
                break

    def literal(self):
        tok = self.peek()
        if tok.kind in ("NUMBER", "STRING"):
            self.next()
            return
        if tok.kind == "IDENT" and tok.value in ("true", "false"):
            self.next()
            return
        self.error(f"expected literal, got {tok.value!r}", tok)

    def expr(self):
        tok = self.peek()
        if tok.kind == "SYMBOL" and tok.value == "~":
            self.next()
            self.expr()
            return
        if tok.kind == "SYMBOL" and tok.value == "#":
            self.next()
            self.expect_ident("reference kind")
            self.expect_symbol(":")
            s = self.peek()
            if s.kind != "STRING":
                self.error("reference expects a string name", s)
            self.next()
            return
        if tok.kind == "SYMBOL" and tok.value in ("$", "%"):
            self.next()
            self.expect_ident("variable/parameter name")
            return
        if tok.kind == "SYMBOL" and tok.value == "@":
            # @list ref or @raw(...) reporter
            nxt = self.peek(1)
            if nxt.kind == "IDENT" and nxt.value == "raw":
                self.next()
                self.next()
                self.raw_args()
                self.result.blocks_count += 1
                return
            self.next()
            self.expect_ident("list name")
            return
        if tok.kind == "SYMBOL" and tok.value == "(":
            self.next()
            self.expr()
            self.expect_symbol(")")
            return
        if tok.kind in ("NUMBER", "STRING"):
            self.next()
            return
        if tok.kind == "IDENT":
            if tok.value in ("true", "false"):
                self.next()
                return
            # reporter call qualified_op(...) or bare ident
            if (self.peek(1).kind == "SYMBOL"
                    and self.peek(1).value == "."):
                first = self.next()
                self.next()  # .
                second = self.expect_ident("opcode name")
                opcode = f"{first.value}.{second.value}"
                self.check_opcode(opcode, first)
                self.expect_symbol("(")
                self.arg_list()
                self.expect_symbol(")")
                self.result.blocks_count += 1
                return
            self.next()
            return
        self.error(f"expected expression, got {tok.value!r}", tok)

    def check_opcode(self, opcode: str, tok: Token):
        category, _, name = opcode.partition(".")
        if category in CORE_OPCODES:
            if name not in CORE_OPCODES[category]:
                self.error(f"unknown opcode {opcode!r}", tok, code=4002)
            return
        if category in EXTENSION_CATEGORIES:
            if category not in self.declared_extensions:
                self.error(
                    f"extension {category!r} not declared in project",
                    tok, code=4003)
            return
        self.error(f"unknown opcode {opcode!r}", tok, code=4002)


def parse_ir(src: str, declared_extensions=()) -> ParseResult:
    if not isinstance(src, str):
        raise DSLError(4001, "ir must be a string", 1, 1)
    return Parser(src, declared_extensions).parse()
