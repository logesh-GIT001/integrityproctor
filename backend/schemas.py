import json
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Any
from datetime import datetime

# Admin
class LoginRequest(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)

class PasswordConfirm(BaseModel):
    password: str = Field(max_length=500)

class AnswerGrade(BaseModel):
    is_correct: bool

# Candidate
class CandidateCreate(BaseModel):
    name: str
    email: str
    overall_time_limit: Optional[int] = 1200
    domain: Optional[str] = "General"

class CandidateResponse(BaseModel):
    id: int
    sec_id: Optional[str] = None
    name: str
    email: str
    status: str
    trust_score: float
    technical_score: float
    ai_summary: Optional[str] = None
    overall_time_limit: Optional[int] = None
    domain: Optional[str] = "General"
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class CandidatePublic(BaseModel):
    """What the exam pages may see. Scores and the email address stay private."""
    id: int
    sec_id: Optional[str] = None
    name: str
    status: str
    domain: Optional[str] = "General"

    class Config:
        from_attributes = True

# Question
class QuestionCreate(BaseModel):
    type: str  # mcq, coding
    title: str
    description: str
    difficulty: str = "medium"
    points: int = 10
    choices: Optional[List[str]] = None
    sample_code: Optional[str] = None
    test_cases: Optional[List[dict]] = None
    correct_answer: Optional[str] = None
    time_limit: Optional[int] = None
    domain: Optional[str] = "General"

class QuestionResponse(BaseModel):
    id: int
    type: str
    title: str
    description: str
    difficulty: str
    points: int
    choices: Optional[List[str]] = None
    sample_code: Optional[str] = None
    time_limit: Optional[int] = None
    domain: Optional[str] = "General"
    # We omit test_cases and correct_answer in standard response to prevent cheating

    class Config:
        from_attributes = True

    @field_validator("choices", mode="before")
    @classmethod
    def decode_choices_json(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return []
        return v

# CandidateAnswer
class AnswerSubmit(BaseModel):
    question_id: int
    mcq_answer: Optional[str] = None
    coding_submission: Optional[str] = None

class AnswerResponse(BaseModel):
    id: int
    candidate_id: int
    question_id: int
    mcq_answer: Optional[str] = None
    coding_submission: Optional[str] = None
    is_correct: Optional[bool] = None
    points_earned: int
    graded_at: datetime
    question: Optional[QuestionResponse] = None

    class Config:
        from_attributes = True

# IntegrityEvent
class IntegrityEventCreate(BaseModel):
    event_type: str = Field(max_length=40)
    timestamp: Optional[datetime] = None
    confidence: float = Field(default=1.0, ge=0, le=1)
    details: Optional[str] = Field(default=None, max_length=1000)
    evidence_snapshot: Optional[str] = Field(default=None, max_length=3_000_000)

class IntegrityEventResponse(BaseModel):
    id: int
    candidate_id: int
    event_type: str
    timestamp: datetime
    confidence: float
    evidence_snapshot_path: Optional[str] = None
    details: Optional[str] = None

    class Config:
        from_attributes = True

# Full Report
class CandidateReport(BaseModel):
    candidate: CandidateResponse
    answers: List[AnswerResponse]
    events: List[IntegrityEventResponse]
