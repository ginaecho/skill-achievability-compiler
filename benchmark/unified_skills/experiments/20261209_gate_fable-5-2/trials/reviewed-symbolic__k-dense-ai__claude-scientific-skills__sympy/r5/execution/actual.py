#!/usr/bin/env python3
"""Exact rational roots of the polynomials in ``roots(EXPR, x)`` lines of a Markdown file.

The document is treated purely as data: nothing in it is executed or imported.
Expressions are parsed to a syntax tree and evaluated by a whitelist-only
polynomial evaluator over exact rationals.
"""
import ast
import json
import re
import sys
from fractions import Fraction
from math import gcd

MAX_CASES = 32
MAX_DEGREE = 8
MAX_LITERAL_BITS = 256
MAX_EXPR_CHARS = 10000
LINE_RE = re.compile(r"^roots\((.*),\s*x\s*\)$", re.S)


class InputError(Exception):
    pass


# ---- polynomial helpers: lists of Fraction, lowest degree first, [] == 0 ----
def trim(p):
    while p and p[-1] == 0:
        p.pop()
    return p


def add(a, b):
    n = max(len(a), len(b))
    return trim([(a[i] if i < len(a) else 0) + (b[i] if i < len(b) else 0) for i in range(n)])


def neg(a):
    return [-c for c in a]


def mul(a, b):
    if not a or not b:
        return []
    if len(a) + len(b) - 2 > MAX_DEGREE * MAX_DEGREE:
        raise InputError("degree too large")
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, ca in enumerate(a):
        if ca:
            for j, cb in enumerate(b):
                out[i + j] += ca * cb
    return trim(out)


def evaluate(node):
    if isinstance(node, ast.Expression):
        return evaluate(node.body)
    if isinstance(node, ast.Constant):
        v = node.value
        if type(v) is not int or v.bit_length() > MAX_LITERAL_BITS:
            raise InputError("unsupported literal")
        return trim([Fraction(v)])
    if isinstance(node, ast.Name):
        if node.id != "x":
            raise InputError("unsupported name")
        return [Fraction(0), Fraction(1)]
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.USub):
            return neg(evaluate(node.operand))
        if isinstance(node.op, ast.UAdd):
            return evaluate(node.operand)
        raise InputError("unsupported unary operator")
    if isinstance(node, ast.BinOp):
        op = node.op
        if isinstance(op, ast.Pow):
            e = node.right
            if not (isinstance(e, ast.Constant) and type(e.value) is int and 0 <= e.value <= MAX_DEGREE):
                raise InputError("unsupported exponent")
            base = evaluate(node.left)
            out = [Fraction(1)]
            for _ in range(e.value):
                out = mul(out, base)
            return out
        left = evaluate(node.left)
        right = evaluate(node.right)
        if isinstance(op, ast.Add):
            return add(left, right)
        if isinstance(op, ast.Sub):
            return add(left, neg(right))
        if isinstance(op, ast.Mult):
            return mul(left, right)
        if isinstance(op, ast.Div):
            if len(right) != 1:
                raise InputError("division by zero or by a non-constant")
            return [c / right[0] for c in left]
        raise InputError("unsupported binary operator")
    raise InputError("unsupported syntax")


def parse_poly(text):
    text = text.strip()
    if not text or len(text) > MAX_EXPR_CHARS or "\n" in text or "\r" in text:
        raise InputError("bad expression")
    try:
        tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise InputError("cannot parse expression")
    try:
        return evaluate(tree)
    except RecursionError:
        raise InputError("expression too deep")


def fmt(q):
    q = Fraction(q)
    return str(q.numerator) if q.denominator == 1 else "%d/%d" % (q.numerator, q.denominator)


def primitive_ints(p):
    """Primitive integer coefficients (lowest first) proportional to p."""
    den = 1
    for c in p:
        den = den * c.denominator // gcd(den, c.denominator)
    ints = [int(c * den) for c in p]
    g = 0
    for c in ints:
        g = gcd(g, c)
    return [c // g for c in ints]


TRIAL_LIMIT = 10 ** 12


def divisors(n):
    n = abs(n)
    small, large = [], []
    d = 1
    while d * d <= n:
        if n % d == 0:
            small.append(d)
            if d * d != n:
                large.append(n // d)
        d += 1
    return small + large[::-1]


def int_deflate(c, p, q):
    """Divide integer poly c (lowest first) by (q*x - p); None if not exact."""
    n = len(c) - 1
    out = [0] * n
    carry = 0
    for i in range(n, 0, -1):
        t = c[i] + carry * p
        if t % q:
            return None
        carry = t // q
        out[i - 1] = carry
    if c[0] + carry * p != 0:
        return None
    return out


def roots_by_factoring(ints):
    """Fallback for coefficients beyond the documented bounds (SymPy, exact)."""
    from sympy import Poly, Symbol

    _, factors = Poly(ints[::-1], Symbol("x"), domain="ZZ").factor_list()
    found = {}
    for fac, mult in factors:
        if fac.degree() == 1:
            a, b = (int(v) for v in fac.all_coeffs())
            r = Fraction(-b, a)
            found[r] = found.get(r, 0) + int(mult)
    return found


def rational_roots(p):
    """Sorted [(Fraction root, multiplicity)], exact (rational root theorem)."""
    if len(p) <= 1:
        return []
    c = primitive_ints(p)
    found = {}
    zeros = 0
    while c[0] == 0:
        c = c[1:]
        zeros += 1
    if zeros:
        found[Fraction(0)] = zeros
    if len(c) > 1 and (abs(c[0]) > TRIAL_LIMIT or abs(c[-1]) > TRIAL_LIMIT):
        found.update(roots_by_factoring(c))
        return sorted(found.items())
    if len(c) > 1:
        nums = divisors(c[0])
        dens = divisors(c[-1])
        for q in dens:
            for pa in nums:
                if len(c) <= 1:
                    break
                if gcd(pa, q) != 1:
                    continue
                at1 = sum(c)
                atm1 = sum(v if i % 2 == 0 else -v for i, v in enumerate(c))
                for num in (pa, -pa):
                    # (q - num) | P(1) and (q + num) | P(-1) for any root num/q
                    if at1 % (q - num) if q != num else at1:
                        continue
                    if atm1 % (q + num) if q != -num else atm1:
                        continue
                    mult = 0
                    while len(c) > 1:
                        d = int_deflate(c, num, q)
                        if d is None:
                            break
                        c = d
                        mult += 1
                    if mult:
                        found[Fraction(num, q)] = mult
                        at1 = sum(c)
                        atm1 = sum(v if i % 2 == 0 else -v for i, v in enumerate(c))
    return sorted(found.items())


def deflate(p, r):
    """Exact division of p by (x - r); raises if not divisible."""
    out = [Fraction(0)] * (len(p) - 1)
    carry = Fraction(0)
    for i in range(len(p) - 1, 0, -1):
        carry = p[i] + carry * r
        out[i - 1] = carry
    if p[0] + carry * r != 0:
        raise RuntimeError("internal error: inexact division")
    return out


def solve_case(p):
    roots = rational_roots(p)
    residual = list(p)
    for r, m in roots:
        for _ in range(m):
            residual = deflate(residual, r)
    return {
        "coefficients": [fmt(c) for c in reversed(p)],
        "rational_roots": [{"root": fmt(r), "multiplicity": m} for r, m in roots],
        "residual_coefficients": [fmt(c) for c in reversed(residual)],
    }


def extract(text):
    for line in re.split(r"\r\n|\r|\n", text):
        s = line.strip()
        if not s.startswith("roots("):
            continue
        s = s.split("#", 1)[0].rstrip()
        m = LINE_RE.match(s)
        if not m:
            raise InputError("malformed roots(...) line")
        yield m.group(1)


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: roots.py INPUT.md\n")
        return 2
    try:
        with open(argv[1], "r", encoding="utf-8", newline="") as fh:
            text = fh.read()
        cases = []
        for expr in extract(text):
            if len(cases) >= MAX_CASES:
                raise InputError("too many cases")
            p = parse_poly(expr)
            if not p:
                raise InputError("zero polynomial")
            if len(p) - 1 > MAX_DEGREE:
                raise InputError("degree exceeds %d" % MAX_DEGREE)
            cases.append(solve_case(p))
    except (InputError, OSError, UnicodeError) as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 1
    sys.stdout.write(json.dumps({"cases": cases}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
