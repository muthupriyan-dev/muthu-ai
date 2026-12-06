"""Safe calculator: own tiny parser, no eval()/ast. Only numbers and + - * / % ( ) are understood.
'**' (power) and '//' are rejected on purpose - they can be used to make huge numbers and hang the PC."""
import re
from decimal import Decimal, Context, DivisionByZero, InvalidOperation, Overflow

class CalcError(ValueError):
    pass

_TOKEN = re.compile(r"\s*(\d+\.?\d*|\.\d+|[-+*/%()])")
MAX_LEN, MAX_DEPTH, MAX_OPS, LIMIT = 200, 40, 100, Decimal(10) ** 60
_CTX = Context(prec=28, traps=[DivisionByZero, InvalidOperation, Overflow])

def _tokens(expr):
    pos, out = 0, []
    expr = expr.rstrip()
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        if not m:
            raise CalcError("Only numbers and + - * / % ( ) are allowed.")
        out.append(m.group(1)); pos = m.end()
    return out

class _Parser:
    def __init__(self, toks):
        self.t, self.i, self.depth, self.ops = toks, 0, 0, 0
    def peek(self): return self.t[self.i] if self.i < len(self.t) else None
    def take(self): tok = self.peek(); self.i += 1; return tok
    def expr(self):
        v = self.term()
        while self.peek() in ("+", "-"):
            op = self.take(); r = self.term(); self._op()
            v = _CTX.add(v, r) if op == "+" else _CTX.subtract(v, r)
            self._limit(v)
        return v
    def term(self):
        v = self.unary()
        while self.peek() in ("*", "/", "%"):
            op = self.take()
            if op == "*" and self.peek() == "*":
                raise CalcError("Power (**) is not supported.")
            if op == "/" and self.peek() == "/":
                raise CalcError("'//' is not supported.")
            r = self.unary(); self._op()
            try:
                v = _CTX.multiply(v, r) if op == "*" else _CTX.divide(v, r) if op == "/" else _CTX.remainder(v, r)
            except (DivisionByZero, InvalidOperation):
                raise CalcError("Division by zero.")
            self._limit(v)
        return v
    def unary(self):
        tok = self.peek()
        if tok in ("+", "-"):
            self.take(); self._enter(); v = self.unary(); self.depth -= 1
            return -v if tok == "-" else v
        return self.primary()
    def primary(self):
        tok = self.take()
        if tok is None:
            raise CalcError("Expression ended too early.")
        if tok == "(":
            self._enter(); v = self.expr(); self.depth -= 1
            if self.take() != ")":
                raise CalcError("Missing ')'.")
            return v
        if tok[0].isdigit() or tok[0] == ".":
            return Decimal(tok)
        raise CalcError("Unexpected '%s'." % tok)
    def _enter(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise CalcError("Expression is nested too deeply.")
    def _op(self):
        self.ops += 1
        if self.ops > MAX_OPS:
            raise CalcError("Expression is too long.")
    @staticmethod
    def _limit(v):
        if abs(v) > LIMIT:
            raise CalcError("Result is too large.")

def calculate(expression):
    """Returns the result as a plain string, e.g. '87' or '0.3'."""
    if not isinstance(expression, str) or not expression.strip():
        raise CalcError("Empty expression.")
    if len(expression) > MAX_LEN:
        raise CalcError("Expression is too long.")
    p = _Parser(_tokens(expression))
    value = p.expr()
    if p.peek() is not None:
        raise CalcError("Unexpected '%s'." % p.peek())
    value = value.normalize(_CTX) if value != 0 else Decimal(0)
    text = format(value, "f")
    return text[:-2] if text.endswith(".0") else text
