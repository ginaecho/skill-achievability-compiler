#!/usr/bin/env python3
"""Exact rational roots of the `roots(EXPR, x)` examples in a Markdown file.

The document is treated purely as data: matching lines are tokenized and
parsed by a small recursive-descent parser (no eval/exec/sympify of text).
"""
import json
import sys
from fractions import Fraction

MAX_DEG = 8
MAX_DIGITS = 64


class ParseError(Exception):
    pass


def tokenize(s):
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
            if j - i > MAX_DIGITS:
                raise ParseError("integer literal too long")
            toks.append(("int", int(s[i:j])))
            i = j
        elif c == "*" and s[i:i + 2] == "**":
            toks.append(("op", "**"))
            i += 2
        elif c in "+-*/(),#":
            toks.append(("op", c))
            if c == "#":          # comment: rest of line is ignored
                break
            i += 1
        elif c == "x" and not (i + 1 < n and (s[i + 1].isalnum() or s[i + 1] == "_")):
            toks.append(("x", None))
            i += 1
        else:
            raise ParseError("unexpected character %r" % c)
    toks.append(("end", None))
    return toks


# Polynomials: lists of Fractions, lowest degree first, no trailing zeros.
def trim(p):
    while p and p[-1] == 0:
        p.pop()
    return p


def padd(a, b, sign=1):
    r = [Fraction(0)] * max(len(a), len(b))
    for i, v in enumerate(a):
        r[i] += v
    for i, v in enumerate(b):
        r[i] += sign * v
    return trim(r)


def pmul(a, b):
    if not a or not b:
        return []
    if len(a) + len(b) - 2 > MAX_DEG:
        raise ParseError("degree exceeds %d" % MAX_DEG)
    r = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, u in enumerate(a):
        for j, v in enumerate(b):
            r[i + j] += u * v
    return r


class Parser:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    def peek(self):
        return self.t[self.i]

    def take(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def accept(self, val):
        if self.t[self.i] == ("op", val):
            self.i += 1
            return True
        return False

    def expect(self, val):
        if not self.accept(val):
            raise ParseError("expected %r" % val)

    def expr(self):
        v = self.term()
        while True:
            if self.accept("+"):
                v = padd(v, self.term())
            elif self.accept("-"):
                v = padd(v, self.term(), -1)
            else:
                return v

    def term(self):
        v = self.unary()
        while True:
            if self.accept("*"):
                v = pmul(v, self.unary())
            elif self.accept("/"):
                d = self.unary()
                if len(d) != 1:
                    raise ParseError("division by zero or non-constant")
                v = [c / d[0] for c in v]
            else:
                return v

    def unary(self):
        if self.accept("-"):
            return [-c for c in self.unary()]
        if self.accept("+"):
            return self.unary()
        return self.power()

    def power(self):
        base = self.atom()
        if self.accept("**"):
            e = self.exponent()
            r = [Fraction(1)]
            for _ in range(e):
                r = pmul(r, base)
            return r
        return base

    def exponent(self):
        if self.accept("("):
            e = self.exponent()
            self.expect(")")
            return e
        self.accept("+")
        k, v = self.take()
        if k != "int" or v > MAX_DEG:
            raise ParseError("exponent must be an integer literal 0..%d" % MAX_DEG)
        return v

    def atom(self):
        k, v = self.take()
        if k == "int":
            return trim([Fraction(v)])
        if k == "x":
            return [Fraction(0), Fraction(1)]
        if (k, v) == ("op", "("):
            r = self.expr()
            self.expect(")")
            return r
        raise ParseError("unexpected token")


def parse_line(s):
    """s is the stripped line starting with 'roots('."""
    p = Parser(tokenize(s[len("roots("):]))
    poly = p.expr()
    p.expect(",")
    if p.take()[0] != "x":
        raise ParseError("expected variable x")
    p.expect(")")
    if not p.accept("#") and p.peek()[0] != "end":
        raise ParseError("trailing text")
    if not poly:
        raise ParseError("zero polynomial")
    return poly


def fstr(q):
    return str(q.numerator) if q.denominator == 1 else "%d/%d" % (q.numerator, q.denominator)


def lcm(a, b):
    from math import gcd
    return a * b // gcd(a, b)


def rational_roots(poly):
    """Return {Fraction root: multiplicity} using exact factorisation over ZZ."""
    if len(poly) < 2:
        return {}
    from math import gcd
    den = 1
    for c in poly:
        den = lcm(den, c.denominator)
    ints = [int(c * den) for c in poly]
    g = 0
    for c in ints:
        g = gcd(g, c)
    ints = [c // g for c in ints]
    from sympy import Poly, Symbol, ZZ
    x = Symbol("x")
    P = Poly(list(reversed(ints)), x, domain=ZZ)
    out = {}
    for fac, mult in P.factor_list()[1]:
        if fac.degree() == 1:
            a, b = (int(c) for c in fac.all_coeffs())
            out[Fraction(-b, a)] = out.get(Fraction(-b, a), 0) + int(mult)
    return out


def divide_root(poly, r):
    """Exact synthetic division of poly (low-first) by (x - r)."""
    hi = poly[::-1]
    q = []
    acc = Fraction(0)
    for c in hi:
        acc = c + acc * r
        q.append(acc)
    rem = q.pop()
    if rem != 0:
        raise ArithmeticError("non-zero remainder")
    return q[::-1]


def solve_case(poly):
    roots = rational_roots(poly)
    res = list(poly)
    for r, m in roots.items():
        for _ in range(m):
            res = divide_root(res, r)
    return {
        "coefficients": [fstr(c) for c in reversed(poly)],
        "rational_roots": [{"root": fstr(r), "multiplicity": roots[r]} for r in sorted(roots)],
        "residual_coefficients": [fstr(c) for c in reversed(res)],
    }


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: roots.py INPUT.md\n")
        return 2
    try:
        with open(argv[1], "r", encoding="utf-8-sig", newline="") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as e:
        sys.stderr.write("error: cannot read input: %s\n" % e)
        return 2
    cases = []
    for no, line in enumerate(text.split("\n"), 1):
        s = line.strip()
        if not s.startswith("roots("):
            continue
        try:
            cases.append(solve_case(parse_line(s)))
        except (ParseError, ArithmeticError) as e:
            sys.stderr.write("error: line %d: %s\n" % (no, e))
            return 2
    sys.stdout.write(json.dumps({"cases": cases}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
