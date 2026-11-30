"""
Reliability harness: runs DocuBot on predefined questions and prints a
pass/fail summary. Needs no API key.

    python eval_harness.py

Each case says which file must appear in the top-3 snippets (answerable
questions) or that DocuBot must refuse (unanswerable questions).
"""

import sys
from docubot import DocuBot

# (query, expected file or None if DocuBot should refuse, require_top1)
CASES = [
    ("Where is the auth token generated?", "AUTH.md", True),
    ("What environment variables are required for authentication?", "AUTH.md", False),
    ("How do I connect to the database?", "DATABASE.md", True),
    ("Which endpoint lists all users?", "API_REFERENCE.md", True),
    ("What does the /api/projects/<project_id> route return?", "API_REFERENCE.md", True),
    ("How does a client refresh an access token?", "AUTH.md", False),
    ("Which fields are stored in the users table?", "DATABASE.md", True),
    ("Is there any mention of payment processing in these docs?", None, False),
    ("How do I deploy to AWS?", None, False),
    ("what is the weather today", None, False),
    ("", None, False),
]


def run():
    bot = DocuBot()
    passed = 0
    answer_conf, refuse_conf = [], []

    print(f"{'RESULT':<6} {'CONF':<5} {'DECISION':<8} QUESTION")
    print("-" * 78)
    for query, expected, top1 in CASES:
        result = bot.retrieve_with_confidence(query)
        files = [fn for fn, _ in result["snippets"]]
        if expected is None:
            ok = not files
            (refuse_conf).append(result["confidence"])
        else:
            ok = bool(files) and (files[0] == expected if top1 else expected in files)
            answer_conf.append(result["confidence"])
        passed += ok
        decision = "answer" if files else "refuse"
        shown = query if query else "(empty query)"
        print(f"{'PASS' if ok else 'FAIL':<6} {result['confidence']:<5.2f} {decision:<8} {shown}")

    print("-" * 78)
    print(f"Passed {passed} of {len(CASES)} checks")
    avg = lambda xs: sum(xs) / len(xs) if xs else 0.0
    print(f"Average confidence, answerable questions:   {avg(answer_conf):.2f}")
    print(f"Average confidence, unanswerable questions: {avg(refuse_conf):.2f}")
    return passed == len(CASES)


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
