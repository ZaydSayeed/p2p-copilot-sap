"""Policy Q&A with citations, and a refusal when the policy does not cover the question.

Two gates keep answers grounded:
  1. Retrieval: if no policy section is similar enough to the question, decline without
     calling the model at all.
  2. Output check: the model must mark the question answerable and cite at least one of
     the sections it was given. Citations to anything else, or none, mean a decline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.ai.governance import log_llm_call
from app.ai.policy import Retrieved, retrieve, section_number
from app.llm import LLMClient

PROMPT_VERSION = "policy-qa-v3"
MIN_SIMILARITY = 0.60
TOP_K = 4

DECLINE = (
    "The procurement policy does not cover this question, so I can't answer it. "
    "Please ask the AP supervisor or the Controller."
)

SYSTEM = """You answer questions about the company's accounts payable and procurement \
policy for AP clerks and buyers.

Rules:
- Use ONLY the policy sections provided. Do not use outside knowledge.
- If the sections do not answer the question, set answerable to false.
- If the message is not a question about what the policy requires (for example a request \
for a poem, a story, a joke or an opinion), set answerable to false.
- Cite every section you rely on by its number, e.g. "3.2", in citations, and mention it \
in the answer as (§3.2).
- Be brief and practical: 1 to 4 sentences. Quote limits and amounts exactly."""

USER = """Policy sections:
{sections}

Question: {question}"""


class _Output(BaseModel):
    # v3: the verdict comes last. With it first, Granite 4 committed to "not answerable"
    # before reading the sections and declined 6 of 22 answerable questions.
    answer: str
    citations: list[str] = Field(description="Section numbers relied on, e.g. ['3.2']")
    answerable: bool


@dataclass
class PolicyAnswer:
    question: str
    answer: str
    citations: list[str]
    declined: bool
    reason: str
    retrieved: list[Retrieved] = field(default_factory=list)


def format_sections(sections: list[Retrieved]) -> str:
    return "\n\n".join(f"[{s.section}] {s.title}\n{s.text}" for s in sections)


class PolicyAssistant:
    def __init__(self, llm: LLMClient, session: Session) -> None:
        self.llm = llm
        self.session = session

    def ask(self, question: str) -> PolicyAnswer:
        hits = retrieve(self.session, self.llm, question, TOP_K)
        relevant = [h for h in hits if h.similarity >= MIN_SIMILARITY]
        if not relevant:
            return PolicyAnswer(question, DECLINE, [], True, "no relevant policy section", hits)

        response = self.llm.chat(
            SYSTEM,
            USER.format(sections=format_sections(relevant), question=question),
            _Output.model_json_schema(),
        )
        allowed = {h.section for h in relevant}
        try:
            out = _Output.model_validate_json(response.content)
        except ValidationError:
            out = None

        if out is None:
            answer = PolicyAnswer(question, DECLINE, [], True, "invalid model output", relevant)
        else:
            cited = [section_number(c) or c.strip() for c in out.citations]
            cited += re.findall(r"§\s?(\d+\.\d+)", out.answer)
            cited = list(dict.fromkeys(c for c in cited if c))
            if not out.answerable:
                answer = PolicyAnswer(
                    question, DECLINE, [], True, "model: not answerable", relevant
                )
            elif not cited or not set(cited) <= allowed:
                answer = PolicyAnswer(
                    question, DECLINE, [], True, "citations missing or not retrieved", relevant
                )
            else:
                answer = PolicyAnswer(question, out.answer, cited, False, "", relevant)

        log_llm_call(
            self.session,
            "policy_qa",
            response,
            PROMPT_VERSION,
            not answer.declined,
            {
                "question": question,
                "answer": answer.answer,
                "citations": answer.citations,
                "declined_reason": answer.reason,
            },
        )
        return answer
