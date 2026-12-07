from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Status = Literal["COMPLIANT", "NON_COMPLIANT", "CATEGORY_MISSING_REQUIRED",
                 "NOT_APPLICABLE", "REVIEW_REQUIRED"]

class Fact(BaseModel):
    fact_type: Literal["drug", "procedure", "lab"]
    fact_name: str
    fact_value: str = ""
    fact_unit: str = ""
    assertion: Literal["present", "negated", "planned", "historical", "uncertain"] = "present"
    frequency_per_day: float | None = Field(default=None, gt=0)
    evidence: str = ""

class Predicate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_name: str
    operator: Literal["lt", "le", "eq", "ge", "gt"]
    value: float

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
    source_id: str | None = None
    source_locator: str | None = None
    guideline_version: str | None = None

class CheckResult(BaseModel):
    drug: str
    dosage: str
    condition: str = ""
    status: Status
    explanation: str = ""
    matched_facts: list[str] = Field(default_factory=list)

class AnalysisResponse(BaseModel):
    analysis_id: str
    diagnosis: str
    quality_score: float | None = Field(ge=0, le=100)
    results: list[CheckResult]
    extracted_facts: list[Fact]
    warnings: list[str] = Field(default_factory=list)
    rules_version: str
    requires_review: bool
