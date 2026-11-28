"""Pydantic schemas for Treewalk API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SexType = Literal["M", "F", "X", "U"]
AppRoleType = Literal["default", "viewer", "editor", "admin", "super_admin"]


class AuthMeResponse(BaseModel):
    email: str
    display_name: str
    roles: list[str]
    app_role: str
    primary_role: str
    is_founder: bool
    can_view: bool
    can_edit: bool
    can_admin: bool
    can_manage_users: bool
    auth_mode: str


class UserRoleUpdate(BaseModel):
    app_role: AppRoleType


class UserPreassignCreate(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    app_role: AppRoleType = "editor"
    display_name: str = Field(default="", max_length=200)


class SnapshotCreate(BaseModel):
    label: str = Field(default="", max_length=200)


class EventCreate(BaseModel):
    event_type: str = Field(..., min_length=1, max_length=64)
    date_raw: str = Field(default="", max_length=128)
    place: str = Field(default="", max_length=512)
    description: str = Field(default="", max_length=2000)
    value: str = Field(default="", max_length=512)
    cause: str = Field(default="", max_length=512)


class EventUpdate(BaseModel):
    event_type: str | None = Field(default=None, min_length=1, max_length=64)
    date_raw: str | None = Field(default=None, max_length=128)
    place: str | None = Field(default=None, max_length=512)
    description: str | None = Field(default=None, max_length=2000)
    value: str | None = Field(default=None, max_length=512)
    cause: str | None = Field(default=None, max_length=512)


class AlternateNameCreate(BaseModel):
    name_type: str = Field(default="aka", max_length=64)
    given_name: str = Field(default="", max_length=200)
    surname: str = Field(default="", max_length=200)
    full_name: str = Field(default="", max_length=400)


class NoteCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=10000)
    is_private: bool = False


class PersonLinkCreate(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    title: str = Field(default="", max_length=200)
    link_type: str = Field(default="Web Home", max_length=64)


class PersonCreate(BaseModel):
    given_name: str = Field(default="", max_length=200)
    middle_name: str = Field(default="", max_length=200)
    surname: str = Field(default="", max_length=200)
    name_prefix: str = Field(default="", max_length=64)
    name_suffix: str = Field(default="", max_length=64)
    sex: SexType = "U"
    is_living: bool = False
    is_private: bool = False
    is_root: bool = False
    familysearch_id: str = Field(default="", max_length=64)
    bio: str = Field(default="", max_length=10000)
    birth_date: str | None = Field(default=None, max_length=128)
    birth_place: str | None = Field(default=None, max_length=512)
    death_date: str | None = Field(default=None, max_length=128)
    death_place: str | None = Field(default=None, max_length=512)


class PersonUpdate(BaseModel):
    given_name: str | None = Field(default=None, max_length=200)
    middle_name: str | None = Field(default=None, max_length=200)
    surname: str | None = Field(default=None, max_length=200)
    name_prefix: str | None = Field(default=None, max_length=64)
    name_suffix: str | None = Field(default=None, max_length=64)
    sex: SexType | None = None
    is_living: bool | None = None
    is_private: bool | None = None
    is_root: bool | None = None
    familysearch_id: str | None = Field(default=None, max_length=64)
    bio: str | None = Field(default=None, max_length=10000)


class FamilyCreate(BaseModel):
    partner1_id: str | None = None
    partner2_id: str | None = None
    relationship_type: str = Field(default="married", max_length=64)
    notes: str = Field(default="", max_length=5000)
    child_ids: list[str] = Field(default_factory=list)
    marriage_date: str | None = Field(default=None, max_length=128)
    marriage_place: str | None = Field(default=None, max_length=512)


class FamilyUpdate(BaseModel):
    partner1_id: str | None = None
    partner2_id: str | None = None
    relationship_type: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=5000)


class AddChildRequest(BaseModel):
    child_id: str
    relationship: str = Field(default="biological", max_length=64)
    birth_order: int = 0


class QuickRelationRequest(BaseModel):
    """Create or link a relative (parent, spouse, child) directly to an existing person."""

    relation: Literal["parent", "spouse", "child"]
    existing_person_id: str | None = None
    new_person: PersonCreate | None = None
    family_id: str | None = None


class LabelCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    color: str = Field(default="#4f46e5", max_length=32)


class TreeSettingsUpdate(BaseModel):
    tree_name: str = Field(..., min_length=1, max_length=200)
    root_person_id: str | None = None
