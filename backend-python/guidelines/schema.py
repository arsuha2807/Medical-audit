from pydantic import BaseModel, Field


class SourceDose(BaseModel):
    text: str
    low: float | None
    high: float | None
    numeric_ambiguous: bool = False
    compound_values: list[float] = Field(default_factory=list)
    alternative_values: list[float] = Field(default_factory=list)
    activity: str | None = None
    unit: str
    basis: str | None = None
    comparator: str = "range"
    phase: str | None = None
    frequency_low: float | None = None
    frequency_high: float | None = None
    interval_hours_low: float | None = None
    interval_hours_high: float | None = None
    frequency_text: str | None = None
    schedule_text: list[str] = Field(default_factory=list)
    condition: list[str] = Field(default_factory=list)
    duration: list[str] = Field(default_factory=list)
    route: str | None = None
    column_header: str = ""
    start: int
    end: int
    link_confirmed: bool = False
    link_method: str | None = None
    shared_with: list[str] = Field(default_factory=list)


class SourceAttributes(BaseModel):
    drug: str
    category: str
    dosage: list[SourceDose] = Field(default_factory=list)
    measurements: list[dict] = Field(default_factory=list)
    unassigned_dosage: list[SourceDose] = Field(default_factory=list)
    entity_type: str = "drug"
    name_evidence: list[str] = Field(default_factory=list)
    atc_codes: list[str] = Field(default_factory=list)
    dose_adjustments: list[dict] = Field(default_factory=list)
    condition: list[str] = Field(default_factory=list)
    contraindication: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    required: bool | None = None
    recommendation_class: str | None = None
    evidence_level: str | None = None
    european_class: str | None = None
    duration: list[str] = Field(default_factory=list)
    source_text: str
    context: list[str] = Field(default_factory=list)
    table_header: str = ""
    issues: list[str] = Field(default_factory=list)
