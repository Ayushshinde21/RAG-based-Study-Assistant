import hashlib
import json
import math
import os
import random
import re
from collections import Counter

from core.llm import (
    TokenBudgetError,
    get_groq_llm,
    invoke_with_retry,
    prompt_fits_token_budget,
    response_text,
)
from features.summarizer import select_context_docs
from langchain_core.documents import Document

# One question is written per passage, so the passages are what decide how much
# of the lecture the quiz covers. A few spare passages let the model skip dull
# ones (greetings, housekeeping) without leaving the quiz short.
MIN_PASSAGES = 6
SPARE_PASSAGES = 2
PASSAGE_CHAR_LIMITS = (1_000, 750, 550, 400)
LETTERS = ("A", "B", "C", "D")

_TIMESTAMP_TAG = re.compile(r"\[\d{1,3}(?::\d{2}){1,2}\]")
_WORD = re.compile(r"[\w\u0900-\u097f]+")
_HOUSEKEEPING = re.compile(
    r"\b(?:subscribe|like (?:and|&) share|hit the bell|bell icon|thanks for watching|"
    r"welcome back to|welcome to (?:my|our|the) channel|link in the description|comment below)\b",
    re.IGNORECASE,
)
# Questions must stand alone: the student never sees the lecture passages.
_QUESTION_BANNED = re.compile(
    r"\baccording to (?:the )?(?:passage|lecture|lecturer|transcript|speaker|video|text|"
    r"instructor|teacher|excerpt)\b"
    r"|\b(?:in|from) (?:the|this) (?:passage|transcript|video|excerpt|lecture)\b"
    r"|\bthe (?:speaker|lecturer|instructor|teacher) (?:says|said|mentions|mentioned|"
    r"states|stated|explains|explained)\b",
    re.IGNORECASE,
)
_OPTION_BANNED = re.compile(
    r"\b(?:all|none|neither) of (?:the )?(?:above|these|them)\b"
    r"|\bboth (?:[a-d]|options?) and (?:[a-d])\b"
    r"|\ball (?:the )?options\b",
    re.IGNORECASE,
)
_OPTION_LETTER_MENTION = re.compile(
    r"\b(?:option|choice|answer)\s*\(?[A-D]\)?\b|\(\s*[A-D]\s*\)", re.IGNORECASE
)


def get_llm(*, response_mime_type: str | None = None):
    return get_groq_llm(response_mime_type=response_mime_type, task="quiz")


# ── Prompts ───────────────────────────────────────────────────────────────────

def build_quiz_prompt(
    lecture_text: str,
    num_questions: int,
    avoid_questions: list[str] | None = None,
) -> str:
    """Build the quiz-generation prompt without interpolating JSON braces."""
    example = {
        "questions": [
            {
                "passage": 1,
                "question": "What is the main concept?",
                "topic": "A concise syllabus topic",
                "options": {
                    "A": "First option",
                    "B": "Second option",
                    "C": "Third option",
                    "D": "Fourth option",
                },
                "answer": "A",
                "evidence": "A short sentence copied word-for-word from passage 1.",
                "explanation": "Explanation based on the lecture.",
            }
        ]
    }
    example_json = json.dumps(example, ensure_ascii=False, indent=2)

    avoid = ""
    if avoid_questions:
        listed = "\n".join(f"- {question}" for question in avoid_questions[:12])
        avoid = f"\nThese questions already exist. Do not repeat or rephrase them:\n{listed}\n"

    return f"""You are an expert university examiner writing a fair, useful multiple-choice quiz.
Generate exactly {num_questions} multiple-choice questions from the lecture content below, which is split into numbered passages ([P1], [P2], ...).

COVERAGE
- Write one question per passage, in passage order, so the quiz covers the lecture from beginning to end. Each question must test a different idea.
- Skip passages that are only greetings, housekeeping, advertising or small talk. If there are fewer usable passages than questions, you may ask more than one question about a passage, but test different facts.

QUESTION QUALITY
- Every question must make sense on its own: the student will not see the passages. Never write "according to the passage/lecturer/video/transcript" or "the speaker says".
- Test understanding of the concept (what, why, how, when to use it, how it differs from something else) rather than trivia such as names, dates or timestamps.
- Mix the levels: about 40% recall of a definition or fact, 40% understanding or explanation, and 20% application to a small scenario.
- Each question needs a concise topic label (2-6 words) naming the specific syllabus concept tested. Similar concepts must use consistent topic labels.

OPTIONS
- Exactly 4 options (A, B, C, D) and exactly one correct answer. Spread the correct answers across A, B, C and D instead of favouring one letter.
- Wrong options must be plausible: use common misconceptions or related concepts from the lecture, and keep all options similar in length and style.
- Never use "all of the above", "none of the above" or "both A and B".

GROUNDING
- Use only information supported by the passages. Do not add outside facts.
- "passage" is the number of the passage the question comes from.
- "evidence" is a short quote (at most 25 words) copied exactly from that passage that proves the correct answer.
- "explanation" is 1-2 sentences saying why the answer is correct, and why the most tempting wrong option is wrong. Do not mention option letters in it.

Return ONLY a valid JSON object, with no explanation outside the JSON and no Markdown fences.
The object must contain a top-level "questions" array, as shown in this example:
{example_json}

Use only information supported by the lecture content. Make the wrong options plausible and do not repeat questions.
{avoid}
--- LECTURE CONTENT ---
{lecture_text}

--- JSON OUTPUT ---"""


def build_verification_prompt(passages_text: str, questions_json: str) -> str:
    """Ask the model to answer each question from its passage, without seeing the key."""
    example_json = json.dumps({"answers": {"1": "B", "2": "X"}})
    return f"""You are checking a multiple-choice quiz against its source passages.
For each question, use ONLY its passage (if the passage is null, use whichever passage applies) and decide which single option that passage supports.
Answer "X" if no option, or more than one option, is clearly supported.

Return ONLY a valid JSON object that maps each question id to one letter, with no explanation and no Markdown fences, as shown here:
{example_json}

--- PASSAGES ---
{passages_text}

--- QUESTIONS ---
{questions_json}

--- JSON OUTPUT ---"""


# ── Passage selection ─────────────────────────────────────────────────────────

def _is_junk_passage(text: str) -> bool:
    stripped = (text or "").strip()
    if len(stripped) < 30:
        return True
    return len(stripped) < 400 and bool(_HOUSEKEEPING.search(stripped))


def _select_passage_docs(docs: list[Document], count: int) -> list[Document]:
    """Pick ``count`` chunks spread over the whole lecture, avoiding junk chunks."""
    usable = [doc for doc in docs if (doc.page_content or "").strip()]
    if not usable:
        raise ValueError("The lecture contains no readable text to build a quiz from")

    chosen = select_context_docs(usable, max_chunks=max(1, count))
    position = {id(doc): index for index, doc in enumerate(usable)}
    taken = {id(doc) for doc in chosen}
    result: list[Document] = []
    for doc in chosen:
        if not _is_junk_passage(doc.page_content):
            result.append(doc)
            continue
        replacement = None
        for offset in range(1, 4):
            for index in (position[id(doc)] + offset, position[id(doc)] - offset):
                if 0 <= index < len(usable):
                    candidate = usable[index]
                    if id(candidate) not in taken and not _is_junk_passage(candidate.page_content):
                        replacement = candidate
                        break
            if replacement is not None:
                break
        if replacement is not None:
            taken.add(id(replacement))
            result.append(replacement)
    if not result:
        result = chosen
    result.sort(key=lambda doc: position[id(doc)])
    return result


def _clip(text: str, limit: int) -> str:
    text = _TIMESTAMP_TAG.sub(" ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if boundary > limit * 0.6:
        cut = cut[: boundary + 1]
    return cut.strip()


def _passages_block(passages: dict[int, str], ids: list[int] | None = None) -> str:
    return "\n\n".join(f"[P{number}] {passages[number]}" for number in (ids or sorted(passages)))


def _fit_prompt(
    selected_docs: list[Document],
    count: int,
    avoid_questions: list[str] | None,
) -> tuple[str, dict[int, str], int]:
    """Return a prompt that fits the token budget, shrinking passages if needed."""
    # Each question is roughly 150 tokens of JSON; the small base covers the wrapper.
    output_tokens = min(3_000, 350 + count * 170)
    current = list(selected_docs)
    while current:
        for limit in PASSAGE_CHAR_LIMITS:
            clipped = [_clip(doc.page_content, limit) for doc in current]
            passages = {
                number: text
                for number, text in enumerate((t for t in clipped if t), start=1)
            }
            if not passages:
                continue
            prompt = build_quiz_prompt(_passages_block(passages), count, avoid_questions)
            if prompt_fits_token_budget(prompt, output_tokens):
                return prompt, passages, output_tokens
        if len(current) <= 1:
            break
        current = select_context_docs(current, max_chunks=max(1, min(len(current) - 1, len(current) * 3 // 4)))
    raise TokenBudgetError(
        "The quiz request cannot fit the configured Groq token budget, even with "
        "one representative lecture chunk. Reduce the number of questions or "
        "increase the safety budget only when your provider quota allows it."
    )


# ── Parsing and validation ────────────────────────────────────────────────────

def _words(text: str) -> list[str]:
    return _WORD.findall((text or "").lower())


def _load_json(raw: str):
    raw = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start : end + 1])
        raise


def _salvage_questions(raw: str) -> list:
    """Recover the complete question objects from a response that was cut off.

    When the output-token cap truncates the JSON, everything before the cut is still
    valid, so only the unfinished last question is lost instead of the whole quiz.
    """
    marker = re.search(r'"questions"\s*:\s*\[', raw)
    if not marker:
        return []
    decoder = json.JSONDecoder()
    position, items = marker.end(), []
    while position < len(raw):
        while position < len(raw) and raw[position] in " \t\r\n,":
            position += 1
        try:
            item, position = decoder.raw_decode(raw, position)
        except json.JSONDecodeError:
            break
        items.append(item)
    return items


def _evidence_supported(evidence: str, passage_text: str) -> bool | None:
    """True if the quote is in the passage, False if not, None if too short to judge."""
    quote = _words(evidence)
    if len(quote) < 3:
        return None
    passage_words = _words(passage_text)
    if f" {' '.join(quote)} " in f" {' '.join(passage_words)} ":
        return True
    known = set(passage_words)
    coverage = sum(1 for word in quote if word in known) / len(quote)
    return len(quote) >= 5 and coverage >= 0.9


_QUESTION_FILLER = frozenset(
    """
    a an the and or of to in on at by for with from as is are was were be it its this that
    these those what which who whom when where why how does do did can could should would
    will not no s
    """.split()
)


def _too_similar(first: str, second: str) -> bool:
    """True for near-identical wording. Shared function words must not count, or two
    different questions about the same topic would look like duplicates."""
    a = {word for word in _words(first) if word not in _QUESTION_FILLER}
    b = {word for word in _words(second) if word not in _QUESTION_FILLER}
    if len(a) < 3 or len(b) < 3:
        return a == b
    return len(a & b) / len(a | b) >= 0.75


def _clean_candidate(item) -> tuple[dict | None, str]:
    """Validate one model-produced question. Returns (question, "") or (None, reason)."""
    if not isinstance(item, dict):
        return None, "not an object"

    question = item.get("question")
    if not isinstance(question, str) or len(question.strip()) < 12:
        return None, "missing question text"
    question = question.strip()
    if _QUESTION_BANNED.search(question):
        return None, "refers to the source instead of standing alone"

    options = item.get("options")
    if isinstance(options, (list, tuple)) and len(options) == 4:
        options = dict(zip(LETTERS, options))
    if not isinstance(options, dict):
        return None, "options are not an object"
    options = {str(key).strip().upper(): value for key, value in options.items()}
    if set(options) != set(LETTERS):
        return None, "options are not A, B, C and D"
    if any(not isinstance(value, str) or not value.strip() for value in options.values()):
        return None, "empty option"
    options = {key: options[key].strip() for key in LETTERS}
    if len({" ".join(_words(value)) for value in options.values()}) != 4:
        return None, "duplicate options"
    if any(_OPTION_BANNED.search(value) for value in options.values()):
        return None, "uses an all/none-of-the-above option"

    answer = item.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        return None, "missing answer"
    letter_match = re.fullmatch(
        r"(?:(?:option|answer|choice)\s*[:\-]?\s*)?\(?([A-Da-d])\)?[.):]?", answer.strip(), re.IGNORECASE
    )
    if letter_match:
        letter = letter_match.group(1).upper()
    else:
        # Some models return the option text instead of its letter.
        matches = [key for key, value in options.items() if value.lower() == answer.strip().lower()]
        if len(matches) != 1:
            return None, "answer is not A, B, C or D"
        letter = matches[0]

    explanation = item.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        return None, "missing explanation"

    topic = item.get("topic")
    passage_match = re.search(r"\d+", str(item.get("passage", "")))
    evidence = item.get("evidence")
    return {
        "question": question,
        "topic": str(topic).strip()[:100] if isinstance(topic, str) and topic.strip() else "",
        "options": options,
        "answer": letter,
        "explanation": explanation.strip(),
        "_passage": int(passage_match.group()) if passage_match else None,
        "_evidence": evidence.strip() if isinstance(evidence, str) and evidence.strip() else None,
    }, ""


def _filter_candidates(
    items: list,
    passages: dict[int, str],
    existing_questions: list[str],
) -> list[dict]:
    accepted: list[dict] = []
    rejected: Counter = Counter()
    everything = " ".join(passages.values())
    seen = list(existing_questions)

    for item in items:
        candidate, reason = _clean_candidate(item)
        if candidate is None:
            rejected[reason] += 1
            continue
        if candidate["_evidence"]:
            source = passages.get(candidate["_passage"], everything)
            # A quote that is not in the source means the question is not grounded.
            if _evidence_supported(candidate["_evidence"], source) is False:
                rejected["evidence not found in the lecture"] += 1
                continue
        if any(_too_similar(candidate["question"], earlier) for earlier in seen):
            rejected["duplicate question"] += 1
            continue
        seen.append(candidate["question"])
        accepted.append(candidate)

    if rejected:
        print(f"Quiz validation dropped {sum(rejected.values())} question(s): {dict(rejected)}")
    return accepted


# ── Answer verification ───────────────────────────────────────────────────────

def _verification_enabled() -> bool:
    return os.getenv("QUIZ_VERIFY_ANSWERS", "1").strip().lower() not in {"0", "false", "no", "off"}


def _request_json(prompt: str, output_tokens: int):
    llm = get_llm(response_mime_type="application/json")
    response = invoke_with_retry(llm, prompt, max_output_tokens=output_tokens)
    return response_text(response)


def _verify_answers(candidates: list[dict], passages: dict[int, str]) -> list[dict]:
    """Drop questions whose answer key a second, blind pass cannot reproduce.

    Best effort: if the check cannot run or returns nonsense, every question is kept.
    """
    if not candidates or not _verification_enabled():
        return candidates

    referenced = {candidate["_passage"] for candidate in candidates}
    if None in referenced or not referenced <= set(passages):
        passage_ids = sorted(passages)
    else:
        passage_ids = sorted(referenced)
    payload = {
        "questions": [
            {
                "id": index,
                "passage": candidate["_passage"] if candidate["_passage"] in passages else None,
                "question": candidate["question"],
                "options": candidate["options"],
            }
            for index, candidate in enumerate(candidates, start=1)
        ]
    }
    prompt = build_verification_prompt(
        _passages_block(passages, passage_ids),
        json.dumps(payload, ensure_ascii=False, indent=2),
    )
    output_tokens = 300 + 20 * len(candidates)
    try:
        if not prompt_fits_token_budget(prompt, output_tokens):
            print("Quiz answer check skipped: request does not fit the token budget")
            return candidates
        result = _load_json(_request_json(prompt, output_tokens))
        answers = result.get("answers") if isinstance(result, dict) else None
        if isinstance(answers, list):
            answers = {str(row.get("id")): row.get("answer") for row in answers if isinstance(row, dict)}
        if not isinstance(answers, dict):
            print("Quiz answer check skipped: unusable response")
            return candidates
    except Exception as exc:  # the check improves quality but must never lose the quiz
        print(f"Quiz answer check skipped: {exc}")
        return candidates

    kept, dropped = [], 0
    for index, candidate in enumerate(candidates, start=1):
        verdict = str(answers.get(str(index), "")).strip().upper()[:1]
        if verdict in LETTERS and verdict != candidate["answer"]:
            dropped += 1
            continue
        kept.append(candidate)

    # A verifier that disagrees with most of the quiz is more likely wrong than the quiz.
    if len(candidates) >= 3 and dropped / len(candidates) > 0.6:
        print("Quiz answer check ignored: it disagreed with most questions")
        return candidates
    if dropped:
        print(f"Quiz answer check dropped {dropped} question(s) whose key could not be reproduced")
    return kept


# ── Generation ────────────────────────────────────────────────────────────────

def _generate_round(
    selected_docs: list[Document],
    count: int,
    existing_questions: list[str],
    on_progress=None,
) -> list[dict]:
    prompt, passages, output_tokens = _fit_prompt(selected_docs, count, existing_questions)
    if on_progress:
        on_progress("Generating quiz questions from the lecture", 45)
    raw = _request_json(prompt, output_tokens)
    if not raw:
        print("⚠️ Quiz generator returned an empty response")
        return []

    try:
        payload = _load_json(raw)
        items = payload.get("questions") if isinstance(payload, dict) else payload
    except json.JSONDecodeError as exc:
        items = _salvage_questions(raw)
        print(f"Quiz response was not valid JSON ({exc}); salvaged {len(items)} complete question(s)")
        if not items:
            print(f"Raw response: {raw[:200]}")
            return []
    if not isinstance(items, list):
        print("Quiz response does not contain a questions array")
        return []

    candidates = _filter_candidates(items, passages, existing_questions)
    if on_progress and candidates:
        on_progress("Checking the answers against the lecture", 70)
    return _verify_answers(candidates, passages)


def _balance_answer_letters(questions: list[dict]) -> None:
    """Even out the position of correct answers; models over-use A and B."""
    total = len(questions)
    if total < 4:
        return
    limit = math.ceil(total / 4) + 1
    seed_text = "|".join(question["question"] for question in questions)
    rng = random.Random(int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:12], 16))

    for _ in range(total * 2):
        counts = Counter(question["answer"] for question in questions)
        over = [letter for letter in LETTERS if counts[letter] > limit]
        if not over:
            return
        letter = max(over, key=lambda candidate: (counts[candidate], candidate))
        target = min(LETTERS, key=lambda candidate: (counts[candidate], candidate))
        movable = [
            question for question in questions
            if question["answer"] == letter
            and not _OPTION_LETTER_MENTION.search(question["explanation"])
        ]
        if not movable:
            return
        question = rng.choice(movable)
        options = question["options"]
        options[letter], options[target] = options[target], options[letter]
        question["answer"] = target


def generate_quiz(
    docs: list[Document],
    num_questions: int = 5,
    max_chunks: int = 15,
    *,
    on_progress=None,
) -> list[dict]:
    if not docs:
        raise ValueError("No documents to generate quiz from")

    # Questions come from passages spread over the entire lecture, one passage per
    # question, so a long lecture is not quizzed on its first few minutes only.
    max_chunks = max(1, int(max_chunks))
    passage_count = min(max_chunks, max(num_questions + SPARE_PASSAGES, MIN_PASSAGES))
    selected = _select_passage_docs(docs, passage_count)

    accepted = _generate_round(selected, num_questions, [], on_progress)

    # The model often returns a few questions that fail validation. Ask once for
    # only the missing ones, from passages that were not used yet, instead of
    # throwing the whole quiz away.
    if len(accepted) < num_questions:
        missing = num_questions - len(accepted)
        used = {id(doc) for doc in selected}
        unused = [doc for doc in docs if id(doc) not in used]
        try:
            extra_docs = _select_passage_docs(
                unused or docs, min(max_chunks, max(missing + SPARE_PASSAGES, 4))
            )
            accepted.extend(_generate_round(
                extra_docs, missing, [question["question"] for question in accepted], on_progress,
            ))
        except Exception as exc:  # keep the questions we already have
            print(f"Quiz top-up skipped: {exc}")

    accepted = accepted[:num_questions]
    minimum = max(1, math.ceil(num_questions / 2))
    if len(accepted) < minimum:
        print(f"Quiz generation produced only {len(accepted)} valid question(s) of {num_questions}")
        return []

    _balance_answer_letters(accepted)
    if on_progress:
        on_progress("Validating generated quiz questions", 90)
    questions = [
        {key: question[key] for key in ("question", "options", "answer", "explanation", "topic")}
        for question in accepted
    ]
    print(f"Quiz generated! {len(questions)} questions")
    return questions


def display_quiz(questions: list[dict]):
    """
    Print quiz in a readable format.
    """
    print("\n" + "=" * 50)
    print("📝 AUTO-GENERATED QUIZ")
    print("=" * 50)

    for i, q in enumerate(questions):
        print(f"\nQ{i+1}. {q['question']}")
        for key, val in q['options'].items():
            print(f"   {key}. {val}")
        print(f"   ✅ Answer: {q['answer']}")
        print(f"   💡 {q['explanation']}")