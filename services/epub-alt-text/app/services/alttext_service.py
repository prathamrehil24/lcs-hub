"""
Alt text generation service.

Uses OpenAI Vision API to produce short + long alt text for EPUB images,
then runs a self-review pass to enforce the Mondadori Education guidelines.
"""
import asyncio
import base64
import json
import os
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional

from openai import AsyncOpenAI, OpenAI
from PIL import Image

from app.config import (
    ALT_TEXT_WORKERS,
    LONG_MAX,
    MODEL_NAME,
    OPENAI_API_KEY,
    REVIEW_MODEL_NAME,
    SHORT_MAX,
    SHORT_MIN,
    runtime_config,
)

# ---------------------------------------------------------------------------
# Language code → full name map
# ---------------------------------------------------------------------------
LANGUAGE_MAP: Dict[str, str] = {
    "en": "English", "fr": "French", "es": "Spanish", "de": "German",
    "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "ru": "Russian",
    "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "ar": "Arabic",
    "hi": "Hindi", "bn": "Bengali", "pa": "Punjabi", "te": "Telugu",
    "mr": "Marathi", "ta": "Tamil", "ur": "Urdu", "gu": "Gujarati",
    "kn": "Kannada", "ml": "Malayalam", "or": "Odia", "pl": "Polish",
    "uk": "Ukrainian", "ro": "Romanian", "el": "Greek", "cs": "Czech",
    "sv": "Swedish", "hu": "Hungarian", "fi": "Finnish", "no": "Norwegian",
    "da": "Danish", "tr": "Turkish", "he": "Hebrew", "id": "Indonesian",
    "ms": "Malay", "th": "Thai", "vi": "Vietnamese", "fa": "Persian",
    "sw": "Swahili", "af": "Afrikaans", "sq": "Albanian", "am": "Amharic",
    "hy": "Armenian", "az": "Azerbaijani", "eu": "Basque", "be": "Belarusian",
    "bs": "Bosnian", "bg": "Bulgarian", "ca": "Catalan", "hr": "Croatian",
    "et": "Estonian", "tl": "Filipino", "ka": "Georgian", "is": "Icelandic",
    "ga": "Irish", "lv": "Latvian", "lt": "Lithuanian", "mk": "Macedonian",
    "mt": "Maltese", "mn": "Mongolian", "ne": "Nepali", "sr": "Serbian",
    "sk": "Slovak", "sl": "Slovenian", "so": "Somali", "zu": "Zulu",
}

CORE_GUIDELINES = """
MONDADORI EDUCATION ALT TEXT GENERATION RULES:

1. GENERAL STUDY & CONTEXT:
- Thoroughly study the provided surrounding text and context before describing the image.
- Be precise about the meaning, context, and symbolism of the image, tailoring the description to focus ONLY on the main concept conveyed by the caption/surrounding text.
- Include only information that serves the educational purpose of the image. Remove unnecessary or irrelevant details.
- Avoid repeating the caption or surrounding text (already conveyed information) in the alt text.

2. GRAMMAR & REDUNDANCY:
- Stick strictly to standard grammar rules.
- Avoid erroneous adjective usage (e.g., if there is only one cylinder or object in a figure, do not describe it using terms like "identical", "similar", or "matching" which require comparison).
- Do NOT start the alt text with "An image of", "A picture of", "L'illustrazione mostra", or any similar introductory phrase. Start describing the content directly.

3. DESCRIPTION ACCURACY & NATURE:
- Do not deviate from the image's true nature. Descriptions must have correct factual interpretation and clearly explain the purpose and meaning of the image.
- Focus strictly on what elements constitute the figure. Do not describe elements that are not part of the figure.
- Inferences should only be retained if they depict deep meanings directly related to the learning objective.
- Stay correct in left/right spatial placement and layout. Do not use random callouts for direction/alignment terms; instead, structure the layout description logically to act as a foolproof alternative to the image.
- Do NOT use color terms (red, blue, green, etc.). Completely remove any references to colors.
- Avoid describing textures and cosmetic/styling details of an object (e.g., texture, paper aging, background styling, margins, image quality).
- Use the word "greyscale" instead of "monochromatic" to describe tones.
- Avoid visual-centric terms that a non-sighted user cannot relate to or might feel offended by while listening.
- Use appropriate image-identifying terms (e.g., "illustration", "diagram", "map", "graph", "sketch") and avoid misidentifications (e.g., do not call a drawing or illustration a "painting").
- Typographical aspects of the image (font choice, styling) are absolutely unessential.
- If text is part of the image, introduce that text is present first and then provide the actual text. Add formatting information only if essential to the context.

4. SHORT ALT TEXT:
- Must comprehend the image's key information.
- Must be a single complete sentence (25-30 words) providing a complete summary of the image, not an incomplete title or label.
- Avoid repetition between short and long alt text.

5. LONG ALT TEXT:
- Focus on the details and content of the diagram or table, not page numbers, headers, previous-page text, or typography.
- Include all relevant details pertaining to the context. Max 110 words.
- Do not repeat the short alt text or the caption/surrounding text. The long version must build upon the short alt text, providing additional structural and logical details.

6. TABLES & DIAGRAMS AS IMAGES:
- If the image is a table, make it understandable by explaining what the table/diagram means structurally and conceptually, not just how it looks.
- Avoid describing missing, cut-off, or unreadable text.

7. MATHEMATICAL NOTATION STANDARD:
- Subscripts: write "subscript" (σ_z → "sigma subscript z").
- Superscripts: write "superscript" (e^Q → "e superscript Q").
- Operators: spell out "plus" and "minus" (never use + or - symbols).
- Symbols: σ = "sigma", ∑ = "summation", ∂ = "partial".
- Do NOT add or remove symbols. Equations must match exactly.
- Parentheses: Explicitly state "open parentheses" and "closed parentheses".
- Matrices/Tensors: Describe as "shown as [dimension] matrix with entries: top left [value]; top middle [value]...".

8. FORMATTING & ENDING RULE:
- End with a single full stop. No double quotes ("") and no conversational or trailing commentary.
"""


def _language_instruction(epub_language: str, mode: str = "generate") -> str:
    if len(epub_language) <= 3:
        lang_name = LANGUAGE_MAP.get(epub_language.lower(), epub_language.upper())
        if mode == "generate":
            return (
                f"**CRITICAL - LANGUAGE**: Generate alt text ONLY in {lang_name}. "
                f"The EPUB is in {lang_name}. ALL alt text must be in {lang_name}, not English."
            )
        else:
            return (
                f"**CRITICAL - LANGUAGE**: You MUST review and output the final alt text "
                f"ONLY in {lang_name}. Do NOT translate to English."
            )
    else:
        if mode == "generate":
            return (
                f'**CRITICAL - LANGUAGE**: Detect the language from this EPUB content sample '
                f'and generate alt text in that SAME language:\n"{epub_language}"\n'
                f"Match the detected language exactly."
            )
        else:
            return (
                "**CRITICAL - LANGUAGE**: Maintain the SAME language as the draft alt text. "
                "Do NOT translate to English."
            )


def _encode_image(image_path: str) -> str:
    """Load image, convert to JPEG, return base64 string."""
    img = Image.open(image_path)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _count_words(text: str) -> int:
    return len(text.split()) if text else 0


# ---------------------------------------------------------------------------
# Prompt builders
# ---------------------------------------------------------------------------

def build_generation_prompt(
    chapter_name: str,
    image_context: str,
    image_filename: str,
    variant: str = "short",
    epub_language: str = "en",
) -> str:
    lang_instr = _language_instruction(epub_language, "generate")
    s_min = runtime_config["short_min_words"]
    s_max = runtime_config["short_max_words"]
    l_max = runtime_config["long_max_words"]
    length_instr = (
        f"{s_min}-{s_max} words" if variant == "short"
        else f"Max {l_max} words, more detail than short version"
    )
    context_excerpt = (image_context or "").strip()[:2000] or "Not available"

    return f"""Generate {variant} alt text for this educational image.

{lang_instr}

**LENGTH**: {length_instr}

**MATHEMATICAL NOTATION STANDARD**:
| Symbol | Write as           |
|--------|-------------------|
| x₂     | "x subscript 2"   |
| e^Q    | "e superscript Q" |
| a + b  | "a plus b"        |
| a - b  | "a minus b"       |
| σ      | "sigma"           |
| ∑      | "summation"       |
| ∂      | "partial"         |

**Context**: Ch {chapter_name} | {image_filename}
{context_excerpt}

{CORE_GUIDELINES}

Output ONLY alt text. No quotes, no prefixes, end with full stop."""


def build_review_prompt(
    chapter_name: str,
    image_context: str,
    image_filename: str,
    short_alt_text: str,
    long_alt_text: str,
    epub_language: str = "en",
) -> str:
    lang_instr = _language_instruction(epub_language, "review")
    short_words = _count_words(short_alt_text)
    long_words = _count_words(long_alt_text)
    short_repr = json.dumps(short_alt_text or "", ensure_ascii=False)
    long_repr = json.dumps(long_alt_text or "", ensure_ascii=False)

    return f"""Compare IMAGE to alt text. Fix errors.

**DRAFTS**: S({short_words}w): {short_repr} | L({long_words}w): {long_repr}

**CHECK**:
1. Colors: Remove color names; use dark/light/greyscale.
2. Subjectivity/Emotion: Make objective.
3. Cosmetic/Textures: Remove references to paper/print/aging.
4. Repetition: Clean duplicates between short and long.
5. Adjectives/Grammar: Fix grammar errors.
6. Random Callouts: Integrate into cohesive structure.
7. Image Type: Correct classification (illustration vs painting).
8. Notation: "subscript"/"superscript", "plus"/"minus" (not "+"/"-")
9. Length: S={runtime_config['short_min_words']}-{runtime_config['short_max_words']}w, L≤{runtime_config['long_max_words']}w
10. End with full stop. No double quotes.

{lang_instr}

IMPORTANT: Return ONLY valid JSON, no markdown, no code blocks.
Format: {{"short_alt_text":"...","long_alt_text":"...","review_notes":"..."}}"""


# ---------------------------------------------------------------------------
# Service class
# ---------------------------------------------------------------------------

class AltTextService:
    """Async-first service for generating + reviewing alt text via OpenAI."""

    def __init__(self, api_key: Optional[str] = None):
        key = api_key or OPENAI_API_KEY
        if not key:
            raise ValueError("OPENAI_API_KEY is required")
        self._sync_client = OpenAI(api_key=key)
        self._async_client = AsyncOpenAI(api_key=key)

    # ------------------------------------------------------------------
    # Core async generation
    # ------------------------------------------------------------------

    async def _call_vision(
        self,
        prompt: str,
        img_base64: str,
        model: str | None = None,
    ) -> str:
        model = model or runtime_config["generation_model"]
        response = await self._async_client.chat.completions.create(
            model=model,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {
                        "url": f"data:image/jpeg;base64,{img_base64}"
                    }},
                ],
            }],
        )
        return (response.choices[0].message.content or "").strip()

    async def generate_async(
        self,
        image_path: str,
        image_context: str,
        chapter_name: str,
        epub_language: str = "en",
    ) -> Dict[str, str]:
        """Generate and review alt text asynchronously."""
        try:
            img_base64 = _encode_image(image_path)
            image_filename = os.path.basename(image_path)

            short_prompt = build_generation_prompt(
                chapter_name, image_context, image_filename,
                variant="short", epub_language=epub_language,
            )
            long_prompt = build_generation_prompt(
                chapter_name, image_context, image_filename,
                variant="long", epub_language=epub_language,
            )

            short_text, long_text = await asyncio.gather(
                self._call_vision(short_prompt, img_base64),
                self._call_vision(long_prompt, img_base64),
            )

            reviewed = await self._review_async(
                chapter_name, image_context, image_filename,
                short_text, long_text, epub_language,
            )
            return reviewed

        except Exception as exc:
            print(f"[ALTTEXT] ERROR generating for {image_path}: {exc}")
            fallback = f"Image from {chapter_name} chapter."
            return {"short": fallback, "long": fallback, "notes": str(exc)}

    async def _review_async(
        self,
        chapter_name: str,
        image_context: str,
        image_filename: str,
        short_alt_text: str,
        long_alt_text: str,
        epub_language: str = "en",
    ) -> Dict[str, str]:
        review_prompt = build_review_prompt(
            chapter_name, image_context, image_filename,
            short_alt_text, long_alt_text, epub_language,
        )
        try:
            response = await self._async_client.chat.completions.create(
                model=runtime_config["review_model"],
                messages=[{"role": "user", "content": review_prompt}],
            )
            content = (response.choices[0].message.content or "").strip()

            # Strip markdown code fences if present
            if content.startswith("```"):
                lines = content.split("\n")
                content = "\n".join(lines[1:-1]) if len(lines) > 2 else content

            payload = json.loads(content)
            final_short = (payload.get("short_alt_text") or short_alt_text).strip()
            final_long = (payload.get("long_alt_text") or long_alt_text).strip()
            notes = (payload.get("review_notes") or "").strip()

            # Word-count guard
            limit_notes: List[str] = []
            sw = _count_words(final_short)
            lw = _count_words(final_long)
            _s_min = runtime_config["short_min_words"]
            _s_max = runtime_config["short_max_words"]
            _l_max = runtime_config["long_max_words"]
            if sw < _s_min or sw > _s_max:
                limit_notes.append(
                    f"Short has {sw}w (need {_s_min}-{_s_max}); kept original."
                )
                final_short = short_alt_text
            if lw > _l_max:
                limit_notes.append(f"Long has {lw}w (max {_l_max}); kept original.")
                final_long = long_alt_text
            if limit_notes:
                notes = f"{notes} {' '.join(limit_notes)}".strip()

            return {"short": final_short, "long": final_long, "notes": notes}

        except (json.JSONDecodeError, Exception) as exc:
            print(f"[ALTTEXT] WARNING: review failed for {image_filename}: {exc}")
            return {
                "short": short_alt_text,
                "long": long_alt_text,
                "notes": f"Review failed: {exc}",
            }

    # ------------------------------------------------------------------
    # Batch processing with concurrency control
    # ------------------------------------------------------------------

    async def process_batch(
        self,
        images: List[Dict],
        epub_language: str = "en",
    ) -> List[Dict]:
        """
        Process a list of image dicts (from epub_extractor.find_images_needing_alt).
        Each dict must include: abs_image_path, context, chapter_name, img_src.
        Returns the same dicts enriched with: short_alt, long_alt, review_notes.
        """
        semaphore = asyncio.Semaphore(runtime_config["alt_workers"])

        async def process_one(img_data: Dict) -> Dict:
            abs_path = img_data.get("abs_image_path")
            if not abs_path or not Path(abs_path).exists():
                print(f"[ALTTEXT] Skipping missing image: {img_data.get('img_src')}")
                return {**img_data, "short_alt": "", "long_alt": "", "review_notes": "Image file not found"}

            async with semaphore:
                result = await self.generate_async(
                    image_path=abs_path,
                    image_context=img_data.get("context", ""),
                    chapter_name=img_data.get("chapter_name", ""),
                    epub_language=epub_language,
                )
            return {
                **img_data,
                "short_alt": result["short"],
                "long_alt": result["long"],
                "review_notes": result["notes"],
            }

        tasks = [process_one(img) for img in images]
        return await asyncio.gather(*tasks)
