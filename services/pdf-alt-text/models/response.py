from pydantic import BaseModel
from typing import Optional, Any, Dict


class SuccessResponse(BaseModel):
    success: bool = True
    message: str
    data: Optional[Any] = None


class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    detail: Optional[str] = None


class AltTextEntry(BaseModel):
    image_name: str
    short_alt_text: str
    long_alt_text: str
    chapter: str
    review_notes: Optional[str] = None


class ProcessingResult(BaseModel):
    job_id: str
    images_processed: int
    excel_filename: Optional[str] = None
    json_filename: Optional[str] = None
    alt_texts: Optional[Dict[str, Any]] = None
