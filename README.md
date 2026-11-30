# DocuBot: A Reliable Documentation Assistant

## Original Project
This project extends **DocuBot**, the retrieval-augmented documentation assistant from the AI110 DocuBot tinker activity. The original goal was to answer developer questions about a project's docs folder, comparing three modes: naive LLM generation over everything, retrieval only, and retrieval plus an LLM (RAG). Its starter code could load docs, but retrieval, scoring and refusal logic were left as TODOs and it had no logging, tests or confidence reporting.

## Summary
DocuBot answers questions like "Where is the auth token generated?" by searching your local docs, returning the most relevant paragraphs, and **saying "I do not know" when the docs don't support an answer**. This version adds the pieces that make an AI feature trustworthy: a **confidence score** on every result, a **refusal guardrail** that stops weak matches from reaching the user (or the LLM), **logging** of every decision, **error handling**, and an **automated reliability suite** (20 unit tests plus an 11-case evaluation harness). It matters because a documentation bot that confidently invents an endpoint or config value is worse than no bot.

**AI feature chosen:** Reliability and Testing System (confidence scoring + guardrail + evaluation harness), integrated into retrieval so the confidence score decides whether the system answers or refuses. Retrieval-Augmented Generation is also implemented (`answer_rag`), see the note on the LLM modes below.

## Architecture Overview
The Mermaid source is in [`diagrams/architecture.mmd`](diagrams/architecture.mmd) (rendered copy: `assets/architecture.png`).

1. **Indexing (once at startup):** documents in `docs/` are loaded (with a built-in fallback corpus if the folder is missing), split into paragraph chunks, and turned into an inverted index (word to chunk ids).
2. **Query:** the question is validated (non-empty, has meaningful words), tokenized and stemmed, and matched to candidate chunks through the index.
3. **Scoring and confidence:** chunks are ranked by distinct matching query words plus a density tie-breaker. Confidence is the fraction of meaningful query words found in the best chunk.
4. **Guardrail:** if the best chunk matches fewer than 2 query words, DocuBot refuses. In RAG mode the LLM is never called on a refusal.

5. **Output:** Mode 2 (retrieval only) shows the top 3 snippets with their confidence. Mode 3 (RAG) sends only those snippets to Gemini with instructions to answer from them alone. Mode 1 (naive LLM) is the baseline: it sends only the question to Gemini with no docs and no guardrail, and the other two modes are compared against it.
6. **Failure handling:** with no `GEMINI_API_KEY`, modes 1 and 3 report that they are unavailable and retrieval-only still works. If a Gemini call fails, the error is caught and a message is returned instead of crashing.
7. **Human check and testing:** the user is expected to verify the cited file, and the tests and eval harness check the guardrail and confidence behavior automatically. Every decision is logged to `docubot.log`.

## Setup Instructions
```bash
git clone https://github.com/Meexchh/applied-ai-system-project.git
cd applied-ai-system-project
python -m pip install --upgrade pip
pip install -r requirements.txt
```
Retrieval-only mode, the tests and the evaluation harness need **no API key**. To use Modes 1 and 3 (LLM), copy `.env.example` to `.env` and set `GEMINI_API_KEY=your_key`.

```bash
python main.py            # interactive menu: 1 naive LLM, 2 retrieval only, 3 RAG
python run_demo.py        # 3 example questions, retrieval only
python eval_harness.py    # 11-case pass/fail evaluation
python -m unittest -v     # 20 unit tests
```
A log of each query, confidence and decision is written to `docubot.log`.

## Sample Interactions
These outputs were produced by running `python run_demo.py` (saved in `assets/sample_run.txt`).

```text
============================================================
Question: Where is the auth token generated?

(confidence: 1.00, high)

---
[AUTH.md]
## Token Generation
Tokens are created by the `generate_access_token` function in the `auth_utils.py` module. The function takes a user ID and returns a signed JSON Web Token string.

---
[AUTH.md]
# Authentication Guide
This document explains how authentication works in the sample application. It covers token generation, required environment variables, and the expected client workflow.

---
[AUTH.md]
## Environment Variables
The authentication system depends on two variables:

- `AUTH_SECRET_KEY`  
  A secret string used to sign all access tokens. Must be long and unpredictable.

- `TOKEN_LIFETIME_SECONDS`  
  Controls how long a generated token remains valid. Defaults to 3600 seconds if not set.


============================================================
Question: Which endpoint lists all users?

(confidence: 0.67, medium)

---
[API_REFERENCE.md]
### GET /api/users
Returns a list of all users. Only accessible to admins.

---
[DATABASE.md]
A user listed as admin automatically has full access to the project.

---
[DATABASE.md]
## Query Helpers
The `db.py` module exposes several helpful functions:

- `get_user_by_id(user_id)`  
Returns a dictionary with user details or None if not found.

- `get_all_users()`  
Returns a list of all user records.

- `get_projects_for_user(user_id)`  
Returns all projects where the user has at least viewer access.

- `get_project_details(project_id)`  
Returns a single project record, including its metadata.


============================================================
Question: How do I deploy to AWS?

I do not know based on these docs.
```

What each case shows:
- **Question 1:** high confidence (1.00); every query word appears in the top snippet, which names `generate_access_token` in `auth_utils.py`.
- **Question 2:** medium confidence (0.67); the right snippet (`GET /api/users`) ranks first, but lower-ranked snippets are only loosely related. This is why the confidence label matters.
- **Question 3:** nothing in the docs relates to AWS, so the guardrail refuses instead of guessing.

## Reliability and Guardrail Results
`python eval_harness.py` (saved in `assets/eval_results.txt`):

```text
RESULT CONF  DECISION QUESTION
------------------------------------------------------------------------------
PASS   1.00  answer   Where is the auth token generated?
PASS   1.00  answer   What environment variables are required for authentication?
PASS   1.00  answer   How do I connect to the database?
PASS   0.67  answer   Which endpoint lists all users?
PASS   0.60  answer   What does the /api/projects/<project_id> route return?
PASS   1.00  answer   How does a client refresh an access token?
PASS   0.50  answer   Which fields are stored in the users table?
PASS   0.33  refuse   Is there any mention of payment processing in these docs?
PASS   0.00  refuse   How do I deploy to AWS?
PASS   0.00  refuse   what is the weather today
PASS   0.00  refuse   (empty query)
------------------------------------------------------------------------------
Passed 10 of 11 checks (1 known gap, 0 unexpected failures)
Average confidence, answerable questions:   0.82
Average confidence, unanswerable questions: 0.08
```

`python -m unittest` (saved in `assets/test_results.txt`):

```text
----------------------------------------------------------------------
Ran 20 tests in 0.012s

OK
```

Excerpt of `docubot.log` from the demo run (`assets/docubot_log_sample.txt`):

```text
2026-11-30 02:51:14,103 INFO Indexed 4 documents into 68 chunks (345 index words)
2026-11-30 02:51:14,104 INFO mode=retrieval query='Where is the auth token generated?' confidence=1.00 files=['AUTH.md', 'AUTH.md', 'AUTH.md'] decision=answer (answered from retrieved snippets)
2026-11-30 02:51:14,104 INFO mode=retrieval query='Which endpoint lists all users?' confidence=0.67 files=['API_REFERENCE.md', 'DATABASE.md', 'DATABASE.md'] decision=answer (answered from retrieved snippets)
2026-11-30 02:51:14,104 INFO mode=retrieval query='How do I deploy to AWS?' confidence=0.00 files=[] decision=refuse (no chunk shares a word with the query)
```

## Design Decisions
- **Paragraph chunks instead of whole files.** Whole-file retrieval buried answers in long text. Paragraphs are small enough to read quickly. Headings stay attached to the paragraph below them, and tables, lists and code blocks stay attached to the paragraph above, so a snippet keeps its context.
- **Simple word-overlap scoring.** It is easy to explain and debug line by line. The trade-off is that it is lexical, not semantic, so synonyms are missed.
- **4-letter stemming.** Comparing words by their first 4 letters lets "token"/"tokens" and "list"/"lists" match. The trade-off is that it can also merge unrelated words (for example "data" and "database").
- **Density tie-breaker.** An early version broke ties by raw word count, which let long merged chunks beat short, focused ones. Using match density fixed that.
- **Refuse by default.** A confident wrong answer is worse than "I do not know", so weak evidence means refusal, and the LLM is never called without evidence.
- **Confidence = query-word coverage.** Easy to explain, but it measures how many question words were found, not whether the answer is correct (see limitations in `model_card.md`).

## Testing Summary
- 20 of 20 unit tests pass. They cover tokenizing, ranking, refusal, empty and stopword-only queries, confidence ranges, missing and unreadable docs, and the RAG path (using stub LLM clients, so no API key is needed).
- 10 of 11 evaluation cases pass; the 11th is a documented known gap (the refresh-token question, reported as XFAIL). Average confidence is 0.82 on answerable questions and 0.08 on unanswerable ones, so the score separates them well on this small set.
- **What did not work at first:** an early version refused "Where is the auth token generated?" because "token" did not match "tokens" (fixed with stemming), and raw-count tie-breaking returned long, unfocused chunks (fixed with density).
- **What still fails:** "How does a client refresh an access token?" scores 1.00 confidence but the `POST /api/refresh` section is not among the top 3 snippets. The score says the words matched, not that the answer is complete.
- **Not run:** the live Gemini modes (1 and 3). I did not have a working API key, so those modes are untested against the real model. Their code paths are covered only by unit tests with stub clients.

## Reflection
This project taught me that the reliable part of an AI system is mostly the code around the model: what evidence it sees, when it is allowed to answer, and how its behavior is checked. Writing the tests first exposed bugs I would have missed by eyeballing a few answers, and it showed that a "confidence" number is only useful once you know what it actually measures. More detail on limitations, misuse, and how I worked with an AI assistant is in [`model_card.md`](model_card.md).

## Project Structure
```text
docubot.py          retrieval, confidence, guardrail, logging
main.py             interactive CLI (3 modes)
llm_client.py       Gemini wrapper (naive and RAG prompts)
evaluation.py       starter retrieval hit-rate check
eval_harness.py     pass/fail reliability harness
run_demo.py         example runs for the README
tests/              unit tests
docs/               sample documentation corpus
diagrams/           Mermaid architecture source
assets/             rendered diagram and saved run output
model_card.md       reflection, limitations, ethics
```
## Portfolio Reflection

**GitHub:** https://github.com/Meexchh/applied-ai-system-project

This project shows that I treat reliability as part of building an AI system, not as something added at the end. DocuBot's most important feature is when it refuses to answer: a confidence score and a guardrail stop weak matches from reaching the user or the LLM, because a documentation bot that confidently invents an endpoint is worse than no bot. I built the checks first and let them find the bugs. A plural/singular mismatch made a basic question get refused, and raw word counts let long chunks beat focused ones, so I fixed both with 4-letter stemming and a density tie-breaker. Near the end, my own harness was passing a case that my README said failed, because it only checked for the right file, not the right section. I tightened the check, and it now reports that gap as a known failure instead of hiding it. I also chose not to fill in outputs for the Gemini modes I couldn't run, and documented that plainly. Together, these choices show how I want to work as an AI engineer: build the guardrails, measure what the system does, and report its limits honestly.