
# Validates the data sent through API requests
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# user registers an account
class RegisterInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


# user sign in
class LoginInput(BaseModel):
    email: EmailStr
    password: str


# user info returned by the API
class UserOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr


# login token returned after authentication
class TokenOutput(BaseModel):
    access_token: str
    token_type: str = "bearer"


# Crime record fields sent to the frontend.
class CrimeOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    date_reported: datetime | None
    date_occurred: datetime | None
    incident_number: str | None
    offense: str
    nibrs_code: str | None
    nibrs_group_name: str | None
    location_category: str | None
    was_offense_completed: str | None
    lmpd_beat: str | None
    city: str | None
    zip_code: str | None
    offense_detail: str | None
    block_address: str | None
    lmpd_division: str | None
    latitude: float | None
    longitude: float | None
    coordinate_source: str | None


# Validates a saved location sent from React
class LocationInput(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=1, gt=0, le=25)


# saved location
class LocationOutput(LocationInput):
    model_config = ConfigDict(from_attributes=True)
    id: int


# saved-location alert
class AlertOutput(BaseModel):
    id: int
    saved_location_id: int
    location_label: str
    crime_id: int
    offense: str
    block_address: str | None
    date_reported: datetime | None
    created_at: datetime
    read_at: datetime | None
