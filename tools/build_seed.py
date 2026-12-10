#!/usr/bin/env python3
"""Build backend/seed/*.json (question bank seeds).

* questions_bundled.json  - the 285 curated questions that shipped in static/js/question_data.js,
                            normalised (category/topic/difficulty) but otherwise UNCHANGED.
* questions_supplement.json - additional questions so levels 11+ can supply 30 questions per test.
                            Every answer is either computed arithmetically or obtained by actually
                            executing the snippet (Python / Node.js / SQLite), never guessed.

Run from the project root:  python tools/build_seed.py   (needs Node.js only to export the bundled bank)
"""
import calendar
import datetime
import itertools
import json
import math
import os
import random
import re
import sqlite3
import subprocess
import sys
import io
import contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = os.path.join(ROOT, "backend", "seed")

# ------------------------------------------------------------------ bundled bank
LANG_WEB = {"HTML", "CSS"}
LANG_DB = {"SQL", "Database", "Database / SQL"}


def _strip_emoji(text):
    return re.sub(r"^[^A-Za-z0-9]+", "", text).strip()


def normalise_bundled(level, q):
    raw_cat = q["cat"]
    text = q["qtext"]
    head = _strip_emoji(text)
    head = re.sub(r"^(Easy|Medium|Hard)\s+—\s+", "", head)
    m = re.match(r"^([A-Za-z+#/ ]{1,24}?)\s+—", head)
    prefix = m.group(1).strip() if m else ""
    if "LOGICAL" in raw_cat:
        low = text.lower()
        category = "Logical Reasoning"
        if re.search(r"next|missing|series|pattern", low):
            topic = "Series & Patterns"
        elif re.search(r"cod(e|ed)|decode", low):
            topic = "Coding-Decoding"
        elif re.search(r"father|mother|sister|brother|uncle|aunt|related", low):
            topic = "Blood Relations"
        elif re.search(r"north|south|east|west|direction", low):
            topic = "Direction Sense"
        elif re.search(r"left|right|row|rank|position", low):
            topic = "Ranking & Order"
        else:
            topic = "General Reasoning"
    elif "BASIC APTITUDE" in raw_cat and not prefix:
        category, topic = "Aptitude", "Basic Arithmetic"
    else:
        if prefix in LANG_WEB:
            category, topic = "Web Development", prefix
        elif prefix in LANG_DB or re.search(r"\bSQL\b|SELECT ", text):
            category, topic = "Database Concepts", "SQL"
        elif prefix:
            category, topic = "Programming", prefix
        elif re.search(r"Data Science|Python|pandas|numpy", text, re.I):
            category, topic = "Programming", "Python / Data Science"
        elif "PROGRAMMING" in raw_cat:
            category, topic = "Programming", "General"
        else:
            category, topic = "Aptitude", "Basic Arithmetic"
    difficulty = "Easy" if level <= 3 else ("Medium" if level <= 10 else "Hard")
    code = q.get("code")
    return {
        "key": "bundled-%d-%s" % (level, abs(hash_str(q["qtext"] + "|".join(q["opts"])))),
        "level": level, "category": category, "topic": topic, "difficulty": difficulty,
        "qtext": q["qtext"], "code": code, "opts": list(q["opts"]), "correct_index": q["correctIndex"],
        "explanation": "", "source": "bundled", "legacy_category": raw_cat,
    }


def hash_str(s):
    h = 5381
    for ch in s:
        h = ((h * 33) ^ ord(ch)) & 0xFFFFFFFF
    return h


def export_bundled():
    js = os.path.join(ROOT, "tools", "legacy_question_data.js")
    if not os.path.exists(js):
        js = os.path.join(ROOT, "static", "js", "question_data.js")
    script = ("const fs=require('fs');const src=fs.readFileSync(%r,'utf8');"
              "process.stdout.write(JSON.stringify(new Function(src+'; return QUESTION_POOL;')()));" % js)
    pool = json.loads(subprocess.check_output(["node", "-e", script]))
    out = []
    for level in sorted(pool, key=int):
        for q in pool[level]:
            out.append(normalise_bundled(int(level), q))
    return out


# ---------------------------------------------------------------- helpers
def fmt_num(n):
    if isinstance(n, float) and n.is_integer():
        n = int(n)
    if isinstance(n, float):
        return ("%.2f" % n).rstrip("0").rstrip(".")
    return "{:,}".format(n) if abs(n) >= 100000 else str(n)


def near_values(rng, ans, step=None, positive=True):
    """Three distinct plausible wrong numeric answers close to ans."""
    step = step or max(1, int(abs(ans) * 0.1) or 1)
    cands = set()
    for k in (1, 2, 3, -1, -2, -3, 4, 5, -4):
        v = ans + k * step
        if positive and v <= 0:
            continue
        if v != ans:
            cands.add(v)
    cands = sorted(cands, key=lambda v: (abs(v - ans), v))[:6]
    rng.shuffle(cands)
    return cands[:3]


def Q(category, topic, qtext, correct, distractors, explanation, code=None):
    return {"category": category, "topic": topic, "qtext": qtext, "code": code,
            "correct": str(correct), "distractors": [str(d) for d in distractors], "explanation": explanation}


# ------------------------------------------------------------ aptitude (computed)
def g_percent(rng):
    a = rng.choice([200, 250, 400, 500, 800, 1200])
    p = rng.choice([10, 12, 15, 20, 25, 30, 40, 45])
    b = a * (100 + p) // 100
    if a * (100 + p) % 100:
        return None
    d = [p + 5, p - 3 if p > 5 else p + 8, round((b - a) / b * 100, 1)]
    if round((b - a) / b * 100, 1) == p:
        d[2] = p + 10
    return Q("Aptitude", "Percentages", "The price of an article rises from ₹%d to ₹%d. What is the percentage increase?" % (a, b),
             "%d%%" % p, ["%s%%" % fmt_num(x) for x in d],
             "Increase = %d - %d = %d. Percentage increase = (%d / %d) × 100 = %d%%." % (b, a, b - a, b - a, a, p))


def g_successive_discount(rng):
    m = rng.choice([2000, 2500, 4000, 5000, 8000])
    d1, d2 = rng.choice([(10, 10), (20, 10), (25, 20), (10, 20), (20, 5), (30, 10)])
    sp = m * (100 - d1) * (100 - d2) / 10000
    if sp != int(sp):
        return None
    sp = int(sp)
    wrong = [int(m * (100 - d1 - d2) / 100), sp + m // 50, sp - m // 40]
    return Q("Aptitude", "Discounts", "An article is marked at ₹%d. A shopkeeper allows successive discounts of %d%% and %d%%. What is the selling price?" % (m, d1, d2),
             "₹%d" % sp, ["₹%d" % w for w in wrong],
             "After the first discount: %d × %d/100 = ₹%s. After the second: that × %d/100 = ₹%d. Successive discounts are not simply added." % (m, 100 - d1, fmt_num(m * (100 - d1) / 100), 100 - d2, sp))


def g_time_work(rng):
    x, y = rng.choice([(12, 24), (10, 15), (20, 30), (15, 30), (18, 36), (30, 60), (24, 8 * 3), (9, 18), (40, 60), (45, 90)])
    t = x * y / (x + y)
    if t != int(t):
        return None
    t = int(t)
    return Q("Aptitude", "Time & Work", "A can finish a job in %d days and B can finish it in %d days. Working together, in how many days will they finish it?" % (x, y),
             "%d days" % t, ["%d days" % v for v in near_values(rng, t, 2)],
             "Together they do 1/%d + 1/%d of the job per day. Time = (%d × %d) / (%d + %d) = %d / %d = %d days." % (x, y, x, y, x, y, x * y, x + y, t))


def g_trains(rng):
    for _ in range(50):
        v1, v2 = rng.choice([36, 54, 72, 90]), rng.choice([36, 54, 72, 18])
        l1, l2 = rng.choice([100, 120, 150, 180, 200]), rng.choice([100, 150, 200, 250, 300])
        t = (l1 + l2) * 18 / (5 * (v1 + v2))
        if t == int(t) and 3 <= t <= 30:
            t = int(t)
            return Q("Aptitude", "Time, Speed & Distance",
                     "Two trains of lengths %d m and %d m run in opposite directions at %d km/h and %d km/h. In how many seconds do they completely cross each other?" % (l1, l2, v1, v2),
                     "%d s" % t, ["%d s" % v for v in near_values(rng, t, 2)],
                     "Relative speed = %d + %d = %d km/h = %d × 5/18 m/s. Distance = %d + %d = %d m. Time = distance / speed = %d s." % (v1, v2, v1 + v2, v1 + v2, l1, l2, l1 + l2, t))
    return None


def g_compound(rng):
    p = rng.choice([5000, 10000, 20000, 8000, 16000, 25000])
    r = rng.choice([5, 10, 20, 15, 12])
    amount = p * (100 + r) ** 2 / 10000
    ci = amount - p
    if ci != int(ci):
        return None
    ci = int(ci)
    si = p * r * 2 // 100
    return Q("Aptitude", "Compound Interest", "What is the compound interest on ₹%d at %d%% per annum, compounded annually, for 2 years?" % (p, r),
             "₹%d" % ci, ["₹%d" % si, "₹%d" % (ci + p // 100 * 2), "₹%d" % (ci - p // 100)],
             "Amount = %d × (1 + %d/100)² = ₹%d. Compound interest = %d - %d = ₹%d (simple interest would be only ₹%d)." % (p, r, amount, amount, p, ci, si))


def g_average(rng):
    nums = [rng.randint(10, 60) for _ in range(5)]
    s = sum(nums)
    x = nums[rng.randrange(5)]
    rest = (s - x) / 4
    if rest != int(rest):
        return None
    return Q("Aptitude", "Averages", "The average of 5 numbers is %s. When one number is removed, the average of the remaining 4 numbers becomes %d. What is the number removed?" % (fmt_num(s / 5), rest),
             x, near_values(rng, x, 3),
             "Total of 5 numbers = 5 × %s = %d. Total of remaining 4 = 4 × %d = %d. Removed number = %d - %d = %d." % (fmt_num(s / 5), s, rest, rest * 4, s, rest * 4, x))


def g_ratio(rng):
    a, b, c = rng.choice([(2, 3, 5), (1, 2, 3), (3, 4, 5), (2, 5, 3), (4, 5, 6), (1, 3, 4)])
    k = rng.choice([40, 60, 75, 120, 150, 200])
    total = (a + b + c) * k
    top = max(a, b, c) * k
    return Q("Aptitude", "Ratio & Proportion", "₹%d is divided among three people in the ratio %d:%d:%d. What is the largest share?" % (total, a, b, c),
             "₹%d" % top, ["₹%d" % v for v in near_values(rng, top, k)],
             "Sum of ratio parts = %d. One part = %d / %d = ₹%d. Largest share = %d × %d = ₹%d." % (a + b + c, total, a + b + c, k, max(a, b, c), k, top))


def g_ages(rng):
    a = rng.randint(24, 46)
    b = rng.randint(8, 20)
    return Q("Aptitude", "Ages", "The sum of the ages of a mother and her daughter is %d years and the difference is %d years. How old is the mother?" % (a + b, a - b),
             "%d years" % a, ["%d years" % v for v in near_values(rng, a, 2)],
             "Mother = (sum + difference) / 2 = (%d + %d) / 2 = %d years." % (a + b, a - b, a))


def g_lcm(rng):
    nums = rng.choice([(12, 18, 24), (6, 8, 15), (10, 12, 15), (14, 21, 28), (9, 12, 20), (16, 24, 36), (15, 20, 25)])
    l = math.lcm(*nums)
    return Q("Aptitude", "LCM & HCF", "What is the smallest number that is exactly divisible by %d, %d and %d?" % nums,
             l, near_values(rng, l, nums[0]),
             "The smallest such number is the LCM of %d, %d and %d, which is %d." % (nums + (l,)))


def g_permutation(rng):
    word = rng.choice(["CODE", "LOGIC", "PYTHON", "LEVEL", "BANANA", "SYSTEM", "TABLE", "MISSISSIPPI", "APTITUDE", "DATABASE", "REPEAT"])
    from collections import Counter
    cnt = Counter(word)
    n = math.factorial(len(word))
    for v in cnt.values():
        n //= math.factorial(v)
    rep = [("%s×%d" % (k, v)) for k, v in cnt.items() if v > 1]
    exp = "The word has %d letters" % len(word) + (" with repeated letters (%s), so divide %d! by the factorial of each repeat count." % (", ".join(rep), len(word)) if rep else " that are all different, so the arrangements are %d! = %d." % (len(word), n))
    d = [math.factorial(len(word)) if rep else n // 2, n * 2 if n < 50000 else n // 2, n + len(word)]
    d = [x for x in d if x != n][:3]
    while len(d) < 3:
        d.append(n + 7 * (len(d) + 1))
    return Q("Aptitude", "Permutations", "In how many different ways can the letters of the word '%s' be arranged?" % word, n, d, exp + " Answer: %d." % n)


def g_mixture(rng):
    for _ in range(40):
        a, b = rng.choice([(3, 1), (4, 1), (2, 1), (5, 1)])
        b2 = b + rng.choice([1, 2])
        t = (a + b) * rng.choice([6, 8, 10, 12])
        milk = t * a // (a + b)
        water = t - milk
        add = milk * b2 / a - water
        if add == int(add) and add > 0:
            add = int(add)
            return Q("Aptitude", "Mixtures", "A %d-litre mixture contains milk and water in the ratio %d:%d. How many litres of water must be added to make the ratio %d:%d?" % (t, a, b, a, b2),
                     "%d litres" % add, ["%d litres" % v for v in near_values(rng, add, 2)],
                     "Milk = %d L, water = %d L. For ratio %d:%d the water must be %d × %d / %d = %s L, so add %d L." % (milk, water, a, b2, milk, b2, a, fmt_num(milk * b2 / a), add))
    return None


def g_si_rate(rng):
    n = rng.choice([4, 5, 8, 10, 20])
    rate = 200 / n
    return Q("Aptitude", "Simple Interest", "At what rate of simple interest per annum will a sum of money triple itself in %d years?" % n,
             "%s%%" % fmt_num(rate), ["%s%%" % fmt_num(v) for v in near_values(rng, rate, 5 if rate > 20 else 2)],
             "Tripling means interest = 2 × principal. 2P = P × r × %d / 100, so r = 200 / %d = %s%%." % (n, n, fmt_num(rate)))


APT = [g_percent, g_successive_discount, g_time_work, g_trains, g_compound, g_average, g_ratio, g_ages, g_lcm, g_permutation, g_mixture, g_si_rate]


# ------------------------------------------------------------- logical (computed)
def g_series_quadratic(rng):
    s = rng.randint(1, 9)
    d, inc = rng.randint(1, 5), rng.randint(1, 3)
    vals, diff = [s], d
    for _ in range(5):
        vals.append(vals[-1] + diff)
        diff += inc
    ans = vals[-1] + diff
    shown = vals
    return Q("Logical Reasoning", "Series & Patterns", "Find the next number in the series: %s, ?" % ", ".join(map(str, shown)),
             ans, near_values(rng, ans, inc + 1),
             "The differences are %s — each difference grows by %d, so the next difference is %d and the next term is %d + %d = %d." % (
                 ", ".join(str(shown[i + 1] - shown[i]) for i in range(len(shown) - 1)), inc, diff, shown[-1], diff, ans))


def g_series_alternating(rng):
    a, da = rng.randint(2, 9), rng.randint(2, 6)
    b, db = rng.randint(30, 60), rng.randint(3, 8)
    seq = []
    for i in range(4):
        seq += [a + i * da, b - i * db]
    nxt = a + 4 * da
    return Q("Logical Reasoning", "Series & Patterns", "Find the next number in the series: %s, ?" % ", ".join(map(str, seq)),
             nxt, near_values(rng, nxt, 2),
             "This is two interleaved series. Terms in odd positions go up by %d (%s…) and terms in even positions go down by %d. The next term is in an odd position: %d + %d = %d." % (da, ", ".join(str(seq[i]) for i in (0, 2)), db, seq[-2], da, nxt))


def g_series_mult(rng):
    m, c = rng.choice([(2, 1), (2, 3), (3, 1), (3, 2), (2, -1), (4, 1)])
    x = rng.randint(1, 5)
    seq = [x]
    for _ in range(4):
        seq.append(seq[-1] * m + c)
    ans = seq[-1] * m + c
    return Q("Logical Reasoning", "Series & Patterns", "Find the next number in the series: %s, ?" % ", ".join(map(str, seq)),
             ans, near_values(rng, ans, max(1, ans // 12)),
             "Each term = previous term × %d %s %d. So the next term is %d × %d %s %d = %d." % (m, "+" if c >= 0 else "-", abs(c), seq[-1], m, "+" if c >= 0 else "-", abs(c), ans))


def caesar(word, k):
    return "".join(chr((ord(ch) - 65 + k) % 26 + 65) for ch in word)


def g_coding(rng):
    k = rng.randint(1, 5)
    word = rng.choice(["LOGIC", "CODE", "BRAIN", "MODEL", "QUERY", "ARRAY", "STACK", "LOOP", "CLASS", "INDEX"])
    ans = caesar(word, k)
    d = [caesar(word, k + 1), caesar(word, k - 1), caesar(word, -k)]
    d = [x for x in d if x != ans]
    while len(d) < 3:
        d.append(caesar(word, k + 2 + len(d)))
    return Q("Logical Reasoning", "Coding-Decoding", "In a certain code every letter is replaced by the letter %d place%s ahead of it in the alphabet. How is '%s' written in that code?" % (k, "s" if k > 1 else "", word),
             ans, d[:3], "Shift each letter of %s forward by %d: %s." % (word, k, " → ".join("%s%s" % (c, n) for c, n in zip(word, ans))))


def g_direction(rng):
    a, b, c = rng.choice([(3, 4, 5), (6, 8, 10), (5, 12, 13), (8, 15, 17), (9, 12, 15), (12, 16, 20)])
    d1, d2 = rng.choice([("north", "east"), ("south", "west"), ("east", "south"), ("west", "north")])
    return Q("Logical Reasoning", "Direction Sense", "A person walks %d km %s and then turns and walks %d km %s. How far is the person from the starting point?" % (a, d1, b, d2),
             "%d km" % c, ["%d km" % (a + b), "%d km" % abs(a - b), "%d km" % (c + 1)],
             "The two legs are perpendicular, so distance = √(%d² + %d²) = √%d = %d km." % (a, b, a * a + b * b, c))


def g_calendar(rng):
    year = rng.choice([2026, 2027, 2028])
    d0 = datetime.date(year, 1, 1)
    target = datetime.date(year, rng.randint(2, 12), rng.randint(1, 27))
    names = list(calendar.day_name)
    ans = names[target.weekday()]
    others = [n for n in names if n != ans]
    rng.shuffle(others)
    return Q("Logical Reasoning", "Calendar", "If 1 January %d is a %s, on which day of the week does %s fall?" % (year, names[d0.weekday()], target.strftime("%d %B %Y").lstrip("0")),
             ans, others[:3],
             "There are %d days between the two dates. %d mod 7 = %d, so move %d day(s) ahead of %s to reach %s." % (
                 (target - d0).days, (target - d0).days, (target - d0).days % 7, (target - d0).days % 7, names[d0.weekday()], ans))


def g_clock(rng):
    h, m = rng.randint(1, 11), rng.choice([10, 20, 30, 40, 50, 15, 45, 25])
    ang = abs(30 * h - 5.5 * m)
    ang = min(ang, 360 - ang)
    return Q("Logical Reasoning", "Clocks", "What is the smaller angle between the hour hand and the minute hand of a clock at %d:%02d?" % (h, m),
             "%s°" % fmt_num(ang), ["%s°" % fmt_num(v) for v in near_values(rng, ang, 5 if ang >= 10 else 2.5, positive=True)],
             "Angle = |30 × %d - 5.5 × %d| = %s°, and the smaller angle between the hands is %s°." % (h, m, fmt_num(abs(30 * h - 5.5 * m)), fmt_num(ang)))


LOGIC = [g_series_quadratic, g_series_alternating, g_series_mult, g_coding, g_direction, g_calendar, g_clock]


# --------------------------------------------- programming (verified by execution)
def run_py(code):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(code, {"__name__": "__qme__"})
    return buf.getvalue().strip()


def run_js(code):
    out = subprocess.check_output(["node", "-e", code], timeout=10, text=True)
    return out.strip()


def distract_out(rng, ans, pool):
    d = [p for p in dict.fromkeys(pool) if p != ans and p != ""]
    rng.shuffle(d)
    return d[:3]


def p_listcomp(rng):
    xs = [rng.randint(1, 12) for _ in range(rng.randint(6, 8))]
    m, thr = rng.choice([2, 3]), rng.randint(3, 7)
    code = "data = %s\nresult = [x * %d for x in data if x %% 2 == 1 and x > %d]\nprint(sum(result), len(result))" % (xs, m, thr)
    ans = run_py(code)
    s, n = map(int, ans.split())
    pool = ["%d %d" % (s + m, n), "%d %d" % (s, n + 1), "%d %d" % (s - m, max(0, n - 1)), "%d %d" % (s * 2, n), "%d %d" % (sum(x * m for x in xs if x % 2 == 1), len([x for x in xs if x % 2 == 1]))]
    return Q("Programming", "Python", "What is the output of this Python program?", ans, distract_out(rng, ans, pool),
             "The comprehension keeps odd numbers greater than %d, multiplies each by %d, and the program prints the sum and the count of the kept items: %s." % (thr, m, ans), code)


def p_slicing(rng):
    word = rng.choice(["programming", "questionme", "databases", "algorithm", "javascript", "framework"])
    a, b, c = rng.randint(0, 2), rng.randint(6, len(word)), rng.choice([1, 2, 3])
    code = "s = %r\nprint(s[%d:%d:%d].upper(), s[::-1][:3])" % (word, a, b, c)
    ans = run_py(code)
    pool = [run_py("s=%r\nprint(s[%d:%d:%d].upper(), s[-3:])" % (word, a, b, c)), run_py("s=%r\nprint(s[%d:%d].upper(), s[::-1][:3])" % (word, a, b)),
            run_py("s=%r\nprint(s[%d:%d:%d].upper(), s[:3])" % (word, a + 1, b, c)), run_py("s=%r\nprint(s[%d:%d:%d], s[::-1][:3])" % (word, a, b, c)).upper()]
    return Q("Programming", "Python", "What is the output of this Python program?", ans, distract_out(rng, ans, pool),
             "s[%d:%d:%d] takes characters from index %d up to (but not including) %d in steps of %d; s[::-1][:3] is the first three characters of the reversed string." % (a, b, c, a, b, c), code)


def p_mutable_default(rng):
    a, b, c = rng.sample(range(1, 9), 3)
    code = "def add(x, acc=[]):\n    acc.append(x)\n    return acc\n\nprint(add(%d), add(%d), add(%d, []))" % (a, b, c)
    ans = run_py(code)
    pool = ["[%d] [%d] [%d]" % (a, b, c), "[%d] [%d, %d] [%d, %d]" % (a, a, b, a, c), "[%d] [%d] [%d, %d]" % (a, b, a, c), "[%d, %d] [%d, %d] [%d]" % (a, b, a, b, c)]
    return Q("Programming", "Python", "What is the output of this Python program?", ans, distract_out(rng, ans, pool),
             "The default list is created once and shared between calls. The first two calls therefore append to the same list; the third call passes a fresh list.", code)


def p_loop(rng):
    n, k, skip = rng.randint(8, 14), rng.randint(2, 4), rng.randint(2, 5)
    code = "total = 0\nfor i in range(1, %d):\n    if i %% %d == 0:\n        continue\n    if total > %d:\n        break\n    total += i\nprint(total, i)" % (n, skip, n * 2)
    ans = run_py(code)
    t, i = map(int, ans.split())
    pool = ["%d %d" % (t, i + 1), "%d %d" % (t + i, i), "%d %d" % (t - 1, i), "%d %d" % (t, n - 1)]
    return Q("Programming", "Python", "What is the output of this Python program?", ans, distract_out(rng, ans, pool),
             "Trace the loop: multiples of %d are skipped with continue, and the loop breaks once total exceeds %d. The final total and the last value of i are %s." % (skip, n * 2, ans), code)


def p_dict(rng):
    words = [rng.choice(["a", "b", "c", "d"]) for _ in range(rng.randint(7, 10))]
    code = "words = %s\ncounts = {}\nfor w in words:\n    counts[w] = counts.get(w, 0) + 1\nbest = max(counts, key=counts.get)\nprint(best, counts[best], len(counts))" % words
    ans = run_py(code)
    b, c, l = ans.split()
    pool = ["%s %d %s" % (b, int(c) - 1, l), "%s %s %d" % (b, c, int(l) + 1), "%s %d %s" % (b, int(c) + 1, l), "%s %s %d" % (b, c, max(1, int(l) - 1))]
    return Q("Programming", "Python", "What is the output of this Python program?", ans, distract_out(rng, ans, pool),
             "The loop builds a frequency dictionary. max(..., key=counts.get) returns the most frequent key (the first one in case of a tie); the program prints that key, its count and the number of distinct keys.", code)


def p_js_closure(rng):
    a, b = rng.randint(1, 5), rng.randint(2, 6)
    code = "function make(start, step) {\n  let n = start;\n  return () => (n += step);\n}\nconst c1 = make(%d, %d);\nconst c2 = make(%d, 1);\nc1(); c2();\nconsole.log(c1() + c2());" % (a, b, a)
    ans = run_js(code)
    v = int(ans)
    pool = [str(v + 1), str(v - 1), str(a + b + a + 1), str(v + b)]
    return Q("Programming", "JavaScript", "What will this JavaScript program print?", ans, distract_out(rng, ans, pool),
             "Each call to make() creates its own private variable n, so c1 and c2 do not interfere. Run the calls in order and add the last two results.", code)


def p_js_array(rng):
    xs = [rng.randint(1, 9) for _ in range(6)]
    k = rng.randint(2, 4)
    code = "const xs = %s;\nconst r = xs.filter(x => x > %d).map(x => x * 2).reduce((a, b) => a + b, 0);\nconsole.log(r, xs.length);" % (xs, k)
    ans = run_js(code)
    r, n = map(int, ans.split())
    pool = ["%d %d" % (r // 2, n), "%d %d" % (r + 2, n), "%d %d" % (r, n - 1), "%d %d" % (sum(xs) * 2, n)]
    return Q("Programming", "JavaScript", "What will this JavaScript program print?", ans, distract_out(rng, ans, pool),
             "filter keeps elements greater than %d, map doubles them, reduce adds them up; xs.length is unchanged by filter." % k, code)


def p_js_coercion(rng):
    exprs = [("1 + '2' + 3", "'12' then + 3 → string concatenation"), ("'5' - 2 + '1'", "'5' - 2 = 3 (numeric), then 3 + '1' = '31'"),
             ("[1, 2] + [3]", "arrays become strings: '1,2' + '3'"), ("typeof null", "typeof null is the long-standing quirk 'object'"),
             ("'3' * '4'", "multiplication converts both strings to numbers"), ("0.1 + 0.2 === 0.3", "binary floating point is not exact"),
             ("[] == false", "[] becomes '' then 0, and false becomes 0"), ("'b' + 'a' + +'a' + 'a'", "+'a' is NaN, concatenated as the text 'NaN'"),
             ("10 > 9 > 8", "(10 > 9) is true, true becomes 1, and 1 > 8 is false"), ("'10' + 5 - 5", "'105' - 5 = 100")]
    expr, why = rng.choice(exprs)
    code = "console.log(%s);" % expr
    ans = run_js(code)
    pool = ["true", "false", "undefined", "NaN", "object", "number", "string", "12", "15", "105", "7", "1,23", "1,2,3", "baNaNa", "100", "0", "10"]
    return Q("Programming", "JavaScript", "What will this JavaScript statement print?", ans, distract_out(rng, ans, [p for p in pool if p != ans]),
             "%s. Evaluating %s gives %s." % (why[0].upper() + why[1:], expr, ans), code)


SQL_SCHEMAS = [
    ("employees", "id INTEGER, name TEXT, dept TEXT, salary INTEGER", [("Asha", "IT", 50), ("Ben", "HR", 40), ("Cara", "IT", 70), ("Dev", "Ops", 45), ("Esha", "HR", 55), ("Farid", "IT", 60), ("Gita", "Ops", 65)]),
    ("orders", "id INTEGER, customer TEXT, city TEXT, amount INTEGER", [("Raj", "Pune", 200), ("Meera", "Delhi", 150), ("Raj", "Pune", 300), ("Zoya", "Delhi", 120), ("Meera", "Delhi", 80), ("Kunal", "Pune", 50), ("Zoya", "Goa", 400)]),
    ("students", "id INTEGER, name TEXT, course TEXT, marks INTEGER", [("Ira", "BCA", 72), ("Jay", "BSc", 58), ("Kim", "BCA", 88), ("Lal", "BSc", 64), ("Mona", "BE", 91), ("Nia", "BCA", 45), ("Om", "BE", 77)]),
]


def p_sql(rng):
    table, cols, base_rows = rng.choice(SQL_SCHEMAS)
    names = [r[0] for r in base_rows]
    groups = sorted({r[1] for r in base_rows})
    lo, hi = min(r[2] for r in base_rows), max(r[2] for r in base_rows)
    rng.shuffle(names)
    rows = [(names[i], rng.choice(groups), rng.randrange(lo, hi + 1, 5)) for i in range(len(names))]
    cnames = [c.split()[0] for c in cols.split(", ")]
    grp, num = cnames[2], cnames[3]
    thr = rng.choice([50, 60, 100, 150]) if table != "students" else rng.choice([60, 70])
    variants = [
        ("SELECT %s, COUNT(*) FROM %s GROUP BY %s HAVING COUNT(*) >= 2 ORDER BY %s;" % (grp, table, grp, grp),
         "GROUP BY collapses rows by %s, COUNT(*) counts rows in each group and HAVING filters the groups (not individual rows)." % grp),
        ("SELECT %s, MAX(%s) FROM %s GROUP BY %s ORDER BY MAX(%s) DESC LIMIT 1;" % (grp, num, table, grp, num),
         "Each group's maximum is computed first; ordering by it in descending order and taking LIMIT 1 returns the top group."),
        ("SELECT COUNT(*) FROM %s WHERE %s > (SELECT AVG(%s) FROM %s);" % (table, num, num, table),
         "The subquery returns the average of %s once; the outer query counts the rows above it." % num),
        ("SELECT %s, SUM(%s) FROM %s WHERE %s > %d GROUP BY %s ORDER BY %s;" % (grp, num, table, num, thr, grp, grp),
         "WHERE removes rows with %s <= %d BEFORE grouping, then SUM adds the remaining values in each group." % (num, thr)),
    ]
    sql, why = rng.choice(variants)
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE %s (%s)" % (table, cols))
    con.executemany("INSERT INTO %s VALUES (?, ?, ?, ?)" % table, [(i + 1,) + r for i, r in enumerate(rows)])
    res = con.execute(sql).fetchall()
    con.close()
    show = lambda r: "; ".join(",".join(str(c) for c in row) for row in r) if r else "(no rows)"
    ans = show(res)
    # distractors: the results of subtly different queries
    alt = [sql.replace("HAVING COUNT(*) >= 2", "HAVING COUNT(*) >= 3"), sql.replace("DESC", "ASC"), sql.replace("> (SELECT", ">= (SELECT"), sql.replace("SUM(", "MAX(")]
    pool = []
    for a in alt:
        try:
            c2 = sqlite3.connect(":memory:")
            c2.execute("CREATE TABLE %s (%s)" % (table, cols))
            c2.executemany("INSERT INTO %s VALUES (?, ?, ?, ?)" % table, [(i + 1,) + r for i, r in enumerate(rows)])
            pool.append(show(c2.execute(a).fetchall()))
            c2.close()
        except sqlite3.Error:
            pass
    def bump(rows, k):
        out = []
        for r in rows:
            r = list(r)
            r[-1] = (r[-1] if isinstance(r[-1], int) else 0) + k
            out.append(tuple(r))
        return out
    pool += [show(res[:-1]) if len(res) > 1 else "(no rows)", show(bump(res, 1)) if res else "1"]
    d = distract_out(rng, ans, pool)
    k = 0
    while len(d) < 3:
        k += 1
        d.append(show(bump(res, k * 3)) if res else str(k))
        d = list(dict.fromkeys(d))
    data = "; ".join("(%s)" % ", ".join(str(c) for c in r) for r in rows)
    return Q("Database Concepts", "SQL", "Table %s(%s) contains these rows (id is 1..7 in order): %s.\nWhat does the query return? (Rows are separated by semicolons.)" % (table, ", ".join(cnames), data), ans, d[:3],
             why + " Result: %s." % ans, sql)


PROG = {"py": [p_listcomp, p_slicing, p_mutable_default, p_loop, p_dict], "js": [p_js_closure, p_js_array, p_js_coercion], "sql": [p_sql]}

# ----------------------------------------------------- hand-written concept MCQs
CONCEPTS = [
    ("Web Development", "HTML", "Which HTML element is the most appropriate for the main navigation links of a page?", "<nav>", ["<section>", "<aside>", "<menu>"], "<nav> is the semantic element for major navigation blocks and helps assistive technology and SEO."),
    ("Web Development", "HTML", "Which attribute makes an <img> accessible to screen-reader users?", "alt", ["title", "src", "role=\"img\""], "alt provides the text alternative that is read aloud (or shown when the image fails to load)."),
    ("Web Development", "CSS", "In the CSS box model, what is the order of areas from the content outwards?", "content, padding, border, margin", ["content, margin, padding, border", "content, border, padding, margin", "padding, content, border, margin"], "Content is surrounded by padding, then the border, then the outer margin."),
    ("Web Development", "CSS", "Which declaration turns an element into a flex container?", "display: flex;", ["position: flex;", "flex: container;", "layout: flex;"], "display: flex makes the element a flex container and its children flex items."),
    ("Web Development", "CSS", "Which selector has the HIGHEST specificity?", "#menu", [".menu", "ul li", "li:first-child"], "An id selector outranks class, attribute, pseudo-class and type selectors (ignoring !important and inline styles)."),
    ("Web Development", "HTTP", "Which HTTP method is intended to be idempotent and used to replace a resource completely?", "PUT", ["POST", "PATCH", "CONNECT"], "PUT replaces the target resource and repeating the same request leaves the same state; POST is not idempotent."),
    ("Web Development", "HTTP", "Which HTTP status code means 'the resource was created'?", "201", ["200", "204", "302"], "201 Created is returned after a successful creation, typically for POST/PUT."),
    ("Web Development", "JavaScript", "What does `event.preventDefault()` do in a form's submit handler?", "Stops the browser's default form submission", ["Stops the event from bubbling up", "Removes the event listener", "Reloads the page"], "preventDefault cancels the default action; stopPropagation is what stops bubbling."),
    ("Web Development", "Security", "Which measure best prevents stored XSS when showing user-supplied text on a page?", "Escape/encode the text for the HTML context", ["Hide the text with CSS", "Use a longer session timeout", "Store the text in lowercase"], "Output encoding makes the browser treat input as text, not markup."),
    ("Web Development", "Security", "What is the purpose of a CSRF token?", "To make sure a state-changing request really came from the site's own page", ["To encrypt the user's password", "To speed up page loads", "To block SQL injection"], "The server-issued token cannot be guessed by another website, so forged cross-site requests are rejected."),
    ("Database Concepts", "Normalisation", "A table is in Third Normal Form (3NF) when it is in 2NF and…", "has no transitive dependency of non-key attributes on the key", ["has no primary key", "contains only one column", "has no foreign keys"], "3NF removes transitive dependencies: non-key attributes must depend only on the key."),
    ("Database Concepts", "Transactions", "Which ACID property guarantees that a committed transaction survives a crash?", "Durability", ["Atomicity", "Consistency", "Isolation"], "Durability means committed changes are permanently stored even after failures."),
    ("Database Concepts", "Transactions", "Which ACID property means a transaction is applied completely or not at all?", "Atomicity", ["Durability", "Isolation", "Consistency"], "Atomicity makes a transaction an all-or-nothing unit."),
    ("Database Concepts", "Keys", "What does a FOREIGN KEY constraint enforce?", "Values must match an existing key in the referenced table", ["Values must be unique in the table", "Values can never be NULL", "Values are stored in sorted order"], "A foreign key keeps references valid (referential integrity)."),
    ("Database Concepts", "Indexes", "What is the main benefit of creating an index on a frequently searched column?", "Faster lookups at the cost of extra storage and slower writes", ["Smaller table size", "Automatic data backup", "Guaranteed unique rows"], "Indexes speed up reads but must be maintained on every insert/update/delete."),
    ("Database Concepts", "SQL", "Which JOIN returns all rows from the left table and matching rows from the right table (NULL when no match)?", "LEFT JOIN", ["INNER JOIN", "CROSS JOIN", "RIGHT JOIN"], "LEFT JOIN keeps every left-table row; unmatched right-side columns are NULL."),
    ("Database Concepts", "SQL", "Which SQL clause filters GROUPS after aggregation?", "HAVING", ["WHERE", "ORDER BY", "LIMIT"], "WHERE filters rows before grouping; HAVING filters the aggregated groups."),
    ("Database Concepts", "SQL", "What is the difference between DELETE and TRUNCATE?", "DELETE can use a WHERE clause; TRUNCATE removes all rows quickly", ["TRUNCATE can use a WHERE clause; DELETE cannot", "They are identical in every database", "DELETE drops the table structure"], "DELETE removes selected rows (and is logged per row); TRUNCATE empties the whole table."),
    ("Programming", "Data Structures", "Which data structure follows the Last-In-First-Out (LIFO) principle?", "Stack", ["Queue", "Linked list", "Binary tree"], "In a stack the most recently pushed item is the first to be popped."),
    ("Programming", "Algorithms", "What is the worst-case time complexity of binary search on a sorted array of n elements?", "O(log n)", ["O(n)", "O(1)", "O(n log n)"], "Each step halves the search range, giving logarithmic time."),
    ("Programming", "Algorithms", "What is the average-case time complexity of quicksort?", "O(n log n)", ["O(n²)", "O(log n)", "O(n)"], "Quicksort splits the data roughly in half each level; the worst case O(n²) occurs with poor pivots."),
    ("Programming", "OOP", "Which OOP principle means hiding internal details and exposing only a controlled interface?", "Encapsulation", ["Inheritance", "Polymorphism", "Recursion"], "Encapsulation bundles data with methods and restricts direct access to the internals."),
    ("Programming", "OOP", "Method overriding is an example of which OOP concept?", "Runtime polymorphism", ["Encapsulation", "Abstraction of data", "Compile-time polymorphism"], "A subclass provides its own implementation; the version that runs is chosen at runtime."),
    ("Programming", "Git", "Which Git command creates a new branch AND switches to it?", "git checkout -b feature", ["git branch feature", "git switch feature", "git merge feature"], "`git checkout -b name` creates and switches (`git switch -c name` is the modern equivalent)."),
    ("Programming", "Memory", "Which problem is caused by a recursive function that has no base case?", "Stack overflow", ["Memory leak on the heap only", "Deadlock", "Buffer underflow"], "Every call adds a stack frame; without a base case the call stack is exhausted."),
]


def assemble(item, rng):
    """Return (options, correct_index) or None when the item cannot form four distinct options."""
    opts = [item["correct"]] + item["distractors"][:3]
    if len(set(opts)) != 4:
        return None
    order = list(range(4))
    rng.shuffle(order)
    opts = [opts[i] for i in order]
    return opts, opts.index(item["correct"])


def build_supplement():
    rng_all = random.Random(20260101)
    concept_pool = list(CONCEPTS)
    rng_all.shuffle(concept_pool)
    out, used = [], set()
    target = {lvl: (30 if lvl == 17 else 15) for lvl in range(11, 21)}
    # level 17 has no bundled questions at all, so it needs the full 30; others need 15 more
    for lvl in range(11, 21):
        rng = random.Random("qme-level-%d" % lvl)
        m = target[lvl] // 15
        quotas = [("apt", 5 * m), ("logic", 3 * m), ("py", 2 * m), ("js", 1 * m), ("sql", 2 * m), ("concept", 2 * m)]
        for kind, count in quotas:
            made, guard = 0, 0
            while made < count and guard < 800:
                guard += 1
                if kind == "concept":
                    if not concept_pool:
                        break
                    cat, topic, qtext, correct, dis, expl = concept_pool.pop()
                    item = Q(cat, topic, qtext, correct, dis, expl)
                else:
                    fn = rng.choice({"apt": APT, "logic": LOGIC}.get(kind) or PROG[kind])
                    item = fn(rng)
                    if item is None:
                        continue
                sig = (item["qtext"], item["code"] or "")
                if sig in used:
                    continue
                used.add(sig)
                packed = assemble(item, rng)
                if packed is None:
                    continue
                opts, ci = packed
                out.append({
                    "key": "supp-%d-%03d" % (lvl, len([o for o in out if o["level"] == lvl]) + 1),
                    "level": lvl, "category": item["category"], "topic": item["topic"],
                    "difficulty": "Hard" if lvl >= 14 else "Medium",
                    "qtext": item["qtext"], "code": item["code"], "opts": opts, "correct_index": ci,
                    "explanation": item["explanation"], "source": "supplement", "legacy_category": "",
                })
                made += 1
            if made < count:
                raise SystemExit("Could not generate enough %s questions for level %d (%d/%d)" % (kind, lvl, made, count))
    return out


def self_check(items):
    for q in items:
        assert len(q["opts"]) == 4 and len(set(q["opts"])) == 4, q["key"]
        assert 0 <= q["correct_index"] < 4, q["key"]
    # independent re-verification of executable answers
    verified = 0
    for q in items:
        if q["source"] != "supplement" or not q["code"]:
            continue
        if q["topic"] == "Python":
            expected = run_py(q["code"])
            assert q["opts"][q["correct_index"]] == expected, (q["key"], expected)
            verified += 1
        elif q["topic"] == "JavaScript":
            expected = run_js(q["code"])
            assert q["opts"][q["correct_index"]] == expected, (q["key"], expected)
            verified += 1
    return verified


if __name__ == "__main__":
    bundled = export_bundled()
    supplement = build_supplement()
    verified = self_check(bundled + supplement)
    os.makedirs(SEED, exist_ok=True)
    with open(os.path.join(SEED, "questions_bundled.json"), "w", encoding="utf-8") as fh:
        json.dump(bundled, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(SEED, "questions_supplement.json"), "w", encoding="utf-8") as fh:
        json.dump(supplement, fh, ensure_ascii=False, indent=1)
    from collections import Counter
    per = Counter(q["level"] for q in bundled + supplement)
    print("bundled:", len(bundled), "supplement:", len(supplement), "execution-verified:", verified)
    print("per level:", dict(sorted(per.items())))
