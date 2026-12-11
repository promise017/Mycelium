from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    AwareDatetime,
    EmailStr,
    field_validator
)


class ResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# Organisation

class OrganisationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)


class OrganisationUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=150)


class OrganisationResponse(ResponseSchema):
    org_id: str
    name: str
    created_at: AwareDatetime


# Admin

class AdminCreate(BaseModel):
    label: str | None = Field(default=None, max_length=100)


class AdminResponse(ResponseSchema):
    admin_id: str
    label: str | None
    org_id: str
    organisation_name: str
    created_at: AwareDatetime
    last_seen: AwareDatetime | None


# Device

class DeviceUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=150)


class DeviceResponse(ResponseSchema):
    device_id: str
    label: str | None
    org_id: str
    created_at: AwareDatetime
    last_seen: AwareDatetime | None


class EnrollmentCodeCreate(BaseModel):
    expires_in_hours: int = Field(default=24, ge=1, le=168)
    max_uses: int = Field(default=1, ge=1, le=100)


class EnrollmentCodeResponse(ResponseSchema):
    code: str
    org_id: str
    created_at: AwareDatetime
    created_by: str | None
    expires_at: AwareDatetime
    max_uses: int | None
    used: int
    revoked_at: AwareDatetime | None\

# Device Enrollment

class DeviceEnrollRequest(BaseModel):

    label: str | None = Field(
        default=None,
        max_length=150
    )

    monitoring_acknowledged: bool


class DeviceEnrollResponse(BaseModel):

    device_id: str
    device_token: str
    employee_id: str
    employee_name: str
    org_id: str
    organisation_name: str
    label: str | None = None

class AdminRegister(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    organisation_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)

    @field_validator("name", "organisation_name", mode="before")
    @classmethod
    def clean_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class AdminLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class AdminRegisterResponse(BaseModel):
    admin_id: str
    name: str
    email: EmailStr
    org_id: str
    organisation_name: str
    created_at: AwareDatetime

class AdminLoginResponse(BaseModel):
    admin_id: str
    org_id: str
    name: str | None
    email: EmailStr
    access_token: str
    token_type: str = "bearer"

class EmployeeRegister(BaseModel):
    name: str = Field(
        min_length=2,
        max_length=100
    )

    email: EmailStr

    password: str = Field(
        min_length=12,
        max_length=128
    )

    code: str = Field(
        min_length=1,
        max_length=200
    )

    @field_validator("name", "code", mode="before")
    @classmethod
    def clean_input(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class EmployeeRegisterResponse(BaseModel):
    employee_id: str
    name: str
    email: EmailStr
    org_id: str
    organisation_name: str
    created_at: AwareDatetime


class EmployeeLogin(BaseModel):
    email: EmailStr

    password: str = Field(
        min_length=1,
        max_length=128
    )

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class EmployeeLoginResponse(BaseModel):
    employee_id: str
    name: str
    email: EmailStr
    org_id: str
    organisation_name: str
    access_token: str
    token_type: str = "bearer"


class EmployeeResponse(ResponseSchema):
    employee_id: str
    org_id: str
    name: str
    email: str | None
    role: str | None = None
    created_at: AwareDatetime
    last_seen: AwareDatetime | None


class EmployeeRoleUpdate(BaseModel):
    role: str | None = Field(max_length=80)


class DeviceResponse(ResponseSchema):
    device_id: str
    label: str | None
    org_id: str
    created_at: AwareDatetime
    last_seen: AwareDatetime | None
    employee_id: str | None
    revoked_at: AwareDatetime | None


class EmployeeMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=500)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank")
        return value


# App Categories

class AppCategoryCreate(BaseModel):
    app_name: str = Field(min_length=1, max_length=200)
    category: str = Field(pattern="^(productive|neutral|distracting)$")


class AppCategoryUpdate(BaseModel):
    category: str = Field(pattern="^(productive|neutral|distracting)$")


class AppCategoryResponse(ResponseSchema):
    org_id: str
    app_name: str
    category: str
    updated_at: AwareDatetime
    updated_by: str | None


