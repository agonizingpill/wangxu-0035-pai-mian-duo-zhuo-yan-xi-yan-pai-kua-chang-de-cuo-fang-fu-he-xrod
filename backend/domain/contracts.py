"""Typed seat, roster and room inspection inputs."""
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Key = Annotated[str, Field(min_length=2, max_length=48, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]+$")]


class CardStatus(StrEnum):
    EXPECTED = "expected"
    MISSING = "missing_from_floor"
    WRONG_HALL = "wrong_hall"
    WRONG_SEAT = "wrong_seat"
    UNASSIGNED = "unassigned"
    STORED = "stored"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GuestPlace(Input):
    guest_code: Key
    placard_text: str = Field(min_length=4, max_length=240)
    hall: Key
    seat: Key


class EditionInput(Input):
    previous_edition: int = Field(ge=0)
    source_ref: Key
    places: list[GuestPlace] = Field(min_length=2, max_length=120)


class PlacardInput(Input):
    code: Key
    guest_code: Key


class SightingInput(Input):
    witness_ref: Key
    observed_hall: Key | None = None
    observed_seat: Key | None = None

    @model_validator(mode="after")
    def location_complete(self):
        if (self.observed_hall is None) != (self.observed_seat is None):
            raise ValueError("Sightings require both hall and seat, or both empty for storage")
        return self


class SweepInput(Input):
    edition: int = Field(gt=0)
    sheet_ref: Key


class OpenInput(Input):
    edition: int = Field(gt=0)
    release_ref: Key
