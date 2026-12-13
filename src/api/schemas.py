from typing import Literal, Optional
from pydantic import BaseModel

Lang = Literal["ky", "ru", "en", "de"]
SourceLang = Literal["ky", "ru", "en", "de", "auto"]


class TranslateTextRequest(BaseModel):
    text: str
    source_lang: SourceLang = "auto"             # "auto" = определить язык автоматически
    target_langs: Optional[list[Lang]] = None   # None = все остальные языки


class DetectRequest(BaseModel):
    text: str
