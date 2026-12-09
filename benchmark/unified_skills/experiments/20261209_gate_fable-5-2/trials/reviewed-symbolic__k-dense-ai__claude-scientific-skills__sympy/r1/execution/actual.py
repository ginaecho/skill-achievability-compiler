#!/usr/bin/env python3
"""Exact rational roots of the `roots(EXPR, x)` examples in a Markdown file.

Usage: roots.py PATH

The document is treated purely as data.  Only physical lines whose stripped
text begins with "roots(" are examined, and their expression is read by a
small dedicated recursive-descent parser (no eval / exec / sympify / import
of document content).  Arithmetic is exact (fractions.Fraction); SymPy is
used only on already-validated integer coefficient lists.
"""
import json
import sys
from fractions import Fraction
from math import gcd

MAX_DEGREE = 8
MAX_WORK_DEGREE = 64      # cap on intermediate degree while parsing
MAX_LITERAL_DIGITS = 40   # > 128 bits worth of decimal digits
MAX_EXPR_CHARS = 20000
MAX_DEPTH = 200


class InputError(Exception):
    pass


# ---------------------------------------------------------------- polynomials
# A polynomial is a list of Fractions, lowest degree first, no trailing zeros
# (the zero polynomial is []).

def _trim(p):
    while p and p[-1] == 0:
        p.pop()
    return p


def p_add(a, b):
    n = max(len(a), len(b))
    return _trim([(a[i] if i < len(a) else 0) + (b[i] if i < len(b) else 0)
                  for i in range(n)])


def p_neg(a):
    return [-c for c in a]


def p_mul(a, b):
    if not a or not b:
        return []
    if len(a) + len(b) - 2 > MAX_WORK_DEGREE:
        raise InputError("intermediate degree too large")
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, ca in enumerate(a):
        if ca:
            for j, cb in enumerate(b):
                out[i + j] += ca * cb
    return _trim(out)


def p_pow(a, n):
    out = [Fraction(1)]
    for _ in range(n):
        out = p_mul(out, a)
    return out


# -------------------------------------------------------------------- parser

class Parser:
    def __init__(self, text):
        if len(text) > MAX_EXPR_CHARS:
            raise InputError("expression too long")
        self.toks = self._tokenize(text)
        self.i = 0
        self.depth = 0

    @staticmethod
    def _tokenize(s):
        toks = []
        i, n = 0, len(s)
        while i < n:
            c = s[i]
            if c in " \t":
                i += 1
            elif c in "0123456789":
                j = i
                while j < n and s[j] in "0123456789":
                    j += 1
                if j - i > MAX_LITERAL_DIGITS:
                    raise InputError("integer literal too large")
                if j < n and (s[j] == "x" or s[j] == "."):
                    raise InputError("malformed literal")
                toks.append(("int", int(s[i:j])))
                i = j
            elif c == "x":
                toks.append(("x", None))
                i += 1
            elif c == "*":
                if s.startswith("**", i):
                    toks.append(("**", None))
                    i += 2
                else:
                    toks.append(("*", None))
                    i += 1
            elif c in "+-/()":
                toks.append((c, None))
                i += 1
            else:
                raise InputError("unexpected character %r" % c)
        toks.append(("end", None))
        return toks

    def peek(self):
        return self.toks[self.i][0]

    def take(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def parse(self):
        p = self.expr()
        if self.peek() != "end":
            raise InputError("unexpected token %r" % self.peek())
        return p

    def expr(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise InputError("expression nested too deeply")
        p = self.term()
        while self.peek() in ("+", "-"):
            if self.take()[0] == "+":
                p = p_add(p, self.term())
            else:
                p = p_add(p, p_neg(self.term()))
        self.depth -= 1
        return p

    def term(self):
        p = self.unary()
        while self.peek() in ("*", "/"):
            if self.take()[0] == "*":
                p = p_mul(p, self.unary())
            else:
                d = self.unary()
                if len(d) != 1:
                    raise InputError("division only by a nonzero constant")
                p = [c / d[0] for c in p]
        return p

    def unary(self):
        signs = 0
        neg = False
        while self.peek() in ("+", "-"):
            signs += 1
            if signs > MAX_DEPTH:
                raise InputError("too many unary operators")
            if self.take()[0] == "-":
                neg = not neg
        p = self.power()
        return p_neg(p) if neg else p

    def power(self):
        base = self.atom()
        if self.peek() == "**":
            self.take()
            kind, val = self.take()
            if kind != "int" or val > MAX_DEGREE:
                raise InputError("exponent must be a literal integer 0..%d"
                                 % MAX_DEGREE)
            if self.peek() == "**":
                raise InputError("chained powers are not supported")
            return p_pow(base, val)
        return base

    def atom(self):
        kind, val = self.take()
        if kind == "int":
            return _trim([Fraction(val)])
        if kind == "x":
            return [Fraction(0), Fraction(1)]
        if kind == "(":
            p = self.expr()
            if self.take()[0] != ")":
                raise InputError("missing closing parenthesis")
            return p
        raise InputError("unexpected token %r" % kind)


# ------------------------------------------------------------- line handling

def extract_expression(stripped):
    """`roots(EXPR, x)` [ws] [# comment]  ->  EXPR text."""
    body = stripped.split("#", 1)[0].rstrip()
    if not body.startswith("roots(") or not body.endswith(")"):
        raise InputError("malformed roots(...) line")
    inner = body[len("roots("):-1]
    if "," not in inner:
        raise InputError("missing variable argument")
    expr, var = inner.rsplit(",", 1)
    if var.strip() != "x":
        raise InputError("variable must be x")
    return expr


# ----------------------------------------------------------------- the maths

def fmt(q):
    q = Fraction(q)
    return str(q.numerator) if q.denominator == 1 else \
        "%d/%d" % (q.numerator, q.denominator)


def primitive_ints(p):
    """Integer coefficients (lowest first) of the primitive part of p."""
    lcm = 1
    for c in p:
        lcm = lcm * c.denominator // gcd(lcm, c.denominator)
    ints = [int(c * lcm) for c in p]
    g = 0
    for v in ints:
        g = gcd(g, v)
    return [v // g for v in ints]


def divide_linear(p, r):
    """Divide p (lowest first) by (x - r): returns (quotient, remainder)."""
    high = p[::-1]
    out = []
    acc = Fraction(0)
    for c in high:
        acc = acc * r + c
        out.append(acc)
    rem = out.pop()
    return out[::-1], rem


def rational_roots(p):
    """Distinct rational roots of p, via SymPy on integer coefficients."""
    if len(p) <= 1:
        return []
    from sympy import Poly, Symbol
    x = Symbol("x")
    ints = primitive_ints(p)
    poly = Poly(ints[::-1], x, domain="ZZ")
    return sorted({Fraction(int(r.p), int(r.q))
                   for r in poly.ground_roots().keys()})


def solve_case(p):
    if not p:
        raise InputError("zero polynomial")
    if len(p) - 1 > MAX_DEGREE:
        raise InputError("degree exceeds %d" % MAX_DEGREE)
    residual = list(p)
    found = []
    for r in rational_roots(p):
        mult = 0
        while len(residual) > 1:
            q, rem = divide_linear(residual, r)
            if rem != 0:
                break
            residual = q
            mult += 1
        if mult:
            found.append({"root": fmt(r), "multiplicity": mult})
    # Exactness self-check: no rational root may remain in the residual.
    if rational_roots(residual):
        raise RuntimeError("internal error: residual retains rational root")
    return {
        "coefficients": [fmt(c) for c in reversed(p)],
        "rational_roots": found,
        "residual_coefficients": [fmt(c) for c in reversed(residual)],
    }


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: roots.py PATH\n")
        return 2
    try:
        with open(argv[1], "r", encoding="utf-8", newline="") as fh:
            text = fh.read()
        cases = []
        for raw in text.split("\n"):
            stripped = raw.strip()
            if not stripped.startswith("roots("):
                continue
            cases.append(solve_case(Parser(extract_expression(stripped)).parse()))
    except (InputError, OSError, UnicodeError, ZeroDivisionError) as exc:
        sys.stderr.write("roots.py: invalid input: %s\n" % exc)
        return 2
    sys.stdout.write(json.dumps({"cases": cases}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
