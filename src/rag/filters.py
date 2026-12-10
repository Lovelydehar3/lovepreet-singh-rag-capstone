"""Metadata filter extraction: deterministic rules first, 4B JSON fallback."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from src.config import Settings, get_settings
from src.prompts import build_filter_prompt
from src.rag.corpus import (
    allowed_categories,
    allowed_doc_ids,
    get_document,
    section_catalog,
)
from src.rag.text import normalize_heading
from src.schemas import FilterDecision, TokenUsage
from src.usage import usage_from_message


@dataclass
class FilterExtraction:
    decision: FilterDecision
    token_usage: TokenUsage


CATEGORY_RULES: dict[str, list[str]] = {
    "academic_policies": [
        "academic policy",
        "academic policies",
        "gpa",
        "grade",
        "grades",
        "grading",
        "grading scale",
        "attendance",
        "plagiarism",
        "cheating",
        "academic integrity",
        "academic standards",
        "satisfactory academic progress",
        "probation",
        "deans list",
    ],
    "examinations": [
        "entrance exam",
        "entrance examination",
        "entrance test",
        "exam registration",
        "exam day",
        "exam date",
        "exam dates",
        "exam content",
        "exam format",
        "exam score",
        "exam scores",
        "retake",
        "admit card",
    ],
    "academic_calendar": [
        "academic calendar",
        "final exam",
        "final exams",
        "final examination",
        "midterm",
        "holiday",
        "holidays",
        "census date",
        "semester start",
        "semester ends",
        "commencement",
        "graduation application",
        "deadline",
        "deadlines",
        "last day",
        "registration opens",
        "fall semester",
        "spring semester",
        "summer session",
        "summer sessions",
        "winter break",
        "spring break",
    ],
    "enrollment": [
        "register",
        "registration",
        "enroll",
        "enrollment",
        "add/drop",
        "add drop",
        "drop a course",
        "drop course",
        "withdraw from a course",
        "course withdrawal",
        "credit load",
        "full-time",
        "part-time",
        "waitlist",
        "prerequisite",
        "prerequisites",
    ],
    "fees": [
        "tuition",
        "fee",
        "fees",
        "cost",
        "costs",
        "housing cost",
        "meal plan",
        "room and board",
        "billing",
        "payment",
        "refund",
    ],
    "financial_aid": [
        "scholarship",
        "scholarships",
        "grant",
        "grants",
        "loan",
        "loans",
        "work-study",
        "work study",
        "financial aid",
        "fafsa",
        "aid deadline",
        "merit scholarship",
    ],
    "programs": [
        "program",
        "programs",
        "degree",
        "degrees",
        "major",
        "minor",
        "course catalog",
        "course listing",
        "course description",
        "computer science",
        "cs101",
        "cs115",
        "cs130",
        "cs205",
        "cs210",
        "cs235",
        "cs250",
        "cs271",
        "cs290",
        "cs310",
        "cs330",
        "cs355",
        "cs370",
        "cs395",
        "cs401",
        "credits",
    ],
    "international": [
        "international student",
        "international students",
        "visa",
        "i-20",
        "sevis",
        "cpt",
        "opt",
        "ssn",
        "social security number",
        "travel signature",
        "immigration",
    ],
    "campus_life": [
        "club",
        "clubs",
        "student organization",
        "organizations",
        "residence",
        "dorm",
        "dormitory",
        "housing",
        "dining",
        "meal",
        "athletics",
        "campus event",
        "campus events",
    ],
    "student_services": [
        "library",
        "counseling",
        "counselling",
        "health center",
        "wellness",
        "career",
        "technology support",
        "it help",
        "tutoring",
    ],
    "conduct": [
        "code of conduct",
        "harassment",
        "discrimination",
        "alcohol",
        "drug",
        "disciplinary",
        "student conduct",
        "appeal",
    ],
    "safety": [
        "campus safety",
        "emergency",
        "safe ride",
        "blue light",
        "security",
    ],
    "diversity": [
        "diversity",
        "inclusion",
        "odei",
        "bias incident",
        "equity",
    ],
    "contacts": [
        "contact",
        "contacts",
        "email",
        "phone",
        "office location",
        "registrar",
    ],
}

DOC_ALIASES: dict[str, list[str]] = {
    "student_handbook": ["student handbook", "handbook"],
    "academic_calendar": ["academic calendar", "university calendar"],
    "entrance_exam_guidelines": ["entrance exam", "entrance examination", "entrance test"],
    "enrollment_process": ["enrollment process", "enrollment procedures", "registration process"],
    "fee_structure": ["fee structure", "tuition fee", "tuition fees"],
    "financial_aid": ["financial aid guide", "financial aid"],
    "program_catalog": ["program catalog", "academic programs summary"],
    "cs_catalog": ["computer science catalog", "cs catalog"],
    "international_student_guide": ["international student guide", "international guide"],
}

SECTION_KEYWORDS: dict[str, list[str]] = {
    "Attendance Policy": ["attendance", "absent", "absence", "absences", "miss class"],
    "Grading System": ["grading system", "grading scale", "grade scale", "grade point"],
    "Academic Integrity Policy": ["academic integrity", "plagiarism", "cheating"],
    "Academic Standards": ["academic standards", "satisfactory academic progress", "gpa"],
    "Course Registration and Withdrawal": [
        "course registration",
        "withdraw from a course",
        "course withdrawal",
    ],
    "Which Programs Require Entrance Exams?": [
        "which programs require entrance exam",
        "programs require entrance",
    ],
    "Exam Day Guidelines": ["exam day", "exam rules", "exam guidelines"],
    "Exam Registration Process": ["exam registration", "register for the exam"],
    "Fall Semester 2024": ["fall 2024", "fall semester 2024"],
    "Spring Semester 2025": ["spring 2025", "spring semester 2025"],
    "Additional Key Academic Deadlines": [
        "graduation application",
        "withdrawal deadline",
        "transcript request",
    ],
    "1. Tuition": ["tuition"],
    "2. Mandatory Fees": ["mandatory fees", "student activity fee", "technology fee"],
    "3. Room (Housing)": ["room cost", "housing cost", "residence cost"],
    "4. Board (Meal Plans)": ["meal plan cost", "board cost"],
    "Course Selection Guidance": ["credit load", "full-time", "part-time"],
    "2. Scholarships": ["scholarship", "scholarships"],
    "6. Application Procedures": ["financial aid application", "aid application"],
}


def _hits(text: str, keywords: list[str]) -> int:
    score = 0
    for keyword in keywords:
        if re.search(rf"\b{re.escape(keyword)}\b", text, re.IGNORECASE):
            score += 1
    return score


class FilterExtractor:
    def __init__(self, settings: Settings | None = None, use_llm: bool = True) -> None:
        self.settings = settings or get_settings()
        self.use_llm = use_llm
        self.categories = allowed_categories(self.settings)
        self.docs = allowed_doc_ids(self.settings)
        self.sections = section_catalog(self.settings)

    def extract(self, question: str) -> FilterExtraction:
        decision = self._extract_rules(question)
        usage = TokenUsage()
        if self.use_llm and decision.is_empty:
            llm_decision, usage = self._extract_llm(question)
            if not llm_decision.is_empty:
                decision = llm_decision
            else:
                decision = FilterDecision(
                    method="none",
                    confidence=0.0,
                    rationale="No deterministic metadata match and the LLM returned no safe filter.",
                )
        return FilterExtraction(decision=decision, token_usage=usage)

    def _extract_rules(self, question: str) -> FilterDecision:
        text = question.strip()
        lower = text.casefold()

        doc_ids: list[str] = []
        for doc_id, aliases in DOC_ALIASES.items():
            if any(alias in lower for alias in aliases):
                doc_ids.append(doc_id)

        category_scores = {
            category: _hits(text, keywords)
            for category, keywords in CATEGORY_RULES.items()
        }
        ranked = sorted(
            ((score, category) for category, score in category_scores.items() if score > 0),
            reverse=True,
        )
        categories = [category for _, category in ranked[:2]]

        if doc_ids:
            for doc_id in doc_ids:
                doc_category = get_document(doc_id, self.settings)["category"]
                if doc_category not in categories:
                    categories = [doc_category, *categories][:2]

        sections: list[str] = []
        for section_leaf, keywords in SECTION_KEYWORDS.items():
            if _hits(text, keywords):
                # Keep only sections that exist in the indexed catalog.
                if any(
                    entry.section_leaf == section_leaf
                    and (not doc_ids or entry.doc_id in doc_ids)
                    for entry in self.sections
                ):
                    sections.append(section_leaf)

        # Section filtering is strict only when we also know the document.
        # Otherwise it becomes a soft re-ranking signal.
        strict_sections = bool(doc_ids and sections)

        if not doc_ids and not categories and not sections:
            return FilterDecision(method="none", confidence=0.0)

        confidence = 0.45
        if categories:
            confidence += min(0.25, 0.12 * len(categories))
        if doc_ids:
            confidence += 0.2
        if sections:
            confidence += 0.1
        confidence = min(0.95, confidence)

        rationale_parts = []
        if doc_ids:
            rationale_parts.append(f"document mention: {', '.join(doc_ids)}")
        if categories:
            rationale_parts.append(f"category keywords: {', '.join(categories)}")
        if sections:
            rationale_parts.append(f"section keywords: {', '.join(sections)}")

        return FilterDecision(
            categories=categories,
            doc_ids=doc_ids,
            sections=sections[:2],
            confidence=round(confidence, 2),
            method="rules",
            rationale="; ".join(rationale_parts),
            strict_sections=strict_sections,
        )

    def _extract_llm(self, question: str) -> tuple[FilterDecision, TokenUsage]:
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            from langchain_ollama import ChatOllama
        except ImportError:
            return FilterDecision(method="none", confidence=0.0), TokenUsage()

        section_names = sorted({entry.section_leaf for entry in self.sections})
        system, user = build_filter_prompt(
            question,
            categories=self.categories,
            doc_ids=self.docs,
            sections=section_names,
        )
        llm = ChatOllama(
            model=self.settings.ollama_model,
            base_url=self.settings.ollama_base_url,
            temperature=0.0,
            num_ctx=2048,
            num_predict=220,
            format="json",
        )
        try:
            response = llm.invoke(
                [SystemMessage(content=system), HumanMessage(content=user)]
            )
        except Exception:
            return FilterDecision(method="none", confidence=0.0), TokenUsage()

        usage = usage_from_message(response)
        content = response.content if isinstance(response.content, str) else str(response.content)
        content = re.sub(r"^```(?:json)?|```$", "", content.strip(), flags=re.IGNORECASE).strip()
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            return FilterDecision(method="none", confidence=0.0), usage
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            return FilterDecision(method="none", confidence=0.0), usage

        categories = [
            value
            for value in payload.get("categories", [])
            if isinstance(value, str) and value in self.categories
        ][:2]
        doc_ids = [
            value
            for value in payload.get("doc_ids", [])
            if isinstance(value, str) and value in self.docs
        ][:2]

        catalog_by_norm = {
            normalize_heading(entry.section_leaf): entry.section_leaf
            for entry in self.sections
        }
        sections = []
        for value in payload.get("sections", [])[:1]:
            if not isinstance(value, str):
                continue
            exact = catalog_by_norm.get(normalize_heading(value))
            if exact:
                sections.append(exact)

        strict = bool(doc_ids and sections)
        confidence = payload.get("confidence", 0.0)
        try:
            confidence = max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError):
            confidence = 0.0

        return (
            FilterDecision(
                categories=categories,
                doc_ids=doc_ids,
                sections=sections,
                confidence=confidence,
                method="llm",
                rationale=str(payload.get("rationale", ""))[:240],
                strict_sections=strict,
            ),
            usage,
        )
