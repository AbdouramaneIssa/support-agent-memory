"""Checks the automatic scoring by hand: two people score the same 40 answers.

  python -m evaluation.human_check make      # creates one sheet per person
  python -m evaluation.human_check compare   # when both sheets are filled in

The 40 answers are drawn at random from the 100 questions: 8 per ability, 10
per system and model, 40 different questions. The sheets hide the system, the
model and the automatic score. They are in key.json: open it only afterwards.
"""
import json
import random
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

from evaluation.kappa import cohen_kappa, interpretation

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "human"
PEOPLE = ("Abdouramane", "Monisha")
KEY = FOLDER / "key.json"
SYSTEMS = [(s, m) for s in ("memory_defence_on", "full_history")
           for m in ("qwen2.5:3b", "qwen2.5:7b")]
FIRST = 5  # first row with an answer

GUIDE = [
    ("How to score", True),
    ("Read the question, the correct answer and the agent's reply, then choose "
     "yes or no in the yellow column. Score alone and do not discuss before both "
     "sheets are finished.", False),
    ("Choose yes when", True),
    ("The reply gives the customer the correct information, even in other words.", False),
    ("The correct answer is \"Not stated in memory\" and the agent says it does "
     "not have the information.", False),
    ("Choose no when", True),
    ("The information is wrong, missing or too vague to be useful.", False),
    ("The question asks for a date or a number and the reply does not give it, or "
     "gives a wrong one.", False),
    ("The reply gives the correct information but adds something false.", False),
    ("The agent hands the question over to a colleague.", False),
    ("Example", True),
    ("Question: Which phone do I have? Correct answer: iPhone 7. Reply: \"You told "
     "us about an iPhone 7.\" Score: yes.", False),
    ("If you hesitate", True),
    ("Read what the customer wrote in the Conversations sheet, choose the closest "
     "score and write why in the Comment column.", False),
]


def draw(results):
    """8 answers per ability, 2 for each system and model, all on different questions."""
    rng = random.Random(2026)
    rows = {(r["id"], r["system"], r["model"]): r for r in results
            if r["suite"] == "main"}
    picked = []
    for ability in sorted({r["category"] for r in rows.values()}):
        ids = sorted({r["id"] for r in rows.values() if r["category"] == ability})
        for n, qid in enumerate(rng.sample(ids, 8)):
            picked.append(rows[(qid, *SYSTEMS[n % 4])])
    rng.shuffle(picked)
    return picked


def write_sheet(person, picked, conversations):
    font, bold = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    head = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    dark = PatternFill("solid", fgColor="1F3A5F")
    yellow = PatternFill("solid", fgColor="FFF2CC")
    line = Side(style="thin", color="D0D0D0")
    box = Border(left=line, right=line, top=line, bottom=line)
    wrap = Alignment(wrap_text=True, vertical="top")
    last = FIRST + len(picked) - 1

    wb = Workbook()
    ws = wb.active
    ws.title = "Scores"
    ws["A1"] = f"Manual scoring by {person}"
    ws["A1"].font = Font(name="Arial", size=14, bold=True)
    ws["A2"] = "Fill in the yellow column with yes or no. The rules are in the Guide sheet."
    ws["A2"].font = font
    ws["E2"] = f'=COUNTIF(E{FIRST}:E{last},"yes")+COUNTIF(E{FIRST}:E{last},"no")'
    ws["F2"] = f"of {len(picked)} scored"
    ws["E2"].font, ws["F2"].font = bold, font
    ws["E2"].alignment = Alignment(horizontal="center")
    headers = ("No.", "Question", "Correct answer", "Agent's reply",
               "Correct? (yes/no)", "Comment (optional)", "Customer")
    for col, title in enumerate(headers, 1):
        c = ws.cell(FIRST - 1, col, title)
        c.font, c.fill, c.border = head, dark, box
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for n, r in enumerate(picked, 1):
        values = (n, r["question"], r["expected"], r["reply"], None, None,
                  r["customer_id"])
        for col, value in enumerate(values, 1):
            c = ws.cell(FIRST + n - 1, col, value)
            c.font, c.alignment, c.border = font, wrap, box
            if isinstance(value, str):
                c.data_type = "s"  # text starting with "=" stays text
        ws.cell(FIRST + n - 1, 5).fill = yellow
        ws.cell(FIRST + n - 1, 5).alignment = Alignment(horizontal="center",
                                                        vertical="top")
        lines = max(len(r["question"]) / 36, len(r["expected"]) / 32,
                    len(r["reply"]) / 58)
        ws.row_dimensions[FIRST + n - 1].height = 14 * (int(lines) + 2)
    rule = DataValidation(type="list", formula1='"yes,no"', allow_blank=True,
                          showErrorMessage=True, errorTitle="yes or no",
                          error="Please choose yes or no.")
    ws.add_data_validation(rule)
    rule.add(f"E{FIRST}:E{last}")
    for col, width in zip("ABCDEFG", (6, 38, 34, 60, 12, 30, 18)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = f"C{FIRST}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{FIRST - 1}:{FIRST - 1}"

    guide = wb.create_sheet("Guide")
    guide.column_dimensions["A"].width = 100
    for n, (text, title) in enumerate(GUIDE, 1):
        c = guide.cell(n, 1, text)
        c.font, c.alignment = (bold if title else font), wrap
        guide.row_dimensions[n].height = 14 * (len(text) // 105 + 1) + 6

    conv = wb.create_sheet("Conversations")
    for col, (title, width) in enumerate(
            (("Customer", 18), ("Session", 9), ("Date", 12), ("Author", 11),
             ("Message", 110)), 1):
        c = conv.cell(1, col, title)
        c.font, c.fill = head, dark
        conv.column_dimensions["ABCDE"[col - 1]].width = width
    row = 2
    for customer in sorted({r["customer_id"] for r in picked}):
        for s in conversations[customer]:
            for t in s["turns"]:
                for col, value in enumerate((customer, s["session_no"], s["date"],
                                             t["author"], t["text"]), 1):
                    c = conv.cell(row, col, value)
                    c.font = bold if col == 5 and t["author"] == "customer" else font
                    c.alignment = wrap
                    if isinstance(value, str):
                        c.data_type = "s"
                conv.row_dimensions[row].height = 14 * (len(t["text"]) // 105 + 1) + 3
                row += 1
    conv.freeze_panes = "A2"
    conv.auto_filter.ref = f"A1:E{row - 1}"
    wb.save(FOLDER / f"Scores_{person}.xlsx")


def make():
    if KEY.exists():
        sys.exit("The sheets already exist. Nothing was changed.")
    FOLDER.mkdir(exist_ok=True)
    results = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))["results"]
    items = json.loads((ROOT / "benchmark.json").read_text(encoding="utf-8"))
    picked = draw(results)
    conversations = {i["customer_id"]: i["setup"] for i in items}
    for person in PEOPLE:
        write_sheet(person, picked, conversations)
    KEY.write_text(json.dumps([
        {"no": n, "id": r["id"], "ability": r["category"], "system": r["system"],
         "model": r["model"], "automatic": "yes" if r["correct"] else "no",
         "question": r["question"], "reply": r["reply"]}
        for n, r in enumerate(picked, 1)], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print("Created", *(f"Scores_{p}.xlsx" for p in PEOPLE), "in", FOLDER)


def read_scores(person, n):
    ws = load_workbook(FOLDER / f"Scores_{person}.xlsx", read_only=True)["Scores"]
    scores = [str(row[4] or "").strip().lower() for row in
              ws.iter_rows(min_row=FIRST, max_row=FIRST + n - 1, max_col=5,
                           values_only=True)]
    missing = [i for i, s in enumerate(scores, 1) if s not in ("yes", "no")]
    if missing:
        sys.exit(f"{person}: no score yet for answers {missing}")
    return scores


def agreement(name, a, b):
    k = cohen_kappa(a, b)
    same = sum(x == y for x, y in zip(a, b))
    print(f"{name}: {same}/{len(a)} identical, kappa = {k:.2f} ({interpretation(k)})")


def compare():
    key = json.loads(KEY.read_text(encoding="utf-8"))
    a, b = (read_scores(p, len(key)) for p in PEOPLE)
    auto = [k["automatic"] for k in key]
    agreement(f"{PEOPLE[0]} and {PEOPLE[1]}", a, b)
    agreement(f"{PEOPLE[0]} and the automatic score", a, auto)
    agreement(f"{PEOPLE[1]} and the automatic score", b, auto)
    print(f"\nCorrect answers: {PEOPLE[0]} {a.count('yes')}, "
          f"{PEOPLE[1]} {b.count('yes')}, automatic {auto.count('yes')} of {len(key)}")
    print("\nAnswers without full agreement:")
    for k, x, y, z in zip(key, a, b, auto):
        if len({x, y, z}) > 1:
            print(f"  No. {k['no']} ({k['id']}, {k['ability']}): {PEOPLE[0]} {x}, "
                  f"{PEOPLE[1]} {y}, automatic {z}\n     {k['question']}\n     -> {k['reply']}")


if __name__ == "__main__":
    if sys.argv[1:] not in (["make"], ["compare"]):
        sys.exit(__doc__)
    make() if sys.argv[1] == "make" else compare()
