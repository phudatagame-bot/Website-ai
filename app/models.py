from pydantic import BaseModel, Field, model_validator
from typing import Literal

ProviderName = Literal["openai", "claude", "gemini"]
Mode = Literal["fusion", "smart", "fast", "compare"]


class Attachment(BaseModel):
    name: str = Field(max_length=160)
    content: str = Field(max_length=60000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    provider: ProviderName | Literal["auto"] = "auto"
    model: str | None = Field(default=None, max_length=120)
    conversation_id: str | None = Field(default=None, max_length=80)
    skill_ids: list[str] = Field(default_factory=list, max_length=8)
    auto_skills: bool = True
    mode: Mode = "fusion"
    compare: bool = False  # legacy flag, same as mode="compare"
    compare_providers: list[ProviderName] = Field(default_factory=list, max_length=3)
    attachments: list[Attachment] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _legacy_compare(self):
        if self.compare:
            self.mode = "compare"
        return self


class ProviderSettings(BaseModel):
    provider: ProviderName
    api_key: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=120)
    clear: bool = False
