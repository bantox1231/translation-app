from typing import Literal, Optional
from pydantic import BaseModel

Lang = Literal["ky", "ru", "en", "de"]


class TranslateTextRequest(BaseModel):
    text: str
    source_lang: Lang
    target_langs: Optional[list[Lang]] = None   # None = все остальные языки
