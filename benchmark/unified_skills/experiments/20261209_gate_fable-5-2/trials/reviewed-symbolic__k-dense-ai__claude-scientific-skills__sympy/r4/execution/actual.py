#!/usr/bin/env python3
"""Exact rational roots of the polynomials in `roots(EXPR, x)` lines of a Markdown file.

The document is treated purely as data: expressions are read by a small
dedicated parser (no eval / sympify) and all arithmetic is exact
(Fraction / int).  Standard library only, so start-up is fast.
"""
import json
import re
import sys
from fractions import Fraction
from math import gcd, lcm

TOKEN = re.compile(r"\s*(\*\*|\d+|[x()+\-*/])")


class ParseError(ValueError):
    pass


# Polynomials are lists of Fractions, lowest degree first, no trailing zeros.
def trim(p):
    while p and p[-1] == 0:
        p.pop()
    return p


def add(a, b, sign=1):
    n = max(len(a), len(b))
    out = [Fraction(0)] * n
    for i, c in enumerate(a):
        out[i] += c
    for i, c in enumerate(b):
        out[i] += sign * c
    return trim(out)


def mul(a, b):
    if not a or not b:
        return []
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, c in enumerate(a):
        if c:
            for j, d in enumerate(b):
                out[i + j] += c * d
    return trim(out)


def tokenize(s):
    toks, pos = [], 0
    s = s.rstrip()
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if not m:
            raise ParseError("unexpected text in expression: %r" % s[pos:])
        toks.append(m.group(1))
        pos = m.end()
    return toks


class Parser:
    def __init__(self, text):
        self.t = tokenize(text)
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        tok = self.peek()
        if tok is None:
            raise ParseError("unexpected end of expression")
        self.i += 1
        return tok

    def parse(self):
        p = self.expr()
        if self.peek() is not None:
            raise ParseError("unexpected token %r" % self.peek())
        return p

    def expr(self):
        p = self.term()
        while self.peek() in ("+", "-"):
            sign = 1 if self.take() == "+" else -1
            p = add(p, self.term(), sign)
        return p

    def term(self):
        p = self.unary()
        while self.peek() in ("*", "/"):
            if self.take() == "*":
                p = mul(p, self.unary())
            else:
                d = self.unary()
                if len(d) != 1:
                    raise ParseError("division by zero or by a non-constant")
                p = [c / d[0] for c in p]
        return p

    def unary(self):
        if self.peek() in ("+", "-"):
            sign = 1 if self.take() == "+" else -1
            p = self.unary()
            return p if sign == 1 else [-c for c in p]
        return self.power()

    def power(self):
        base = self.atom()
        if self.peek() == "**":
            self.take()
            e = self.atom()  # literal (optionally parenthesised) exponent
            if len(e) > 1 or (e and (e[0].denominator != 1 or e[0] < 0)):
                raise ParseError("exponent must be a nonnegative integer literal")
            n = int(e[0]) if e else 0
            if n > 8:
                raise ParseError("exponent too large")
            if self.peek() == "**":
                raise ParseError("chained powers are not supported")
            out = [Fraction(1)]
            for _ in range(n):
                out = mul(out, base)
            return out
        return base

    def atom(self):
        tok = self.take()
        if tok == "x":
            return [Fraction(0), Fraction(1)]
        if tok.isdigit():
            return trim([Fraction(int(tok))])
        if tok == "(":
            p = self.expr()
            if self.take() != ")":
                raise ParseError("expected ')'")
            return p
        raise ParseError("unexpected token %r" % tok)


def extract(line):
    """Return EXPR text of a `roots(EXPR, x)` line, or None if not such a line."""
    s = line.strip()
    if not s.startswith("roots("):
        return None
    s = s.split("#", 1)[0].rstrip()
    if not s.endswith(")"):
        raise ParseError("malformed roots(...) line: %r" % line)
    body = s[len("roots("):-1]
    if "," not in body:
        raise ParseError("malformed roots(...) line: %r" % line)
    expr, var = body.rsplit(",", 1)
    if var.strip() != "x":
        raise ParseError("generator must be x: %r" % line)
    return expr


def fmt(q):
    q = Fraction(q)
    return str(q.numerator) if q.denominator == 1 else "%d/%d" % (q.numerator, q.denominator)


def divisors(n):
    n = abs(n)
    small, large, d = [], [], 1
    while d * d <= n:
        if n % d == 0:
            small.append(d)
            if d * d != n:
                large.append(n // d)
        d += 1
    return small + large[::-1]


def rational_roots(high):
    """high: Fractions, highest degree first.  Returns {Fraction: multiplicity}.

    Exact rational-root theorem search on the primitive integer polynomial.
    """
    den = 1
    for c in high:
        den = lcm(den, c.denominator)
    ints = [int(c * den) for c in high]
    g = 0
    for c in ints:
        g = gcd(g, c)
    ints = [c // g for c in ints]
    found = {}
    zero_mult = 0
    while len(ints) > 1 and ints[-1] == 0:
        ints.pop()
        zero_mult += 1
    if zero_mult:
        found[Fraction(0)] = zero_mult
    if len(ints) < 2:
        return found
    n = len(ints) - 1
    for q in divisors(ints[0]):
        qpow = [q ** k for k in range(n + 1)]
        for p0 in divisors(ints[-1]):
            if gcd(p0, q) != 1:
                continue
            for p in (p0, -p0):
                # q**n * f(p/q) as an exact integer
                acc, pp = 0, 1
                for k in range(n + 1):
                    acc += ints[n - k] * pp * qpow[n - k]
                    pp *= p
                if acc == 0:
                    r = Fraction(p, q)
                    cur, m = [Fraction(c) for c in ints], 0
                    while len(cur) > 1:
                        try:
                            cur = divide_out(cur, r)
                        except ArithmeticError:
                            break
                        m += 1
                    found[r] = m
    return found


def divide_out(high, root):
    """Synthetic division of a highest-first polynomial by (x - root)."""
    out, acc = [], Fraction(0)
    for c in high:
        acc = acc * root + c
        out.append(acc)
    if out.pop() != 0:
        raise ArithmeticError("inexact division")
    return out


def solve_case(expr):
    low = Parser(expr).parse()
    if not low:
        raise ParseError("zero polynomial")
    high = low[::-1]
    roots = rational_roots(high)
    residual = high
    for r, m in roots.items():
        for _ in range(m):
            residual = divide_out(residual, r)
    return {
        "coefficients": [fmt(c) for c in high],
        "rational_roots": [
            {"root": fmt(r), "multiplicity": roots[r]} for r in sorted(roots)
        ],
        "residual_coefficients": [fmt(c) for c in residual],
    }


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: roots.py INPUT.md\n")
        return 2
    try:
        with open(argv[1], "r", encoding="utf-8", newline="") as fh:
            text = fh.read()
        cases = []
        for line in text.split("\n"):
            expr = extract(line)
            if expr is not None:
                cases.append(solve_case(expr))
    except (OSError, UnicodeError, ValueError, ArithmeticError) as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 1
    sys.stdout.write(json.dumps({"cases": cases}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
