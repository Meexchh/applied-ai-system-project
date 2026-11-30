"""
Core DocuBot class responsible for:
- Loading documents from the docs/ folder
- Building a simple retrieval index (chunks + inverted index)
- Retrieving relevant snippets with a confidence score and a refusal guardrail
- Supporting retrieval only answers
- Supporting RAG answers when paired with Gemini
- Logging every query so behavior can be audited
"""

import os
import re
import glob
import logging

logger = logging.getLogger("docubot")

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "in", "on",
    "for", "and", "or", "it", "its", "this", "that", "how", "do", "does", "i",
    "where", "which", "what", "who", "when", "my", "me", "we", "you", "your",
    "can", "with", "as", "at", "by", "from", "there", "about", "any", "these",
    "mention", "all",
}

# Guardrail: the best snippet must match at least this many distinct query
# words (or every query word, if the query has fewer meaningful words).
MIN_SCORE = 2

REFUSAL = "I do not know based on these docs."


def setup_logging(log_file="docubot.log", level=logging.INFO):
    """Send DocuBot's log messages to a file (safe to call more than once)."""
    if any(isinstance(h, logging.FileHandler) for h in logger.handlers):
        return
    handler = logging.FileHandler(log_file, encoding="utf8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(level)


def tokenize(text):
    """Lowercase, split into alphanumeric words, drop stopwords.

    Words are reduced to their first 4 letters (crude stemming) so that
    "token"/"tokens" and "list"/"lists" match each other.
    """
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w[:4] for w in words if w not in STOPWORDS and len(w) > 1]


def confidence_label(confidence):
    """Turn a 0..1 confidence number into a human-readable label."""
    if confidence >= 0.75:
        return "high"
    if confidence >= 0.5:
        return "medium"
    return "low"


class DocuBot:
    def __init__(self, docs_folder="docs", llm_client=None):
        """
        docs_folder: directory containing project documentation files
        llm_client: optional Gemini client for LLM based answers
        """
        self.docs_folder = docs_folder
        self.llm_client = llm_client

        # Load documents into memory
        self.documents = self.load_documents()  # List of (filename, text)

        # Build a retrieval index
        self.chunks = []  # List of (filename, paragraph text), set by build_index
        self.index = self.build_index(self.documents)
        logger.info("Indexed %d documents into %d chunks (%d index words)",
                    len(self.documents), len(self.chunks), len(self.index))

    # -----------------------------------------------------------
    # Document Loading
    # -----------------------------------------------------------

    def load_documents(self):
        """
        Loads all .md and .txt files inside docs_folder.
        Returns a list of tuples: (filename, text)

        Error handling: if the folder is missing or empty, falls back to the
        small built-in corpus in dataset.py instead of crashing.
        """
        docs = []
        pattern = os.path.join(self.docs_folder, "*.*")
        for path in sorted(glob.glob(pattern)):
            if path.endswith(".md") or path.endswith(".txt"):
                try:
                    with open(path, "r", encoding="utf8") as f:
                        text = f.read()
                except (OSError, UnicodeDecodeError) as exc:
                    logger.error("Could not read %s: %s", path, exc)
                    continue
                docs.append((os.path.basename(path), text))

        if not docs:
            logger.warning("No documents found in %r; using fallback corpus",
                           self.docs_folder)
            from dataset import load_fallback_documents
            docs = load_fallback_documents()
        return docs

    # -----------------------------------------------------------
    # Index Construction
    # -----------------------------------------------------------

    def build_chunks(self, documents):
        """Split each document into paragraph-sized chunks (blank-line separated).

        A lone heading line is kept attached to the paragraph below it so a
        snippet still shows what section it came from.
        """
        chunks = []
        for filename, text in documents:
            pending_heading = ""
            for para in re.split(r"\n\s*\n", text):
                para = para.strip()
                if not para:
                    continue
                if para.startswith("#") and "\n" not in para:
                    pending_heading = para + "\n"
                    continue
                # Tables, bullet lists and code blocks belong to the paragraph above.
                if chunks and chunks[-1][0] == filename and re.match(
                    r"(\||- |\* |\d+\. |```)", para
                ):
                    prev_name, prev_text = chunks[-1]
                    chunks[-1] = (prev_name, prev_text + "\n\n" + para)
                    continue
                chunks.append((filename, pending_heading + para))
                pending_heading = ""
        return chunks

    def build_index(self, documents):
        """
        Build an inverted index mapping each word to the set of chunk ids
        (positions in self.chunks) that contain it.
        """
        self.chunks = self.build_chunks(documents)
        index = {}
        for chunk_id, (_filename, text) in enumerate(self.chunks):
            for word in set(tokenize(text)):
                index.setdefault(word, set()).add(chunk_id)
        return index

    # -----------------------------------------------------------
    # Scoring and Retrieval
    # -----------------------------------------------------------

    def score_document(self, query, text):
        """
        Relevance score = number of distinct meaningful query words found in the
        text, plus a tie-breaking bonus (below 1) for how dense the query words
        are in the snippet, so short focused snippets beat long ones.
        """
        text_words = tokenize(text)
        text_set = set(text_words)
        query_set = set(tokenize(query))
        distinct = sum(1 for word in query_set if word in text_set)
        occurrences = sum(text_words.count(word) for word in query_set)
        density = occurrences / len(text_words) if text_words else 0
        return distinct + 0.9 * density

    def retrieve_with_confidence(self, query, top_k=3):
        """
        Retrieve snippets and report how much to trust them.

        Returns a dict:
            snippets:   list of (filename, text), best first ([] means refuse)
            confidence: 0..1, the share of meaningful query words found in
                        the best snippet
            label:      "high" / "medium" / "low" / "none"
            reason:     why the system answered or refused (also logged)
        """
        query = (query or "").strip()
        if not query:
            return self._result([], 0.0, "empty query")

        query_words = set(tokenize(query))
        if not query_words:
            return self._result([], 0.0, "no meaningful words in query")

        # Only score chunks that share at least one word with the query.
        candidate_ids = set()
        for word in query_words:
            candidate_ids |= self.index.get(word, set())

        scored = []
        for chunk_id in candidate_ids:
            filename, text = self.chunks[chunk_id]
            scored.append((self.score_document(query, text), filename, text))
        scored.sort(key=lambda item: item[0], reverse=True)

        if not scored:
            return self._result([], 0.0, "no chunk shares a word with the query")

        # The integer part of a score is the number of distinct matching words.
        best_matches = int(scored[0][0])
        confidence = best_matches / len(query_words)
        needed = min(MIN_SCORE, len(query_words))

        # Guardrail: refuse when the best snippet matches too few query words.
        if best_matches < needed:
            return self._result([], confidence,
                                f"best snippet matched {best_matches} word(s), "
                                f"need {needed}")

        snippets = [(fn, text) for score, fn, text in scored
                    if int(score) >= needed][:top_k]
        return self._result(snippets, confidence, "answered from retrieved snippets")

    def _result(self, snippets, confidence, reason):
        label = confidence_label(confidence) if snippets else "none"
        return {"snippets": snippets, "confidence": round(confidence, 2),
                "label": label, "reason": reason}

    def retrieve(self, query, top_k=3):
        """
        Return up to top_k (filename, snippet) tuples, best first.
        Returns [] when the guardrail decides there is not enough evidence.
        """
        return self.retrieve_with_confidence(query, top_k=top_k)["snippets"]

    # -----------------------------------------------------------
    # Answering Modes
    # -----------------------------------------------------------

    def answer_retrieval_only(self, query, top_k=3):
        """
        Retrieval only mode.
        Returns raw snippets and filenames with no LLM involved, prefixed
        with a confidence line. Refuses when evidence is weak.
        """
        result = self.retrieve_with_confidence(query, top_k=top_k)
        logger.info("mode=retrieval query=%r confidence=%.2f files=%s decision=%s (%s)",
                    query, result["confidence"],
                    [fn for fn, _ in result["snippets"]],
                    "answer" if result["snippets"] else "refuse", result["reason"])

        if not result["snippets"]:
            return REFUSAL

        formatted = [f"(confidence: {result['confidence']:.2f}, {result['label']})\n"]
        for filename, text in result["snippets"]:
            formatted.append(f"[{filename}]\n{text}\n")

        return "\n---\n".join(formatted)

    def answer_rag(self, query, top_k=3):
        """
        RAG mode.
        Uses retrieval to select snippets, then asks Gemini to generate an
        answer using only those snippets. If retrieval has too little
        evidence, the model is never called.
        """
        if self.llm_client is None:
            raise RuntimeError(
                "RAG mode requires an LLM client. Provide a GeminiClient instance."
            )

        result = self.retrieve_with_confidence(query, top_k=top_k)
        logger.info("mode=rag query=%r confidence=%.2f files=%s decision=%s (%s)",
                    query, result["confidence"],
                    [fn for fn, _ in result["snippets"]],
                    "generate" if result["snippets"] else "refuse", result["reason"])

        if not result["snippets"]:
            return REFUSAL

        try:
            return self.llm_client.answer_from_snippets(query, result["snippets"])
        except Exception as exc:  # network/API problems must not crash the app
            logger.error("LLM call failed: %s: %s", type(exc).__name__, exc)
            return f"The language model was unavailable ({type(exc).__name__})."

    # -----------------------------------------------------------
    # Bonus Helper: concatenated docs for naive generation mode
    # -----------------------------------------------------------

    def full_corpus_text(self):
        """
        Returns all documents concatenated into a single string.
        This is used for naive 'generation only' baselines.
        """
        return "\n\n".join(text for _, text in self.documents)
