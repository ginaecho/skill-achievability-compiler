#!/usr/bin/env python3
"""Exact rational-root extraction for ``roots(EXPR, x)`` lines in a Markdown file.

The document is treated purely as data: nothing in it is imported, evaluated
or executed.  Expressions are read by a small dedicated recursive-descent
parser and all arithmetic uses exact rationals.
"""
import json
import sys
from fractions import Fraction
from math import gcd, isqrt

MAX_DEGREE = 8
MAX_CASES = 32
MAX_BITS = 4096          # hard safety cap on intermediate numbers
MAX_DEPTH = 200          # nesting cap
WS = " \t\r\f\v"


class ParseError(Exception):
    pass


# ---------------------------------------------------------------- polynomials
# A polynomial is a list of Fractions, lowest degree first, no trailing zeros
# (the zero polynomial is the empty list).

def _trim(p):
    while p and p[-1] == 0:
        p.pop()
    return p


def _check(p):
    if len(p) - 1 > MAX_DEGREE:
        raise ParseError("degree exceeds %d" % MAX_DEGREE)
    for c in p:
        if c.numerator.bit_length() > MAX_BITS or c.denominator.bit_length() > MAX_BITS:
            raise ParseError("number too large")
    return p


def p_add(a, b, sign=1):
    n = max(len(a), len(b))
    out = [Fraction(0)] * n
    for i, c in enumerate(a):
        out[i] += c
    for i, c in enumerate(b):
        out[i] += sign * c
    return _check(_trim(out))


def p_mul(a, b):
    if not a or not b:
        return []
    if len(a) + len(b) - 2 > MAX_DEGREE:
        raise ParseError("degree exceeds %d" % MAX_DEGREE)
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        if x:
            for j, y in enumerate(b):
                out[i + j] += x * y
    return _check(_trim(out))


def p_pow(a, n):
    out = [Fraction(1)]
    for _ in range(n):
        out = p_mul(out, a)
    return out


# --------------------------------------------------------------------- parser
class Parser:
    def __init__(self, text):
        self.s = text
        self.i = 0
        self.depth = 0

    def ws(self):
        s, n = self.s, len(self.s)
        while self.i < n and s[self.i] in WS:
            self.i += 1

    def peek(self):
        self.ws()
        return self.s[self.i] if self.i < len(self.s) else ""

    def expect(self, ch):
        if self.peek() != ch:
            raise ParseError("expected %r at column %d" % (ch, self.i))
        self.i += 1

    def _enter(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ParseError("expression nested too deeply")

    def expr(self):
        self._enter()
        left = self.term()
        while True:
            c = self.peek()
            if c == "+":
                self.i += 1
                left = p_add(left, self.term())
            elif c == "-":
                self.i += 1
                left = p_add(left, self.term(), -1)
            else:
                break
        self.depth -= 1
        return left

    def term(self):
        left = self.unary()
        while True:
            c = self.peek()
            if c == "*" and not self.s.startswith("**", self.i):
                self.i += 1
                left = p_mul(left, self.unary())
            elif c == "/" and not self.s.startswith("//", self.i):
                self.i += 1
                d = self.unary()
                if len(d) != 1:
                    raise ParseError("division by a non-constant or zero")
                left = _check([c2 / d[0] for c2 in left])
            else:
                break
        return left

    def unary(self):
        self._enter()
        c = self.peek()
        if c == "+":
            self.i += 1
            r = self.unary()
        elif c == "-":
            self.i += 1
            r = [-v for v in self.unary()]
        else:
            r = self.power()
        self.depth -= 1
        return r

    def power(self):
        base = self.atom()
        self.ws()
        if self.s.startswith("**", self.i):
            self.i += 2
            e = self.unary()            # right-associative, binds like Python
            if len(e) > 1:
                raise ParseError("non-constant exponent")
            ev = e[0] if e else Fraction(0)
            if ev.denominator != 1 or ev < 0 or ev > MAX_DEGREE:
                raise ParseError("exponent must be an integer in 0..%d" % MAX_DEGREE)
            return p_pow(base, int(ev))
        return base

    def atom(self):
        c = self.peek()
        if c == "(":
            self.i += 1
            r = self.expr()
            self.expect(")")
            return r
        s = self.s
        if c == "x":
            self.i += 1
            if self.i < len(s) and (s[self.i].isalnum() or s[self.i] == "_"):
                raise ParseError("unknown name at column %d" % (self.i - 1))
            return [Fraction(0), Fraction(1)]
        if c and c in "0123456789":
            j = self.i
            while j < len(s) and s[j] in "0123456789":
                j += 1
            if j - self.i > 1000:
                raise ParseError("integer literal too long")
            if j < len(s) and (s[j].isalnum() or s[j] in "_."):
                raise ParseError("unsupported literal at column %d" % self.i)
            v = int(s[self.i:j])
            self.i = j
            return [Fraction(v)] if v else []
        raise ParseError("unexpected %r at column %d" % (c or "end of line", self.i))


def parse_line(stripped):
    """Parse ``roots(EXPR, x)`` plus an optional ``# comment``."""
    p = Parser(stripped)
    p.i = len("roots(")
    poly = p.expr()
    p.expect(",")
    p.expect("x")
    p.expect(")")
    rest = stripped[p.i:]
    tail = rest.lstrip(WS)
    if tail and not (tail.startswith("#") and tail != rest):
        raise ParseError("unexpected text after roots(...)")
    if not poly:
        raise ParseError("zero polynomial")
    return poly


# ---------------------------------------------------------------------- roots
def _divisors(n):
    n = abs(n)
    small, large = [], []
    for d in range(1, isqrt(n) + 1):
        if n % d == 0:
            small.append(d)
            if d * d != n:
                large.append(n // d)
    return small + large[::-1]


def _candidates(ints):
    """Nonzero rational-root candidates p/q for integer coeffs (low first, a0 != 0)."""
    a0, an = abs(ints[0]), abs(ints[-1])
    if max(a0, an) <= 10 ** 13:
        ps, qs = _divisors(a0), _divisors(an)
        return {Fraction(s * p, q) for p in ps for q in qs if gcd(p, q) == 1 for s in (1, -1)}
    # Outside the declared coefficient bound: use SymPy's exact factorisation.
    from sympy import Poly, Symbol
    x = Symbol("x")
    out = set()
    for f, _m in Poly(ints[::-1], x, domain="ZZ").factor_list()[1]:
        if f.degree() == 1:
            a, b = (int(v) for v in f.all_coeffs())
            out.add(Fraction(-b, a))
    return out


def _is_root(ints, r):
    p, q = r.numerator, r.denominator
    # integer evaluation of q**n * f(p/q)
    n = len(ints) - 1
    acc = 0
    qp = 1
    for i in range(n, -1, -1):
        acc = acc * p + ints[i] * qp
        qp *= q
    return acc == 0


def _deflate(high, r):
    """Divide (highest-first Fraction list) by monic (x - r); return quotient or None."""
    out = []
    acc = Fraction(0)
    for c in high:
        acc = acc * r + c
        out.append(acc)
    if out.pop() != 0:
        return None
    return out


def rational_roots(poly):
    """poly: Fractions, lowest first.  Returns (roots [(r, m)], residual highest-first)."""
    high = poly[::-1]
    roots = []
    # root 0
    m = 0
    while len(high) > 1 and high[-1] == 0:
        high = high[:-1]
        m += 1
    if m:
        roots.append((Fraction(0), m))
    if len(high) > 1:
        den = 1
        for c in high:
            den = den * c.denominator // gcd(den, c.denominator)
        ints = [int(c * den) for c in high]
        g = 0
        for v in ints:
            g = gcd(g, v)
        ints = [v // g for v in ints][::-1]      # primitive, lowest first
        for r in sorted(_candidates(ints)):
            if len(high) <= 1:
                break
            if not _is_root(ints, r):
                continue
            m = 0
            while len(high) > 1:
                q = _deflate(high, r)
                if q is None:
                    break
                high = q
                m += 1
            if m:
                roots.append((r, m))
    roots.sort()
    return roots, high


def fmt(v):
    v = Fraction(v)
    return str(v.numerator) if v.denominator == 1 else "%d/%d" % (v.numerator, v.denominator)


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: roots.py INPUT.md\n")
        return 2
    try:
        with open(argv[1], "rb") as fh:
            text = fh.read().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write("error: cannot read input: %s\n" % exc)
        return 2
    cases = []
    for lineno, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if not stripped.startswith("roots("):
            continue
        try:
            poly = parse_line(stripped)
            if len(cases) >= MAX_CASES:
                raise ParseError("more than %d examples" % MAX_CASES)
        except (ParseError, RecursionError) as exc:
            sys.stderr.write("error: line %d: %s\n" % (lineno, exc))
            return 2
        roots, residual = rational_roots(poly)
        cases.append({
            "coefficients": [fmt(c) for c in poly[::-1]],
            "rational_roots": [{"root": fmt(r), "multiplicity": m} for r, m in roots],
            "residual_coefficients": [fmt(c) for c in residual],
        })
    sys.stdout.write(json.dumps({"cases": cases}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
