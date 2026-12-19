import json
import random

from core.llm import (
    TokenBudgetError,
    get_groq_llm,
    invoke_with_retry,
    prompt_fits_token_budget,
    response_text,
)
from features.summarizer import build_context_text
from langchain_core.documents import Document


def get_llm(*, response_mime_type: str | None = None):
    return get_groq_llm(response_mime_type=response_mime_type, task="quiz")


def build_quiz_prompt(lecture_text: str, num_questions: int) -> str:
    """Build the quiz-generation prompt without interpolating JSON braces."""
    example = {
        "questions": [
            {
                "question": "What is the main concept?",
                "topic": "A concise syllabus topic",
                "options": {
                    "A": "First option",
                    "B": "Second option",
                    "C": "Third option",
                    "D": "Fourth option",
                },
                "answer": "A",
                "explanation": "Explanation based on the lecture.",
                "difficulty": "easy",
                "question_type": "recall",
            }
        ]
    }
    example_json = json.dumps(example, ensure_ascii=False, indent=2)

    return f"""You are an AI study assistant.
Generate exactly {num_questions} multiple-choice questions from the lecture content below.
Each question must have 4 options (A, B, C, D), exactly one correct answer, and a concise topic label (2-6 words) identifying the specific syllabus concept tested. Similar concepts must use consistent topic labels.

QUESTION QUALITY
- Vary cognitive demand: include recall/understanding questions, conceptual questions, and application or analysis questions when the lecture supports them. Aim for roughly 30% easy, 50% moderate, and 20% challenging questions; adapt naturally for very short quizzes.
- Include a `difficulty` field (`easy`, `moderate`, or `challenging`) and a `question_type` field (`recall`, `conceptual`, `application`, or `analysis`).
- Make distractors plausible but clearly incorrect according to the supplied lecture. Do not make the correct option consistently longer or more detailed than the distractors.
- Explain why the answer is correct using only the lecture. Do not make explanations broader or more absolute than the source supports. Do not turn figurative statements about effort-related discomfort into advice to ignore injury, illness, or physical warning signs.
- Do not rely on outside facts or assume a mechanism the lecture does not explain.

Return ONLY a valid JSON object, with no explanation outside the JSON and no Markdown fences.
The object must contain a top-level "questions" array, as shown in this example:
{example_json}

Use only information supported by the lecture content. Make the wrong options plausible and do not repeat questions.

--- LECTURE CONTENT ---
{lecture_text}

--- JSON OUTPUT ---"""


def rebalance_answer_positions(questions: list[dict], *, rng=None) -> list[dict]:
    """Shuffle options and distribute correct-answer positions across A-D.

    The question text, correct option value, distractor values and explanation
    remain unchanged. The output remains compatible with the existing quiz API.
    """
    if not questions:
        return questions

    randomizer = rng or random.SystemRandom()
    labels = ["A", "B", "C", "D"]
    target_positions = [labels[index % len(labels)] for index in range(len(questions))]
    randomizer.shuffle(target_positions)

    for question, target in zip(questions, target_positions):
        options = question.get("options") or {}
        correct_label = question.get("answer")
        correct_value = options.get(correct_label)
        distractors = [options[label] for label in labels if label != correct_label and label in options]
        randomizer.shuffle(distractors)

        if correct_value is None or len(distractors) != 3:
            # Validation catches malformed records; never silently corrupt one.
            continue

        reordered = {}
        distractor_iter = iter(distractors)
        for label in labels:
            reordered[label] = correct_value if label == target else next(distractor_iter)
        question["options"] = reordered
        question["answer"] = target

    return questions


def generate_quiz(
    docs: list[Document],
    num_questions: int = 5,
    max_chunks: int = 15,
    *,
    on_progress=None,
) -> list[dict]:
    if not docs:
        raise ValueError("No documents to generate quiz from")

    output_tokens = min(2_000, 300 + num_questions * 160)
    # Select across the entire lecture, not just its opening chunks. If the
    # resulting complete request is too large, lower the sample count while
    # keeping the selection distributed from beginning to end.
    max_chunks = max(1, int(max_chunks))
    prompt = ""
    for sample_count in range(min(max_chunks, len(docs)), 0, -1):
        candidate = build_context_text(docs, max_chunks=sample_count, max_chars=6_000)
        candidate_prompt = build_quiz_prompt(candidate, num_questions)
        if candidate and prompt_fits_token_budget(candidate_prompt, output_tokens):
            prompt = candidate_prompt
            break
    if not prompt:
        raise TokenBudgetError(
            "The quiz request cannot fit the configured Groq token budget, even with "
            "one representative lecture chunk. Reduce the number of questions or "
            "increase the safety budget only when your provider quota allows it."
        )

    llm = get_llm(response_mime_type="application/json")
    if on_progress:
        on_progress("Generating quiz questions from the lecture", 45)
    response = invoke_with_retry(
        llm,
        prompt,
        max_output_tokens=output_tokens,
    )
    raw = response_text(response)
    if not raw:
        print("⚠️ Quiz generator returned an empty response")
        return []
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        payload = json.loads(raw)
        if isinstance(payload, dict):
            questions = payload.get("questions")
        elif isinstance(payload, list):
            # Accept older model responses that returned the questions array directly.
            questions = payload
        else:
            questions = None

        if not isinstance(questions, list):
            raise ValueError("Response does not contain a questions array")

        if len(questions) != num_questions:
            raise ValueError(
                f"Expected {num_questions} questions, received {len(questions)}"
            )

        required_keys = {"question", "options", "answer", "explanation"}

        for question in questions:
            if not isinstance(question, dict) or not required_keys.issubset(question):
                raise ValueError("A quiz question is missing required fields")

            if not isinstance(question["question"], str) or not question["question"].strip():
                raise ValueError("Question text must be a non-empty string")

            if not isinstance(question["options"], dict):
                raise ValueError("Question options must be a JSON object")

            if set(question["options"]) != {"A", "B", "C", "D"}:
                raise ValueError("Each question must have options A, B, C and D")

            if any(
                not isinstance(option, str) or not option.strip()
                for option in question["options"].values()
            ):
                raise ValueError("Each answer option must be a non-empty string")

            if question["answer"] not in {"A", "B", "C", "D"}:
                raise ValueError("Question answer must be A, B, C or D")

            # Optional metadata keeps cached/older quiz payloads compatible.
            topic = question.get("topic")
            question["topic"] = str(topic).strip()[:100] if isinstance(topic, str) and topic.strip() else ""
            difficulty = str(question.get("difficulty", "moderate")).strip().lower()
            question["difficulty"] = difficulty if difficulty in {"easy", "moderate", "challenging"} else "moderate"
            question_type = str(question.get("question_type", "conceptual")).strip().lower()
            question["question_type"] = question_type if question_type in {"recall", "conceptual", "application", "analysis"} else "conceptual"
            explanation = question.get("explanation")
            if not isinstance(explanation, str) or not explanation.strip():
                raise ValueError("Every question must include a lecture-grounded explanation")
            question["explanation"] = explanation.strip()[:1200]

        questions = rebalance_answer_positions(questions)
        print(f"Quiz generated! {len(questions)} questions; correct positions balanced")
        if on_progress:
            on_progress("Validating generated quiz questions", 90)
        return questions

    except (json.JSONDecodeError, ValueError) as exc:
        print(f"Quiz response validation failed: {exc}")
        print(f"Raw response: {raw[:200]}")
        return []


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
