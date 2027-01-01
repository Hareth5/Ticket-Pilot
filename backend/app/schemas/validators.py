from typing import Annotated, Any, TypeVar, Union

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
)
from pydantic.json_schema import SkipJsonSchema


def reject_null(value: Any) -> Any:
    """Allow omission on partial updates, but reject an explicitly supplied null."""

    if value is None:
        raise ValueError("Field cannot be null")

    return value


def reject_blank(value: str) -> str:
    # Check a trimmed copy, but preserve meaningful spacing in the returned text.
    if not value.strip():
        raise ValueError("Field cannot be empty or contain only whitespace")

    return value


T = TypeVar("T")  # Let the same update helper wrap strings, UUIDs, enums, etc.
# Omitted update fields default to None, but explicitly supplied nulls are
# rejected. Hide the null branch from the API contract.
Omittable = Annotated[
    # SkipJsonSchema changes the docs; reject_null enforces the actual input rule.
    Union[T, SkipJsonSchema[None]], BeforeValidator(reject_null),
]
NonBlankStr = Annotated[str, Field(min_length=1), AfterValidator(reject_blank)]
Password = Annotated[SecretStr, Field(min_length=8, max_length=1024)]


class RequestModel(BaseModel):
    # Reject unexpected fields instead of silently discarding client mistakes.
    model_config = ConfigDict(extra="forbid")
