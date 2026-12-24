"""Structured, document-grounded study materials and simple progress calculations."""
from datetime import timedelta
import os
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from google.genai import types

from citation_verification import parse_citations, verify_citations


class StudyRequest(BaseModel):
    mode: Literal["flashcards", "mock_exam", "paper_analysis"]
    topic: str = Field(min_length=1, max_length=300)
    document_ids: list[int] | None = None
    language: Literal["English", "Hindi"] = "English"


class StudyItem(BaseModel):
    question: str
    answer: str
    explanation: str
    options: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)


class StudySet(BaseModel):
    items: list[StudyItem] = Field(min_length=1, max_length=10)


class QuizSubmission(BaseModel):
    quiz_id: str
    responses: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def valid_id(self):
        from uuid import UUID
        UUID(self.quiz_id)
        return self


def score_responses(responses, items):
    if len(responses) != len(items) or any(choice not in item["options"] for choice, item in zip(responses, items)):
        raise ValueError("Select one valid option for every question")
    return sum(choice == item["answer"] for choice, item in zip(responses, items))


def progress_item(topic, correct, total, last_attempt):
    accuracy = correct / total if total else 0
    interval = 1 if accuracy < 0.7 else 7
    return {"topic": topic, "correct": correct, "total": total,
            "accuracy": round(accuracy, 3), "weak": accuracy < 0.7,
            "last_attempt": last_attempt.isoformat(),
            "review_due": (last_attempt + timedelta(days=interval)).isoformat()}


def generate_study_set(client, models, request, sources):
    instructions = {
        "flashcards": "Create 5 flashcards, each with a question and a concise answer. Leave options empty.",
        "mock_exam": "Create 5 multiple-choice questions, each with exactly four distinct options and an answer copied exactly from one option.",
        "paper_analysis": "Analyze the retrieved past-paper text. Create up to 5 observations as question and answer pairs about topics, question types or marks actually visible. Do not invent patterns or frequency. Leave options empty.",
    }
    context = "\n\n".join(f"[{s['filename']}, p. {s['page']}, doc {s['document_id']}]\n{s['content']}" for s in sources)
    source_labels = {f"[{s['filename']}, p. {s['page']}, doc {s['document_id']}]" for s in sources}
    prompt = (f"{instructions[request.mode]} Use only the excerpts below. "
              f"Focus on: {request.topic}. Write in {request.language}. "
              "For every item, give an explanation and a citations array containing the exact "
              "bracketed source labels supporting it. Do not invent unsupported facts. "
              "If the excerpts are insufficient, return fewer items rather than inventing.\n\n"
              f"Excerpts:\n{context}")
    errors = []
    for model in dict.fromkeys(models):
        try:
            response = client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json",
                                                   response_schema=StudySet, temperature=0.2,
                                                   max_output_tokens=4096 if os.getenv("DEMO_MODE", "false").lower() == "true" else None),
            )
            result = StudySet.model_validate_json(response.text)
            if request.mode == "mock_exam":
                for item in result.items:
                    if len(item.options) != 4 or len(set(item.options)) != 4 or item.answer not in item.options:
                        raise ValueError("Invalid multiple-choice options or answer")
            items = []
            for item in result.items:
                data = item.model_dump()
                data["citations"] = [f"[{c.strip()}]" if not c.strip().startswith("[")
                                     and f"[{c.strip()}]" in source_labels else c
                                     for c in item.citations]
                data["citation_provenance"] = verify_citations(" ".join(data["citations"]), sources)
                data["unrecognized_citations"] = [c for c in data["citations"] if not parse_citations(c)]
                if data["unrecognized_citations"]:
                    data["citation_provenance"]["status"] = "review"
                items.append(data)
            return {"mode": request.mode, "topic": request.topic, "model": model,
                    "items": items, "sources": sources}
        except Exception as exc:
            errors.append(f"{model}: {exc}")
    raise RuntimeError("Study material generation failed: " + "; ".join(errors))
