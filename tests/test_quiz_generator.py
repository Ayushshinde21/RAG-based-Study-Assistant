import json
import unittest
from unittest.mock import patch

from langchain_core.documents import Document
from features.quiz_generator import build_quiz_prompt, generate_quiz, rebalance_answer_positions


class TestQuizPrompt(unittest.TestCase):
    def test_prompt_builds_json_example_without_formatting_error(self):
        prompt = build_quiz_prompt("A binary tree has nodes and edges.", 5)

        self.assertIn('Generate exactly 5 multiple-choice questions', prompt)
        self.assertIn('"questions": [', prompt)
        self.assertIn('"A": "First option"', prompt)
        self.assertIn('"D": "Fourth option"', prompt)
        self.assertIn("A binary tree has nodes and edges.", prompt)

    def test_prompt_example_is_valid_json(self):
        prompt = build_quiz_prompt("Lecture content", 3)
        start = prompt.index('{\n  "questions"')
        end = prompt.index('\n\nUse only information supported', start)
        example = json.loads(prompt[start:end])

        self.assertIn("questions", example)
        self.assertEqual(set(example["questions"][0]["options"]), {"A", "B", "C", "D"})


    def test_generate_quiz_builds_prompt_and_parses_questions(self):
        response = {
            "questions": [
                {
                    "question": "What does a binary tree node contain?",
                    "options": {
                        "A": "Data and links to child nodes",
                        "B": "Only a database table",
                        "C": "Only a sorting function",
                        "D": "A network address",
                    },
                    "answer": "A",
                    "explanation": "A node stores data and may reference its children.",
                }
            ]
        }

        class FakeLLM:
            def __init__(self):
                self.prompt = ""

            def invoke(self, prompt):
                self.prompt = prompt
                return json.dumps(response)

        fake_llm = FakeLLM()
        with patch("features.quiz_generator.get_llm", return_value=fake_llm):
            questions = generate_quiz(
                [Document(page_content="A binary tree node stores data and child links.")],
                num_questions=1,
            )

        self.assertEqual(len(questions), 1)
        correct_label = questions[0]["answer"]
        self.assertEqual(questions[0]["options"][correct_label], "Data and links to child nodes")
        self.assertIn('"questions": [', fake_llm.prompt)

    def test_quiz_samples_across_full_lecture_instead_of_only_opening_chunks(self):
        response = {
            "questions": [{
                "question": "Which marker appears in the selected lecture context?",
                "options": {"A": "Beginning", "B": "Middle", "C": "End", "D": "None"},
                "answer": "A",
                "explanation": "The context is sampled across the lecture.",
            }]
        }
        captured = {}

        def fake_invoke(_llm, prompt, **kwargs):
            captured["prompt"] = prompt
            return json.dumps(response)

        docs = [Document(
            page_content=f"QUIZ_CHUNK_{index:02d}: lecture content for topic {index}",
            metadata={"source_type": "lecture_transcript"},
        ) for index in range(60)]

        with patch("features.quiz_generator.get_llm", return_value=object()), \
             patch("features.quiz_generator.invoke_with_retry", side_effect=fake_invoke):
            questions = generate_quiz(docs, num_questions=1)

        self.assertEqual(len(questions), 1)
        correct_label = questions[0]["answer"]
        self.assertEqual(questions[0]["options"][correct_label], "Beginning")
        prompt = captured["prompt"]
        self.assertIn("QUIZ_CHUNK_00", prompt)
        self.assertIn("QUIZ_CHUNK_59", prompt)
        self.assertNotIn("QUIZ_CHUNK_01:", prompt)

    def test_answer_positions_are_balanced_without_changing_correct_answers(self):
        questions = []
        for index in range(7):
            questions.append({
                "question": f"Question {index}",
                "options": {"A": "right", "B": "wrong 1", "C": "wrong 2", "D": "wrong 3"},
                "answer": "A",
                "explanation": "Lecture support",
            })

        result = rebalance_answer_positions(questions, rng=__import__("random").Random(11))
        positions = [question["answer"] for question in result]
        self.assertEqual(max(positions.count(label) for label in "ABCD") - min(positions.count(label) for label in "ABCD"), 1)
        for question in result:
            self.assertEqual(question["options"][question["answer"]], "right")
            self.assertEqual(set(question["options"]), set("ABCD"))


if __name__ == "__main__":
    unittest.main()
