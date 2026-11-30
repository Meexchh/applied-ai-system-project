"""Runs a few questions end-to-end in retrieval-only mode (no API key needed)
and writes a log to docubot.log.

    python run_demo.py
"""

from docubot import DocuBot, setup_logging

QUESTIONS = [
    "Where is the auth token generated?",
    "Which endpoint lists all users?",
    "How do I deploy to AWS?",
]

if __name__ == "__main__":
    setup_logging()
    bot = DocuBot()
    for question in QUESTIONS:
        print("=" * 60)
        print(f"Question: {question}\n")
        print(bot.answer_retrieval_only(question))
        print()
