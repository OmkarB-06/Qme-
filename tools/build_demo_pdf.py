#!/usr/bin/env python3
"""Build static/downloads/Question_Bank_Demo.pdf (20 sample MCQs + import instructions)
and static/downloads/Question_Bank_Demo.csv (the same questions in the importable format).

Run from the project root:  python tools/build_demo_pdf.py
"""
import csv
import io
import os
import contextlib

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, Preformatted

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "static", "downloads")
PRIMARY, LAV, BG, CREAM, PEACH, INK, MUTED = (colors.HexColor(c) for c in ("#9381FF", "#B8B8FF", "#F8F7FF", "#FFEEDD", "#FFD8BE", "#1F1A47", "#5E5A8A"))

# (category, topic, difficulty, question, code, [A,B,C,D], correct letter, explanation)
Q = [
    ("Aptitude", "Profit & Loss", "Easy", "A shopkeeper buys an article for Rs. 800 and sells it at a 25% profit. What is the selling price?", "", ["Rs. 900", "Rs. 1,000", "Rs. 1,050", "Rs. 1,100"], "B", "Profit = 25% of 800 = 200, so the selling price is 800 + 200 = Rs. 1,000."),
    ("Aptitude", "Averages", "Easy", "The average of 6 numbers is 20. A seventh number, 34, is added. What is the new average?", "", ["21", "22", "23", "24"], "B", "Total of 6 numbers = 120. New total = 120 + 34 = 154. New average = 154 / 7 = 22."),
    ("Aptitude", "Time, Speed & Distance", "Medium", "A 150 m long train passes a pole in 15 seconds. What is its speed in km/h?", "", ["30 km/h", "36 km/h", "40 km/h", "54 km/h"], "B", "Speed = 150 / 15 = 10 m/s. Multiply by 18/5 to convert to km/h: 10 x 3.6 = 36 km/h."),
    ("Aptitude", "Time & Work", "Medium", "6 workers can finish a job in 10 days. How many days will 4 workers (working at the same rate) need?", "", ["12 days", "14 days", "15 days", "20 days"], "C", "Total work = 6 x 10 = 60 worker-days. With 4 workers: 60 / 4 = 15 days."),
    ("Aptitude", "Ratio & Proportion", "Easy", "Two numbers are in the ratio 3:5 and their sum is 64. What is the larger number?", "", ["24", "32", "40", "48"], "C", "Total parts = 3 + 5 = 8, so one part = 64 / 8 = 8. The larger number = 5 x 8 = 40."),
    ("Logical Reasoning", "Number Series", "Medium", "Find the next number in the series: 2, 6, 12, 20, 30, ?", "", ["40", "42", "44", "48"], "B", "The differences are 4, 6, 8, 10, so the next difference is 12 and the next term is 30 + 12 = 42."),
    ("Logical Reasoning", "Coding-Decoding", "Medium", "In a code, CAT is written as 3120 (each letter is replaced by its position in the alphabet). How is DOG written?", "", ["4157", "4167", "4156", "3157"], "A", "D = 4, O = 15, G = 7, so DOG becomes 4 15 7 = 4157."),
    ("Logical Reasoning", "Direction Sense", "Easy", "A person walks 5 km north and then 12 km east. How far is the person from the starting point?", "", ["13 km", "17 km", "15 km", "11 km"], "A", "The two legs are at right angles: distance = square root of (5 squared + 12 squared) = square root of 169 = 13 km."),
    ("Logical Reasoning", "Blood Relations", "Hard", "Pointing to a man, Rina says, \"He is the son of my mother's only brother.\" How is the man related to Rina?", "", ["Brother", "Cousin", "Uncle", "Nephew"], "B", "Rina's mother's only brother is Rina's maternal uncle. His son is therefore Rina's cousin."),
    ("Programming", "Python", "Easy", "What is the output of this Python program?", 'print(len("Question Me".split()))', ["1", "2", "3", "11"], "B", 'split() with no argument splits on whitespace giving ["Question", "Me"], which has 2 items.'),
    ("Programming", "Python", "Medium", "What is the output of this Python program?", "print([x * x for x in range(1, 5)])", ["[1, 4, 9, 16]", "[1, 4, 9, 16, 25]", "[2, 4, 6, 8]", "[1, 2, 3, 4]"], "A", "range(1, 5) produces 1, 2, 3, 4. Each value is squared: 1, 4, 9, 16."),
    ("Programming", "JavaScript", "Medium", "What does this JavaScript statement print?", "console.log(typeof null);", ["null", "undefined", "object", "number"], "C", "typeof null returns \"object\" - a long-standing quirk of the language."),
    ("Programming", "Data Structures", "Easy", "Which data structure follows the First-In-First-Out (FIFO) principle?", "", ["Stack", "Queue", "Tree", "Graph"], "B", "In a queue the element added first is removed first, like people waiting in a line."),
    ("Programming", "Python", "Easy", "What is the output of this Python program?", "print(10 // 3, 10 % 3)", ["3 1", "3.33 1", "3 3", "1 3"], "A", "// is floor division (10 // 3 = 3) and % is the remainder (10 % 3 = 1)."),
    ("Web Development", "HTML", "Easy", "Which HTML tag defines the largest (top-level) heading?", "", ["<head>", "<h6>", "<h1>", "<title>"], "C", "<h1> is the highest-level heading; <h6> is the smallest. <head> and <title> are not headings."),
    ("Web Development", "CSS", "Easy", "Which CSS property changes the colour of text?", "", ["font-style", "color", "text-align", "background"], "B", "The color property sets the foreground (text) colour. background sets the background."),
    ("Web Development", "HTTP", "Medium", "Which HTTP status code means that the requested resource was not found?", "", ["200", "301", "404", "500"], "C", "404 Not Found. 200 is OK, 301 is a permanent redirect and 500 is a server error."),
    ("Database Concepts", "SQL", "Easy", "Which SQL statement is used to retrieve rows from a table?", "", ["INSERT", "SELECT", "UPDATE", "CREATE"], "B", "SELECT reads data; INSERT adds rows, UPDATE changes rows and CREATE defines new objects."),
    ("Database Concepts", "Keys", "Medium", "Which statement about a PRIMARY KEY is correct?", "", ["It may contain duplicate values", "It uniquely identifies each row and cannot be NULL", "It can only be used on text columns", "A table can have several primary keys"], "B", "A primary key uniquely identifies every row and cannot be NULL. A table has exactly one primary key (which may span several columns)."),
    ("Database Concepts", "Joins", "Hard", "Which JOIN returns only the rows that have matching values in both tables?", "", ["LEFT JOIN", "RIGHT JOIN", "INNER JOIN", "FULL OUTER JOIN"], "C", "INNER JOIN keeps only matching rows; the outer joins also keep unmatched rows from one or both sides."),
]


def verify():
    """Re-check the answers that can be executed."""
    expect = {"B": 1, "A": 0, "C": 2, "D": 3}
    assert len(Q) == 20
    for cat, topic, diff, q, code, opts, ans, exp in Q:
        assert len(opts) == 4 and len(set(opts)) == 4 and ans in "ABCD", q
        if topic == "Python" and code:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                exec(code)
            assert buf.getvalue().strip() == opts[expect[ans]], (code, buf.getvalue(), opts[expect[ans]])
    assert 150 / 15 * 3.6 == 36.0 and 154 / 7 == 22 and 60 / 4 == 15 and 5 * 64 // 8 == 40 and 25 * 0 == 0
    assert 800 * 1.25 == 1000 and (5 ** 2 + 12 ** 2) ** 0.5 == 13


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build():
    verify()
    os.makedirs(OUT, exist_ok=True)
    ss = getSampleStyleSheet()
    H = ParagraphStyle("H", parent=ss["Heading1"], textColor=INK, fontSize=24, spaceAfter=4)
    H2 = ParagraphStyle("H2", parent=ss["Heading2"], textColor=INK, fontSize=15, spaceBefore=10, spaceAfter=6)
    B = ParagraphStyle("B", parent=ss["BodyText"], textColor=INK, fontSize=10, leading=14, alignment=TA_LEFT)
    S = ParagraphStyle("S", parent=B, fontSize=8.5, textColor=MUTED, leading=11)
    QS = ParagraphStyle("Q", parent=B, fontSize=11, leading=15, fontName="Helvetica-Bold")
    code_style = ParagraphStyle("C", parent=B, fontName="Courier", fontSize=9, backColor=colors.HexColor("#EEEDFF"), borderPadding=5, leading=12)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(18 * mm, 10 * mm, "Question Me (Q me) - Question Bank Demo")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, "Page %d" % doc.page)
        canvas.setFillColor(PRIMARY)
        canvas.rect(0, A4[1] - 6 * mm, A4[0], 6 * mm, stroke=0, fill=1)
        canvas.restoreState()

    path = os.path.join(OUT, "Question_Bank_Demo.pdf")
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title="Question Me - Question Bank Demo", author="Question Me (Q me)", subject="20 sample multiple-choice questions")
    story = [Paragraph("Question Me", H), Paragraph("Question Bank Demo &mdash; 20 sample multiple-choice questions", H2),
             Paragraph("These questions show the exact structure Question Me expects. Use them as a model when preparing your own questions, "
                       "and import them (or your own) from the admin <b>Question Bank</b> page.", B), Spacer(1, 6)]
    how = [
        "<b>1. Prepare a spreadsheet.</b> Create a CSV or Excel (.xlsx) file with one question per row and these column headings: "
        "<b>Question, Option A, Option B, Option C, Option D, Correct, Category, Topic, Difficulty, Level, Explanation, Code</b>.",
        "<b>2. Required columns.</b> Question, Option A, Option B, Correct (A, B, C or D), Category and Difficulty (Easy, Medium or Hard). "
        "Option C/D, Topic, Level, Explanation and Code are optional. Use 2 to 4 different options.",
        "<b>3. Level (optional).</b> Enter a level number to attach the question to that level. Leave it empty to add it to the general pool "
        "(used to fill levels and mock tests that need extra questions).",
        "<b>4. Check first.</b> In Admin &rarr; Question Bank choose <b>Import</b>, pick the file and leave &ldquo;Check only&rdquo; ticked. "
        "The page lists every row with a problem (missing option, duplicate, wrong difficulty, etc.).",
        "<b>5. Import.</b> Untick &ldquo;Check only&rdquo; and run again. Duplicate questions are skipped; existing questions are never changed or deleted.",
        "<b>6. Tips.</b> Keep options short and distinct, write an explanation for every question (students see it after the test), "
        "and put code in the Code column rather than in the question text.",
    ]
    for p in how:
        story += [Paragraph(p, B), Spacer(1, 4)]
    story += [Spacer(1, 4), Paragraph("The 20 questions in this file are also available as <b>Question_Bank_Demo.csv</b> in the project's <i>static/downloads</i> folder, ready to import.", S), PageBreak()]
    for n, (cat, topic, diff, q, code, opts, ans, exp) in enumerate(Q, 1):
        head = Table([[Paragraph("<b>Question %d</b>" % n, B), Paragraph("%s &nbsp;|&nbsp; %s &nbsp;|&nbsp; %s" % (cat, topic, diff), S)]], colWidths=[32 * mm, 138 * mm])
        head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LAV), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        block = [head, Spacer(1, 4), Paragraph(esc(q), QS)]
        if code:
            block += [Spacer(1, 3), Preformatted(code, code_style)]
        rows = [[Paragraph("<b>%s</b>" % "ABCD"[i], B), Paragraph(esc(o), B)] for i, o in enumerate(opts)]
        t = Table(rows, colWidths=[8 * mm, 160 * mm])
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        ci = "ABCD".index(ans)
        style.append(("BACKGROUND", (0, ci), (-1, ci), PEACH))
        t.setStyle(TableStyle(style))
        block += [Spacer(1, 4), t, Spacer(1, 4),
                  Paragraph("<b>Correct answer:</b> %s &mdash; %s" % (ans, esc(opts[ci])), B),
                  Paragraph("<b>Explanation:</b> %s" % esc(exp), B), Spacer(1, 12)]
        story.append(KeepTogether(block))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)

    csv_path = os.path.join(OUT, "Question_Bank_Demo.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["Question", "Option A", "Option B", "Option C", "Option D", "Correct", "Category", "Topic", "Difficulty", "Level", "Explanation", "Code"])
        for cat, topic, diff, q, code, opts, ans, exp in Q:
            w.writerow([q, *opts, ans, cat, topic, diff, "", exp, code])
    print("wrote", path, os.path.getsize(path), "bytes and", csv_path)


if __name__ == "__main__":
    build()
