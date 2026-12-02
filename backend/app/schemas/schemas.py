from __future__ import annotations
from datetime import datetime
import re
from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^\S+@\S+\.\S+$")


ROLES = [
    "Civil Engineer",
    "Infrastructure Inspector",
    "Maintenance Engineer",
    "Infrastructure Manager",
    "Administrator",
]

ASSET_TYPES = [
    "Buildings",
    "Bridges",
    "Roads",
    "Tunnels",
    "Dams",
    "Concrete structures",
    "Retaining walls",
    "Industrial structures",
]

SEVERITIES = [
    "No Visible Damage",
    "Minor Damage",
    "Moderate Damage",
    "Severe Damage",
    "Critical / Requires Urgent Engineering Review",
]

PRIORITIES = [
    "Routine Monitoring",
    "Low Priority",
    "Medium Priority",
    "High Priority",
    "Urgent Engineering Review",
]


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    role: Optional[str] = None

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        if not EMAIL_RE.match(v.strip()):
            raise ValueError("Enter a valid email address.")
        return v.strip().lower()


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str
    password: str = Field(min_length=6)
    role: str = "Infrastructure Inspector"
    department: str = ""

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        if not EMAIL_RE.match(v.strip()):
            raise ValueError("Enter a valid email address.")
        return v.strip().lower()

    @field_validator("role")
    @classmethod
    def check_role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError(f"Invalid role. Must be one of: {', '.join(ROLES)}")
        return v


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    department: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=6)
    new_password: str = Field(min_length=6)


class UserRoleUpdateRequest(BaseModel):
    role: str
    is_active: Optional[bool] = None

    @field_validator("role")
    @classmethod
    def check_role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError(f"Invalid role. Must be one of: {', '.join(ROLES)}")
        return v


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    department: str = ""
    is_active: bool = True

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class AssetCreate(BaseModel):
    id: Optional[str] = None
    name: str = Field(min_length=1, max_length=180)
    type: str
    location: str = Field(min_length=1, max_length=255)
    lat: Optional[float] = None
    lng: Optional[float] = None
    year: int = Field(ge=1800, le=2100)
    material: str = Field(min_length=1, max_length=120)
    department: str = Field(min_length=1, max_length=120)
    frequency: str = "6 months"
    history: list[str] = Field(default_factory=list)

    @field_validator("type")
    @classmethod
    def check_type(cls, v: str) -> str:
        if v not in ASSET_TYPES:
            raise ValueError(f"Invalid infrastructure type: {v}")
        return v

    @field_validator("lat")
    @classmethod
    def check_lat(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-90.0 <= v <= 90.0):
            raise ValueError("Latitude must be between -90 and 90.")
        return v

    @field_validator("lng")
    @classmethod
    def check_lng(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-180.0 <= v <= 180.0):
            raise ValueError("Longitude must be between -180 and 180.")
        return v


class AssetUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[str] = None
    location: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    year: Optional[int] = Field(default=None, ge=1800, le=2100)
    material: Optional[str] = None
    department: Optional[str] = None
    frequency: Optional[str] = None
    history: Optional[list[str]] = None

    @field_validator("lat")
    @classmethod
    def check_lat(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-90.0 <= v <= 90.0):
            raise ValueError("Latitude must be between -90 and 90.")
        return v

    @field_validator("lng")
    @classmethod
    def check_lng(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-180.0 <= v <= 180.0):
            raise ValueError("Longitude must be between -180 and 180.")
        return v


class AssetOut(BaseModel):
    id: str
    name: str
    type: str
    location: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    year: int
    material: str
    department: str
    frequency: str
    history: list[str] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class InspectionCreate(BaseModel):
    assetId: str
    date: str
    inspector: str
    status: str = "Assigned"
    notes: str = ""
    px_per_mm: Optional[float] = Field(default=None, gt=0)


class InspectionReviewRequest(BaseModel):
    review_status: str
    notes: str = ""
    override_severity: Optional[str] = None
    override_priority: Optional[str] = None


class MaintenanceTaskCreate(BaseModel):
    assetId: str
    inspectionId: Optional[str] = None
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    priority: str = "Medium Priority"
    status: str = "Open"
    assignee: str = "Unassigned"
    due: str
    followUp: Optional[str] = None
    review: bool = False


class MaintenanceTaskUpdate(BaseModel):
    title: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    assignee: Optional[str] = None
    due: Optional[str] = None
    followUp: Optional[str] = None
    review: Optional[bool] = None


class WorkOrderCreate(BaseModel):
    task_id: str
    scope_of_work: str
    assigned_team: str = "Field Repair Crew"
    estimated_cost: Optional[float] = None
    scheduled_start: Optional[str] = None
    notes: str = ""


class WorkOrderUpdate(BaseModel):
    status: Optional[str] = None
    assigned_team: Optional[str] = None
    notes: Optional[str] = None


class ModelRegisterRequest(BaseModel):
    name: str
    version: str
    task_type: str
    framework: str = "PyTorch"
    architecture: str
    dataset_name: str = ""
    dataset_version: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    weights_path: Optional[str] = None
    notes: str = ""
