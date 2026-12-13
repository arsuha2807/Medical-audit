from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal[
    "COMPLIANT", "NON_COMPLIANT", "CATEGORY_MISSING_REQUIRED", "NOT_APPLICABLE", "REVIEW_REQUIRED"
]
TreatmentScope = Literal["discharge", "inpatient_treatment"]
ClinicalScope = Literal["discharge", "inpatient_treatment", "inpatient_exam"]


class Span(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = ""


class Box(BaseModel):
    page: int = Field(ge=1)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(ge=0, le=1)
    h: float = Field(ge=0, le=1)


class Fact(BaseModel):
    fact_type: Literal["drug", "procedure", "lab"]
    fact_name: str
    fact_value: str = ""
    fact_unit: str = ""
    assertion: Literal["present", "negated", "planned", "historical", "uncertain"] = "present"
    frequency_per_day: float | None = Field(default=None, gt=0)
    dose_basis: Literal["daily"] | None = None
    evidence: str = ""
    fact_id: str | None = None
    spans: list[Span] = Field(default_factory=list)
    boxes: list[Box] = Field(default_factory=list)
    methods: list[Literal["dictionary", "rubert", "gliner"]] = Field(default_factory=list)
    model_review: bool = False
    cancelled: bool = False
    resumed: bool = False
    treatment_date: str | None = None
    scope: ClinicalScope | None = None
    route: Literal["oral", "intravenous", "subcutaneous", "sublingual"] | None = None


class Predicate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_name: str
    operator: Literal["lt", "le", "eq", "ge", "gt"]
    value: float
    unit: str | None = None


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drug: str = Field(min_length=1)
    dosage: str
    category: str = Field(min_length=1)
    required: bool
    condition: str = ""
    contraindication: str = ""
    recommendation_class: str = ""
    source_text: str = ""
    alternatives: list[str] = Field(default_factory=list)
    applies_when: Predicate | None = None
    contraindicated_when: Predicate | None = None
    review_applicability: bool = False
    rule_id: str | None = None
    source_id: str | None = None
    source_locator: str | None = None
    guideline_version: str | None = None
    source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    origin: Literal["manual", "automatic"] = "manual"
    compiler_version: str | None = None
    source_section: str = ""
    source_section_id: str = ""
    preparation_note: str = ""
    dose_candidates: list[str] = Field(default_factory=list)
    route: Literal["oral", "intravenous", "subcutaneous", "sublingual"] | None = None
    source_attributes: dict | None = None
    scope: TreatmentScope | None = None


class CheckResult(BaseModel):
    drug: str
    dosage: str
    condition: str = ""
    status: Status
    explanation: str = ""
    matched_facts: list[str] = Field(default_factory=list)
    matched_fact_ids: list[str] = Field(default_factory=list)
    target_fact_ids: list[str] = Field(default_factory=list)
    actual_values: list[str] = Field(default_factory=list)
    treatment_history: list[str] = Field(default_factory=list)
    treatment_state: Literal["cancelled", "resumed"] | None = None
    reference_code: str | None = None
    table_comparisons: list[str] = Field(default_factory=list)
    table_title: str | None = None
    rule_id: str | None = None
    source_text: str = ""
    source_id: str | None = None
    source_locator: str | None = None
    guideline_version: str | None = None
    source_sha256: str | None = None
    source_section: str = ""
    source_section_id: str = ""
    dose_status: Literal["COMPLIANT", "NON_COMPLIANT", "REVIEW_REQUIRED"] | None = None
    dose_reference: bool | None = None
    dose_note: str | None = None
    guideline_match: Literal["RECOMMENDED", "MENTIONED", "NOT_FOUND"] | None = None
    comparison_issue: Literal["DRUG_NOT_FOUND", "SOURCE_DOSE_MISSING", "SOURCE_DOSE_UNRESOLVED"] | None = None
    allergy_conflict: bool = False
    scope: ClinicalScope | None = None
    episode_pages: list[int] = Field(default_factory=list)


class AllergyConflict(BaseModel):
    allergen: str
    allergy_text: str
    allergy_pages: list[int] = Field(default_factory=list)
    medication: str
    medication_pages: list[int] = Field(default_factory=list)
    scope: TreatmentScope | None = None
    kind: Literal["confirmed_match", "possible_match", "drug_class"]


class AnalysisResponse(BaseModel):
    analysis_id: str
    diagnosis: str | None
    diagnosis_name: str | None = None
    quality_score: float | None = Field(ge=0, le=100)
    results: list[CheckResult]
    extracted_facts: list[Fact]
    warnings: list[str] = Field(default_factory=list)
    allergy_conflicts: list[AllergyConflict] = Field(default_factory=list)
    rules_version: str | None
    requires_review: bool
    document_sha256: str | None = None
    page_count: int | None = Field(default=None, ge=0)
    diagnosis_source: Literal["user", "pdf"] | None = None
    extraction_mode: Literal["rubert_gliner", "hybrid", "dictionary"] | None = None
