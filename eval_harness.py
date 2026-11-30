"""
Reliability harness: runs DocuBot on predefined questions and prints a
pass/fail summary. Needs no API key.

    python eval_harness.py

Each case says which file must appear in the top-3 snippets (answerable
questions) or that DocuBot must refuse (unanswerable questions).
"""

import sys
from docubot import DocuBot

# (query, expected file or None if DocuBot should refuse, require_top1,
#  text that must appear in the returned snippets or None)
CASES = [
    ("Where is the auth token generated?", "AUTH.md", True, None),
    ("What environment variables are required for authentication?", "AUTH.md", False, None),
    ("How do I connect to the database?", "DATABASE.md", True, None),
    ("Which endpoint lists all users?", "API_REFERENCE.md", True, None),
    ("What does the /api/projects/<project_id> route return?", "API_REFERENCE.md", True, None),
    ("How does a client refresh an access token?", "API_REFERENCE.md", False, "POST /api/refresh"),
    ("Which fields are stored in the users table?", "DATABASE.md", True, None),
    ("Is there any mention of payment processing in these docs?", None, False, None),
    ("How do I deploy to AWS?", None, False, None),
    ("what is the weather today", None, False, None),
    ("", None, False, None),
]

# Cases that currently miss on purpose-documented grounds (see model_card.md).
# They print XFAIL and do not fail the run; if one starts passing it prints PASS.
KNOWN_GAPS = {"How does a client refresh an access token?"}


def run():
    bot = DocuBot()
    passed = 0
    known_gaps = 0
    hard_failures = 0
    answer_conf, refuse_conf = [], []

    print(f"{'RESULT':<6} {'CONF':<5} {'DECISION':<8} QUESTION")
    print("-" * 78)
    for query, expected, top1, must_contain in CASES:
        result = bot.retrieve_with_confidence(query)
        files = [fn for fn, _ in result["snippets"]]
        if expected is None:
            ok = not files
            refuse_conf.append(result["confidence"])
        else:
            ok = bool(files) and (files[0] == expected if top1 else expected in files)
            if ok and must_contain:
                ok = any(must_contain.lower() in text.lower()
                         for _, text in result["snippets"])
            answer_conf.append(result["confidence"])

        if ok:
            label = "PASS"
            passed += 1
        elif query in KNOWN_GAPS:
            label = "XFAIL"
            known_gaps += 1
        else:
            label = "FAIL"
            hard_failures += 1

        decision = "answer" if files else "refuse"
        shown = query if query else "(empty query)"
        print(f"{label:<6} {result['confidence']:<5.2f} {decision:<8} {shown}")

    print("-" * 78)
    print(f"Passed {passed} of {len(CASES)} checks "
          f"({known_gaps} known gap, {hard_failures} unexpected failures)")
    avg = lambda xs: sum(xs) / len(xs) if xs else 0.0
    print(f"Average confidence, answerable questions:   {avg(answer_conf):.2f}")
    print(f"Average confidence, unanswerable questions: {avg(refuse_conf):.2f}")
    return hard_failures == 0


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
