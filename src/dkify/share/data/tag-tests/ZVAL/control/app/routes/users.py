from pydantic import BaseModel


class NewUser(BaseModel):
    name: str


def create(body: dict) -> str:
    return NewUser.model_validate(body).name
