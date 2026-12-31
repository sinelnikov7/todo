from typing import Optional
from pydantic import BaseModel, Field, validator


class UserSchema(BaseModel):

    id: Optional[int] = Field()
    name: str
    surname: str
    email: str
    password: str

    @validator("password")
    def password_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Введите пароль сотрудника")
        return value


class UserProfile(BaseModel):

    id: int
    email: str
    name: str
    surname: str
    is_admin: bool


class LoginShema(BaseModel):

    email: str
    password: str
