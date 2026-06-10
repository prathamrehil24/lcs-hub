import os
import json
import uuid
import html
import math
import re
import shutil
import sys
import logging
import multiprocessing
import queue
import threading
import gc
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from flask import Flask, request, jsonify, send_file, send_from_directory, Response, session, redirect, url_for
from flask_cors import CORS
from werkzeug.exceptions import HTTPException
import fitz  # PyMuPDF
from ebooklib import epub
from bs4 import BeautifulSoup
import zipfile
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Load secrets from AWS Secrets Manager into env vars (existing env vars take precedence)
try:
    from aws_config import load_secrets_into_env
    load_secrets_into_env()
except Exception:
    pass  # AWS not configured; fall back to .env / OS env vars

# Configure logging
from logging_config import setup_logging, get_session_logger, log_performance_metric, cleanup_old_session_logs

# Initialize application logging
loggers = setup_logging(log_level='INFO', enable_session_logs=False)
app_logger = loggers['app']
processing_logger = loggers['processing'] 
performance_logger = loggers['performance']

# Global stderr filter to suppress PyMuPDF warnings - install BEFORE importing our modules
class PyMuPDFWarningFilter:
    """Filter to suppress specific PyMuPDF warnings while preserving other stderr output."""
    
    def __init__(self, original_stderr):
        self.original_stderr = original_stderr
        self.suppressed_patterns = [
            "find_tables: exception occurred",
            "not a textpage of this page", 
            "weakly-referenced object no longer exists",
            "table detection failed",
            "table extraction error"
        ]
    
    def write(self, text):
        # Check if this text contains any patterns we want to suppress
        should_suppress = any(pattern.lower() in text.lower() for pattern in self.suppressed_patterns)
        
        if not should_suppress:
            return self.original_stderr.write(text)
        return len(text)  # Return length as if we wrote it
    
    def flush(self):
        return self.original_stderr.flush()
    
    def fileno(self):
        return self.original_stderr.fileno()
    
    def __getattr__(self, name):
        # Delegate any other attributes to the original stderr
        return getattr(self.original_stderr, name)

# Install the global filter BEFORE importing modules that use PyMuPDF
if not hasattr(sys.stderr, '_pymupdf_filtered'):
    sys.stderr = PyMuPDFWarningFilter(sys.stderr)
    sys.stderr._pymupdf_filtered = True

from logics.pdf_tools.SemanticPDFProcessor import PDFToSemanticHTML
from logics.pdf_tools.FastPDFProcessor import FastPDFProcessor
from logics.pdf_tools.LanguageSupport import detect_section_type, get_all_frontmatter_keywords
from tqdm import tqdm
import threading
import time
import queue
from concurrent.futures import ThreadPoolExecutor, as_completed
import multiprocessing
import gc

# Global progress tracking
progress_queues = {}
latest_progress_store = {}
progress_lock = threading.Lock()

# Global cancellation tracking
cancelled_sessions = set()
cancel_lock = threading.Lock()

def update_progress(session_id, stage, current, total, message=""):
    """Update progress for a specific session"""
    with progress_lock:
        if session_id not in progress_queues:
            progress_queues[session_id] = queue.Queue()
        
        progress_data = {
            'stage': stage,
            'current': current,
            'total': total,
            'percentage': int((current / total) * 100) if total > 0 else 0,
            'message': message,
            'timestamp': time.time()
        }
        
        # Put progress update in queue
        progress_queues[session_id].put(progress_data)
        latest_progress_store[session_id] = progress_data

def is_cancelled(session_id):
    """Check if a session has been cancelled"""
    with cancel_lock:
        return session_id in cancelled_sessions

def cancel_session(session_id):
    """Mark a session as cancelled"""
    with cancel_lock:
        cancelled_sessions.add(session_id)
    update_progress(session_id, 'cancelled', 0, 1, 'Processing cancelled by user')
    app_logger.info(f"Session {session_id}: Marked as cancelled")

def cleanup_cancelled_session(session_id, delay=60):
    """Remove a cancelled session from tracking after a delay"""
    def cleanup():
        time.sleep(delay)
        with cancel_lock:
            cancelled_sessions.discard(session_id)
        with progress_lock:
            if session_id in progress_queues:
                del progress_queues[session_id]
        with results_lock:
            if session_id in processing_results:
                del processing_results[session_id]
        app_logger.info(f"Session {session_id}: Cleaned up cancelled session data")
    
    # Run cleanup in background thread
    cleanup_thread = threading.Thread(target=cleanup, daemon=True)
    cleanup_thread.start()

app = Flask(__name__)
app.secret_key = 'dev_key_secret_123'  # Required for session management
# Configure session cookies for compatibility with Edge and Safari
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = False  # Set to True if using HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True
# Enable CORS with credentials support for Edge/Safari compatibility
CORS(app, supports_credentials=True, resources={
    r"/*": {
        "origins": "*",
        "methods": ["GET", "POST", "OPTIONS"],
        "allow_headers": ["Content-Type"],
        "expose_headers": ["Content-Type"],
        "max_age": 3600
    }
})

from werkzeug.exceptions import HTTPException

# Global error handler to ensure JSON responses
@app.errorhandler(Exception)
def handle_exception(e):
    """Handle all unhandled exceptions and return JSON instead of HTML"""
    # Pass through HTTP errors like 404
    if isinstance(e, HTTPException):
        return e
        
    import traceback
    error_details = traceback.format_exc()
    app_logger.exception("Unhandled exception")
    return jsonify({
        "error": str(e),
        "type": type(e).__name__,
        "details": error_details
    }), 500

UPLOAD_FOLDER = 'uploads'
OUTPUT_FOLDER = 'outputs'
EXTRACTED_ASSETS_FOLDER = 'extracted_assets'
OUTPUT_HTML_FOLDER = 'output_html'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)
os.makedirs(EXTRACTED_ASSETS_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_HTML_FOLDER, exist_ok=True)

def clear_directory(dir_path, max_retries=3, delay=0.5):
    """Clear all files and subdirectories in the given directory with retry logic for Windows."""
    if not os.path.exists(dir_path):
        return
    
    # Force garbage collection to release any file handles
    gc.collect()
    
    for filename in os.listdir(dir_path):
        file_path = os.path.join(dir_path, filename)
        
        # Retry logic for Windows file locking issues
        for attempt in range(max_retries):
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.remove(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
                break  # Success, exit retry loop
            except PermissionError as e:
                if attempt < max_retries - 1:
                    # Wait and force garbage collection before retry
                    time.sleep(delay)
                    gc.collect()
                else:
                    # Last attempt failed, log warning but continue
                    app_logger.warning("Could not remove %s: %s", file_path, e)
            except Exception as e:
                app_logger.warning("Error removing %s: %s", file_path, e)
                break


def resolve_worker_count(total_tasks, purpose='general'):
    """Choose a bounded worker count for background parallel work."""
    if total_tasks <= 0:
        return 1

    env_value = os.getenv('PDF2EPUB_MAX_WORKERS')
    if env_value:
        try:
            return max(1, min(int(env_value), total_tasks))
        except ValueError:
            app_logger.warning("Ignoring invalid PDF2EPUB_MAX_WORKERS=%s", env_value)

    cpu_count = os.cpu_count() or 4
    if purpose == 'io':
        return min(total_tasks, max(4, cpu_count * 2), 16)
    if total_tasks <= 8:
        return min(total_tasks, max(2, cpu_count))
    return min(total_tasks, max(4, cpu_count + 2), 16)


# Mapping from langdetect ISO 639-1 codes to locale codes and display names
_LANG_CODE_MAP = {
    'it': ('it_IT', 'Italian'),
    'en': ('en_US', 'English'),
    'fr': ('fr_FR', 'French'),
    'de': ('de_DE', 'German'),
    'es': ('es_ES', 'Spanish'),
    'pt': ('pt_PT', 'Portuguese'),
    'nl': ('nl_NL', 'Dutch'),
    'pl': ('pl_PL', 'Polish'),
    'ru': ('ru_RU', 'Russian'),
    'uk': ('uk_UA', 'Ukrainian'),
    'cs': ('cs_CZ', 'Czech'),
    'el': ('el_GR', 'Greek'),
    'tr': ('tr_TR', 'Turkish'),
    'ar': ('ar_SA', 'Arabic'),
    'he': ('he_IL', 'Hebrew'),
    'hi': ('hi_IN', 'Hindi'),
    'zh-cn': ('zh_CN', 'Chinese (Simplified)'),
    'zh-tw': ('zh_TW', 'Chinese (Traditional)'),
    'ja': ('ja_JP', 'Japanese'),
    'ko': ('ko_KR', 'Korean'),
    'sv': ('sv_SE', 'Swedish'),
    'da': ('da_DK', 'Danish'),
    'no': ('nb_NO', 'Norwegian'),
    'fi': ('fi_FI', 'Finnish'),
    'ro': ('ro_RO', 'Romanian'),
    'hu': ('hu_HU', 'Hungarian'),
    'ca': ('ca_ES', 'Catalan'),
    'hr': ('hr_HR', 'Croatian'),
    'sk': ('sk_SK', 'Slovak'),
    'bg': ('bg_BG', 'Bulgarian'),
    'sr': ('sr_RS', 'Serbian'),
    'af': ('af_ZA', 'Afrikaans'),
}


def detect_document_language(page_text_map):
    """
    Auto-detect document language using Google's langdetect library.
    Samples body text (skipping frontmatter) for accurate detection.
    
    Args:
        page_text_map: Dict mapping page numbers to their text content
    
    Returns:
        Tuple of (language_code, language_name) e.g. ('it_IT', 'Italian')
        Falls back to ('en_US', 'English') if detection fails.
    """
    from langdetect import detect_langs, DetectorFactory
    # Make detection deterministic
    DetectorFactory.seed = 0
    
    # Gather body text samples — skip first ~15% of pages (frontmatter)
    sorted_pages = sorted(page_text_map.keys())
    if not sorted_pages:
        return 'en_US', 'English'
    
    num_pages = len(sorted_pages)
    skip_count = max(2, int(num_pages * 0.15))
    body_pages = sorted_pages[skip_count:] if num_pages > skip_count + 2 else sorted_pages
    
    # Collect substantial text from body pages
    text_chunks = []
    for p in body_pages:
        text = page_text_map.get(p, "").strip()
        if text and len(text) > 50:
            text_chunks.append(text)
        if len(text_chunks) >= 10:
            break
    
    if not text_chunks:
        # Fallback: try all pages if body pages had no text
        for p in sorted_pages:
            text = page_text_map.get(p, "").strip()
            if text and len(text) > 50:
                text_chunks.append(text)
            if len(text_chunks) >= 10:
                break
    
    if not text_chunks:
        return 'en_US', 'English'
    
    # Combine enough text for reliable detection (langdetect works best with 100+ chars)
    combined_text = "\n".join(text_chunks)
    
    try:
        detected = detect_langs(combined_text)
        if detected:
            top = detected[0]
            lang_code = str(top.lang)
            confidence = top.prob
            
            locale_code, lang_name = _LANG_CODE_MAP.get(lang_code, (f'{lang_code}_{lang_code.upper()}', lang_code.capitalize()))
            app_logger.info(f"Language detection: {lang_name} ({locale_code}) with {confidence:.1%} confidence")
            return locale_code, lang_name
    except Exception as e:
        app_logger.warning(f"Language detection failed, defaulting to English: {e}")
    
    return 'en_US', 'English'


def split_combined_html_into_pages(combined_html, total_pages, processor, session_id, session_logger):
    """Split merged processor HTML back into per-page payloads for the frontend.
    
    Also detects blank pages (pages with no meaningful text content) and returns
    their page numbers so the section builder can merge them with neighbours.
    """
    extracted_content = []
    soup = BeautifulSoup(combined_html, 'html.parser')

    page_anchors = soup.find_all('a', id=lambda x: x and x.startswith('page-'))
    page_text_map = {}
    html_headings = []
    blank_pages = set()  # Track pages with no meaningful content

    if page_anchors:
        root = soup.find('section') or soup
        current_page_num = None
        current_page_nodes = []
        page_content_map = {}

        def finalize_page(page_num, nodes):
            if page_num is None:
                return
            html_content = '\n'.join(nodes)
            page_content_map[page_num] = html_content
            page_soup = BeautifulSoup(html_content, 'html.parser')
            page_text_map[page_num] = page_soup.get_text(separator='\n').strip()
            for heading in page_soup.find_all(['h1', 'h2', 'h3']):
                heading_text = heading.get_text().strip()
                if heading_text and len(heading_text) <= 200:
                    html_headings.append({
                        'text': heading_text,
                        'level': int(heading.name[1]),
                        'page': page_num
                    })

        for child in root.children:
            if not getattr(child, 'name', None):
                continue

            child_id = child.get('id') if hasattr(child, 'get') else None
            if child.name == 'a' and child_id and child_id.startswith('page-'):
                finalize_page(current_page_num, current_page_nodes)
                try:
                    current_page_num = int(child_id.replace('page-', ''))
                except ValueError:
                    current_page_num = None
                current_page_nodes = [str(child)]
            elif current_page_num is not None:
                current_page_nodes.append(str(child))

        finalize_page(current_page_num, current_page_nodes)

        for i in range(total_pages):
            if is_cancelled(session_id):
                update_progress(session_id, 'cancelled', 0, 1, 'Processing cancelled')
                raise Exception("Processing cancelled by user")

            actual_page_number = (
                processor.page_number_extractor.get_page_number(i)
                if processor.page_number_extractor else str(i + 1)
            )
            page_num = i + 1
            html_content = page_content_map.get(page_num)

            if not html_content:
                html_content = f"<!-- Error: Page {actual_page_number} anchor not found -->"
                session_logger.warning("Page anchor not found: page-%s", page_num)
                page_text_map[page_num] = ""
                blank_pages.add(page_num)
            else:
                # Detect blank pages: pages with no meaningful text (only anchors, comments, whitespace)
                text_content = page_text_map.get(page_num, "").strip()
                if not text_content:
                    # Also check if there are any images on the page
                    page_soup = BeautifulSoup(html_content, 'html.parser')
                    has_images = bool(page_soup.find('img') or page_soup.find('figure'))
                    if not has_images:
                        blank_pages.add(page_num)
                        session_logger.info("Detected blank page: page-%s", page_num)
                        html_content = ""

            extracted_content.append({
                "id": str(page_num),
                "title": f"Page {actual_page_number}",
                "content": html_content,
                "original_page_index": page_num,
                "actual_page_number": actual_page_number
            })
    else:
        session_logger.warning("No page anchors found, using fallback distribution")
        all_paragraphs = soup.find_all('p')
        paragraphs_per_page = max(1, len(all_paragraphs) // total_pages)

        for i in range(total_pages):
            actual_page_number = (
                processor.page_number_extractor.get_page_number(i)
                if processor.page_number_extractor else str(i + 1)
            )

            page_id = f"page-{i + 1}"
            start_idx = i * paragraphs_per_page
            end_idx = start_idx + paragraphs_per_page if i < total_pages - 1 else len(all_paragraphs)
            page_paragraphs = all_paragraphs[start_idx:end_idx]
            html_content = '\n'.join(str(p) for p in page_paragraphs)

            wrapped_html = f'''
<a id="{page_id}" epub:type="pagebreak" role="doc-pagebreak" aria-label="Page {actual_page_number}"></a>
{html_content}
'''
            page_num = i + 1
            page_soup = BeautifulSoup(wrapped_html, 'html.parser')
            page_text_map[page_num] = page_soup.get_text(separator='\n').strip()
            
            if not page_text_map[page_num]:
                has_images = bool(page_soup.find('img') or page_soup.find('figure'))
                if not has_images:
                    blank_pages.add(page_num)
                    wrapped_html = ""
            
            for heading in page_soup.find_all(['h1', 'h2', 'h3']):
                heading_text = heading.get_text().strip()
                if heading_text and len(heading_text) <= 200:
                    html_headings.append({
                        'text': heading_text,
                        'level': int(heading.name[1]),
                        'page': page_num
                    })

            extracted_content.append({
                "id": str(i + 1),
                "title": f"Page {actual_page_number}",
                "content": wrapped_html,
                "original_page_index": i + 1,
                "actual_page_number": actual_page_number
            })

    return extracted_content, page_text_map, html_headings, blank_pages

def extract_structure(pdf_path, session_id=None, semantic_tagging=False, language='auto', api_key=None, ai_mode=False):
    """
    Uses FastPDFProcessor with PyMuPDF for simple, fast processing (fast mode) with hybrid LLM capabilities.
    
    Args:
        pdf_path: Path to PDF file
        session_id: Session ID for logging
        semantic_tagging: If True, use YOLO for semantic structure detection
        language: Language code for dehyphenation (e.g., 'en_US', 'fr_FR', 'de_DE')
                 DEFAULT: 'auto' (auto-detect via LLM)
        api_key: OpenAI API key for LLM Structure Advisor
        ai_mode: Enable LLM structural hints
    """
    import sys
    import io
    import time
    
    start_time = time.time()
    
    # Create session-specific logger
    session_logger = get_session_logger(session_id, processing_logger) if session_id else processing_logger
    
    session_logger.info(f"Starting PDF extraction for session {session_id}")
    session_logger.info(f"PDF file: {pdf_path}")
    session_logger.info(f"Semantic tagging: {semantic_tagging}")
    
    extracted_content = []
    processor = None
    
    try:
        # Configure processor for relative paths in preview
        # Create session-specific assets directory
        session_assets_base = os.path.join(EXTRACTED_ASSETS_FOLDER, session_id)
        session_images_dir = os.path.join(session_assets_base, "images")
        os.makedirs(session_images_dir, exist_ok=True)
        
        # Define progress callback for processor initialization
        def init_progress_callback(current, total, message):
            # Map initialization progress to 0-20% of overall progress
            percentage = int((current / total) * 20)
            update_progress(session_id, 'initializing', percentage, 100, message)
        
        # Auto-detect language if set to 'auto' or not specified
        if not language or language == 'auto':
            session_logger.info("Auto-detecting document language...")
            update_progress(session_id, 'initializing', 2, 100, 'Detecting document language...')
            # Extract text from body pages for language detection
            temp_doc = fitz.open(pdf_path)
            num_pages = len(temp_doc)
            quick_text_map = {}
            # Sample pages from across the document, skipping frontmatter
            body_start = max(2, int(num_pages * 0.15))
            if num_pages > body_start:
                body_range = num_pages - body_start
                step = max(1, body_range // 10)
                sample_indices = list(range(body_start, num_pages, step))[:10]
            else:
                sample_indices = list(range(min(10, num_pages)))
            for p_idx in sample_indices:
                try:
                    page_text = temp_doc[p_idx].get_text("text").strip()
                    if page_text and len(page_text) > 50:
                        quick_text_map[p_idx + 1] = page_text
                except Exception:
                    pass
            temp_doc.close()
            session_logger.info(f"Language detection sampling pages: {[i+1 for i in sample_indices]}")
            language, lang_name = detect_document_language(quick_text_map)
            session_logger.info(f"Auto-detected language: {lang_name} ({language})")
        
        # Fast mode: Use simple PyMuPDF-only processor
        session_logger.info(f"Using FastPDFProcessor (PyMuPDF only, semantic_tagging={semantic_tagging}, language={language})")
        
        # Create cancellation callback
        def check_cancellation():
            return is_cancelled(session_id)
        
        processor = FastPDFProcessor(
            pdf_path,
            remove_headers_footers=True,
            use_semantic_tagging=semantic_tagging,  # Pass semantic tagging parameter
            progress_callback=init_progress_callback,
            cancellation_callback=check_cancellation,  # Pass cancellation callback
            session_id=session_id,  # Pass session_id for image path generation
            language=language,  # Pass language for dehyphenation
            use_llm_hints=ai_mode,  # Enable LLM-based structural hints based on ai_mode
            api_key=api_key  # Pass API key for LLM hints (falls back to env var)
        )
        
        # 1. Extract Content Page by Page with Enhanced Layout Detection
        total_pages = len(processor.doc)
        session_logger.info(f"Processing {total_pages} pages")
        update_progress(session_id, 'extracting', 20, 100, 'Starting page extraction...')
        
        # Process pages directly to HTML with embedded images
        session_logger.info("Starting HTML conversion with image extraction and paragraph merging")
        session_logger.info("Using convert_pages_to_html with paragraph merging enabled")
        
        # Define progress callback for page processing
        def page_progress_callback(current, total, message):
            if current % 10 == 0 or current == total:  # Log every 10 pages or at completion
                session_logger.info(f"Progress: {current}/{total} pages - {message}")
            # Map page extraction to 20-90% of overall progress
            percentage = 20 + int((current / total) * 70)
            update_progress(session_id, 'extracting', percentage, 100, message)
            
        # Set the progress callback on the processor
        processor.progress_callback = page_progress_callback
        
        # Convert all pages at once with paragraph merging
        combined_html = processor.convert_pages_to_html(
            start_page=0,
            end_page=total_pages,
            extract_images=True,
            merge_paragraphs=True  # Enable cross-page paragraph merging
        )
        
        # Save extracted images while splitting the merged HTML for the frontend.
        update_progress(session_id, 'images', 90, 100, 'Saving extracted images...')
        session_logger.info("Saving extracted images and rebuilding page payloads")
        with ThreadPoolExecutor(max_workers=2) as executor:
            save_images_future = executor.submit(processor.save_images, session_images_dir)
            split_pages_future = executor.submit(
                split_combined_html_into_pages,
                combined_html,
                total_pages,
                processor,
                session_id,
                session_logger,
            )
            extracted_content, page_text_map, html_headings, blank_pages = split_pages_future.result()
            save_images_future.result()
        
        if blank_pages:
            session_logger.info(f"Detected {len(blank_pages)} blank pages: {sorted(blank_pages)}")
        update_progress(session_id, 'analyzing', 95, 100, 'Analyzing document structure...')
             
        # 2. Suggest Sections based on Headings
        # =====================================================================
        # RELIABLE SECTION SPLITTING (Language-Agnostic)
        # 
        # Strategy: Use HTML headings from the generated content as the PRIMARY
        # signal. Since FastPDFProcessor generates h1-h6 tags based on font-size
        # ratios (which work for any language), this approach is inherently
        # language-agnostic and reliable.
        #
        # Tier 1: HTML headings from generated content (h1, h2, h3)
        # Tier 2: Font-based detection from SimpleSectionDetector  
        # Tier 3: Uniform chunking (never page-by-page, never single-file)
        # =====================================================================
        suggested_sections = []
        section_idx = 0
        
        # Language was already auto-detected or specified; use it for section type classification
        detected_language = language
        
        # --- TIER 1: Extract headings from the generated HTML content ---
        # This is the most reliable source because the HTML was already generated
        # using font-size-ratio-based heading detection (_detect_block_heading_level),
        # which works regardless of language.
        session_logger.info(f"HTML heading scan found {len(html_headings)} headings (h1/h2/h3)")
        for h in html_headings[:10]:  # Log first 10 for debugging
            session_logger.info(f"  h{h['level']} on page {h['page']}: '{h['text'][:80]}'")
        
        # --- LLM SMART SPLITTING ---
        use_llm_splitting = False
        api_key_eff = api_key or os.environ.get("OPENAI_API_KEY")
        base_url = os.environ.get("OPENAI_BASE_URL")
        if not api_key_eff and base_url:
            api_key_eff = "dummy-local-key"
            
        # Check for cover page first
        cover_section = None
        start_check = 1
        if hasattr(processor, '_is_full_page_image') and processor._is_full_page_image(0):
            cover_section = {
                "title": "Cover",
                "type": "frontmatter",
                "startPage": 1,
                "endPage": 1
            }
            start_check = 2
            
        if api_key_eff:
            try:
                import json
                from openai import OpenAI
                client = OpenAI(api_key=api_key_eff)
                section_llm_model = (
                    os.environ.get("PDF2EPUB_SECTION_LLM_MODEL")
                    or os.environ.get("PDF2EPUB_LLM_MODEL")
                    or "gpt-5-mini"
                )
                
                # Build comprehensive page text previews for ALL pages (not just first 8)
                # giving the LLM full visibility into the document's content flow
                page_previews = []
                for p in range(start_check, total_pages + 1):
                    try:
                        text_p = page_text_map.get(p, "").strip()
                        if text_p:
                            # Send first 200 chars of each page - enough to understand content
                            preview = text_p.replace('\n', ' ')[:200]
                            page_previews.append(f"Page {p}: {preview}")
                        else:
                            page_previews.append(f"Page {p}: [blank/image only]")
                    except:
                        page_previews.append(f"Page {p}: [unreadable]")
                
                # Identify blank pages to inform the LLM
                blank_pages_in_range = sorted(p for p in blank_pages if p >= start_check)
                blank_pages_info = ""
                if blank_pages_in_range:
                    blank_pages_info = f"\nBlank pages (no text content): {blank_pages_in_range}\n"
                
                prompt = f"""You are an expert book/document structural analyst. Your task is to define the optimal EPUB chapter/section splits for this document.

Total pages: {total_pages}. Content pages: {start_check} to {total_pages}.
{blank_pages_info}
Detected HTML Headings (from font analysis):
{json.dumps([h for h in html_headings if h['page'] >= start_check])}

Text preview of EVERY page (use this to understand content flow, chapter transitions, and identify natural section boundaries):
{chr(10).join(page_previews)}

IMPORTANT: Identify the LOGICAL, SEMANTIC structure of the document:
- Look for chapter beginnings (new chapters often start with a title, number, or distinct heading)
- Identify frontmatter (copyright, dedication, table of contents, preface, foreword)
- Identify backmatter (appendix, notes, bibliography, index, acknowledgments)
- Group continuous narrative into single chapters — a chapter typically spans MANY pages
- Even if headings are not detected, use the TEXT CONTENT to identify where new chapters/sections begin
- NEVER create single-page sections for body content (only frontmatter pages can be single-page)

Return ONLY a valid JSON array of section objects. Each object MUST have:
- "title": A concise, identifying title (use the actual chapter title if visible, e.g. "Chapter 1 - The Beginning", "Copyright", "Table of Contents")
- "type": MUST be strictly "frontmatter", "bodymatter", or "backmatter"
- "startPage": integer page number where the section starts

RULES:
1. The sections MUST be ordered sequentially by startPage.
2. The first section MUST have startPage: {start_check}.
3. The endPage of each section will be automatically calculated as the page before the next section's startPage. Do NOT include an "endPage" field.
4. Body chapters should span MULTIPLE pages. Do not split page-by-page.
5. If no clear chapter boundaries are found, create reasonable chunks of 15-30 pages each with descriptive titles.
6. Return purely JSON, no markdown formatting!"""
                
                session_logger.info(
                    "Calling LLM via Chat Completions API (%s, reasoning=medium) to intelligently define EPUB document splits...",
                    section_llm_model
                )
                
                messages = [
                    {"role": "system", "content": "You are an expert structural analyst. You output only valid JSON."},
                    {"role": "user", "content": prompt}
                ]
                
                response_kwargs = {
                    "model": section_llm_model,
                    "messages": messages,
                }
                
                # Check for O1/O3 reasoning models to pass reasoning_effort instead of temperature
                if section_llm_model.strip().lower().startswith("o1") or section_llm_model.strip().lower().startswith("o3"):
                    response_kwargs["reasoning_effort"] = "high"
                elif section_llm_model.strip().lower().startswith("gpt-5"):
                    # GPT-5 also has reasoning parameter
                    response_kwargs["reasoning_effort"] = "high"
                else:
                    response_kwargs["temperature"] = 0.2

                try:
                    response = client.chat.completions.create(**response_kwargs)
                    raw_json = response.choices[0].message.content.strip()
                except Exception as api_err:
                    session_logger.error(f"Chat completion API failed: {api_err}")
                    raise api_err
                
                if raw_json.startswith("```"):
                    raw_json = re.sub(r"^```(?:json|JSON)?\s*", "", raw_json)
                if raw_json.endswith("```"):
                    raw_json = re.sub(r"\s*```$", "", raw_json)
                raw_json = raw_json.strip()
                
                llm_sections = json.loads(raw_json)
                
                if isinstance(llm_sections, list) and len(llm_sections) > 0:
                    valid = all(k in sec for sec in llm_sections for k in ["title", "type", "startPage"])
                    if valid:
                        # Sort by startPage to ensure sequential order
                        llm_sections.sort(key=lambda x: x["startPage"])
                        
                        # Ensure first section starts at start_check
                        if llm_sections[0]["startPage"] != start_check:
                            llm_sections[0]["startPage"] = start_check
                        
                        # Calculate endPages
                        for i in range(len(llm_sections)):
                            if i < len(llm_sections) - 1:
                                llm_sections[i]["endPage"] = llm_sections[i+1]["startPage"] - 1
                            else:
                                llm_sections[i]["endPage"] = total_pages
                        
                        # Filter out any invalid sections where start > end
                        llm_sections = [s for s in llm_sections if s["startPage"] <= s["endPage"]]
                        
                        # Post-process: merge sections that consist entirely of blank pages
                        # into the next non-blank section to avoid empty EPUB pages.
                        if blank_pages and len(llm_sections) > 1:
                            merged = []
                            pending_blank_section = None
                            for sec in llm_sections:
                                sp = sec["startPage"]
                                ep = sec["endPage"]
                                all_blank = all(p in blank_pages for p in range(sp, ep + 1))
                                if all_blank:
                                    if merged:
                                        # Merge blank section into previous
                                        merged[-1]["endPage"] = ep
                                        session_logger.info(
                                            f"Merged blank section '{sec.get('title')}' (pages {sp}-{ep}) "
                                            f"into previous section '{merged[-1].get('title')}'"
                                        )
                                    else:
                                        # No previous section yet — hold and merge into next
                                        pending_blank_section = sec
                                else:
                                    if pending_blank_section:
                                        # Merge pending blank into this section's start
                                        sec["startPage"] = pending_blank_section["startPage"]
                                        session_logger.info(
                                            f"Merged leading blank section (pages {pending_blank_section['startPage']}-{pending_blank_section['endPage']}) "
                                            f"into '{sec.get('title')}'"
                                        )
                                        pending_blank_section = None
                                    merged.append(sec)
                            if pending_blank_section:
                                # Trailing blank sections — merge into last
                                if merged:
                                    merged[-1]["endPage"] = pending_blank_section["endPage"]
                                else:
                                    merged.append(pending_blank_section)
                            if merged:
                                llm_sections = merged
                        
                        if cover_section:
                            suggested_sections.append(cover_section)
                        suggested_sections.extend(llm_sections)
                        use_llm_splitting = True
                        session_logger.info(f"Successfully generated {len(llm_sections)} sections via LLM structural intelligence!")
            except Exception as e:
                session_logger.warning(f"LLM smart splitting failed, falling back to heuristics: {e}")

        if not use_llm_splitting:
            # --- Determine the primary split level ---
            # Find the highest-level (lowest number) heading tag present in the document
            # and use it as the section split boundary.
            # 
            # Priority: h1 > h2 > h3
            # If document has h1 tags ΓåÆ split on h1
            # If only h2 tags ΓåÆ split on h2
            # If only h3 tags ΓåÆ split on h3
            h1_count = sum(1 for h in html_headings if h['level'] == 1)
            h2_count = sum(1 for h in html_headings if h['level'] == 2)
            h3_count = sum(1 for h in html_headings if h['level'] == 3)
        
            session_logger.info(f"Heading distribution: h1={h1_count}, h2={h2_count}, h3={h3_count}")
        
            # Determine split level dynamically so we don't accidentally ignore all h2 chapters if there are just 2 h1s
            if h3_count >= 5 and h3_count > h2_count * 2:
                split_level = 3
            elif h2_count >= 2:
                split_level = 2
            elif h1_count >= 2:
                split_level = 1
            elif h3_count >= 2:
                split_level = 3
            else:
                split_level = None
        
            session_logger.info(f"Selected split level: h{split_level}" if split_level else "No HTML-based split level found")
        
            # --- Filter headings to the selected split level ---
            major_headings = []
            if split_level is not None:
                # Pick the selected split level AND any broader (lower number) levels.
                major_headings = [h for h in html_headings if h['level'] <= split_level]
        
            # --- TIER 2: Fall back to font-based detection if HTML headings are insufficient ---
            if len(major_headings) < 2:
                session_logger.info("Insufficient HTML headings for splitting, trying font-based detection...")
            
                if hasattr(processor, 'section_detector') and hasattr(processor.section_detector, 'detect_headings'):
                    try:
                        headings_by_page = processor.section_detector.detect_headings(language=detected_language)
                    except TypeError:
                        headings_by_page = processor.section_detector.detect_headings()
                
                    font_headings = []
                    for page_num in sorted(headings_by_page.keys()):
                        for h in headings_by_page[page_num]:
                            h['page'] = page_num + 1  # 1-based
                            font_headings.append(h)
                
                    session_logger.info(f"Font-based detection found {len(font_headings)} headings")
                
                    # Filter for level 1 and 2 from font detection
                    font_major = [h for h in font_headings if h['level'] <= 2]
                    if len(font_major) >= 2:
                        major_headings = font_major
                        session_logger.info(f"Using {len(major_headings)} font-based major headings for splitting")
                    elif len(font_headings) >= 2:
                        # Try level 3 from font detection
                        font_l3 = [h for h in font_headings if h['level'] <= 3]
                        if len(font_l3) >= 2:
                            major_headings = font_l3
                            session_logger.info(f"Using {len(major_headings)} font-based headings (up to level 3)")
        
            # --- DEDUPLICATION: One heading per page (keep highest priority) ---
            if major_headings:
                deduplicated = {}
                for h in major_headings:
                    page = h['page']
                    if page not in deduplicated:
                        deduplicated[page] = h
                    else:
                        # Keep the one with lower level number (higher priority)
                        if h['level'] < deduplicated[page]['level']:
                            deduplicated[page] = h
                
                # --- REMOVE REPEATED RUNNING HEADERS ---
                # Real chapter headings typically only appear once. If the exact same heading text 
                # appears on multiple pages, keep only its first appearance.
                filtered_headings = []
                seen_texts = set()
                
                # Sort pages to process in order
                for p in sorted(deduplicated.keys()):
                    h = deduplicated[p]
                    text_lower = h['text'].lower().strip()
                    # Remove leading/trailing non-alphanumeric chars for robust matching
                    text_normalized = re.sub(r'^[\W_]+|[\W_]+$', '', text_lower)
                    
                    if text_normalized not in seen_texts:
                        filtered_headings.append(h)
                        if text_normalized:
                            seen_texts.add(text_normalized)
                
                major_headings = filtered_headings
                session_logger.info(f"After running header deduplication: {len(major_headings)} section split points")
                
                # --- PREVENT PAGE-WISE SPLITS ---
                # If we STILL have an absurdly high number of headings relative to the page count,
                # the detection has failed (e.g. dynamic page numbers flagged as headers).
                # A chapter is usually at least 3 pages, so >40% pages having a heading is suspicious.
                if len(major_headings) > max(15, total_pages * 0.4):
                    session_logger.warning(f"Detected {len(major_headings)} headings for {total_pages} pages. This looks like page-wise splitting. Falling back to uniform chunking.")
                    major_headings = []
                    
                # Remove any headings on the cover page
        
            # --- Build sections from headings ---
        
            if len(major_headings) >= 2:
                # Good case: we have multiple headings to split on
                raw_sections = []
                for i, h in enumerate(major_headings):
                    # Create front matter for pages before first heading
                    if i == 0 and h['page'] > start_check:
                        for fm_page in range(start_check, h['page']):
                            # Safely extract text for the page to guess title
                            try:
                                text_fm = page_text_map.get(fm_page, "")
                            
                                fm_title = f"Front Page {fm_page}"
                                if text_fm:
                                    lines = [l.strip() for l in text_fm.split('\\n') if l.strip()]
                                    if lines:
                                        # Use the actual first line/text of the page (automatically handles languages like Italian, French, etc.)
                                        fm_title = lines[0][:40]
                                
                                    # Structurally detect TOC (e.g. Indice) which spans multiple pages
                                    toc_indicators = sum(1 for l in lines[:25] if re.search(r'\.{3,}\s*\d+$', l) or re.search(r'\s\d+$', l))
                                    if toc_indicators >= 3:
                                        fm_title = "Table of Contents"
                                    elif '©' in text_fm[:1000] or 'copyright' in text_fm[:1000].lower():
                                        fm_title = "Copyright"
                            except:
                                fm_title = f"Front Page {fm_page}"
                            
                            # Merge contiguous pages with the exact same title if it's a TOC or generic page
                            if raw_sections and raw_sections[-1]['type'] == 'frontmatter' and raw_sections[-1]['title'] == fm_title and fm_title in ["Table of Contents", f"Front Page {fm_page-1}"]:
                                # If it was "Front Page X" we can just merge as "Front Matter"
                                if fm_title.startswith("Front Page"):
                                    raw_sections[-1]['title'] = "Front Matter"
                                raw_sections[-1]['endPage'] = fm_page
                            else:
                                raw_sections.append({
                                    "title": fm_title,
                                    "type": "frontmatter",
                                    "startPage": fm_page,
                                    "endPage": fm_page
                                })
                
                    # Section spans from this heading to the page before next heading (or end of doc)
                    section_start = h['page']
                    if i < len(major_headings) - 1:
                        section_end = major_headings[i+1]['page'] - 1
                    else:
                        section_end = len(extracted_content)
                
                    if section_end < section_start:
                        section_end = section_start
                
                    # Classify section type using multilingual keywords
                    det_type = detect_section_type(h['text'], detected_language)
                    if det_type == 'backmatter':
                        section_type = "backmatter"
                    elif det_type == 'frontmatter':
                        section_type = "frontmatter"
                    else:
                        section_type = "bodymatter"
                    
                    raw_sections.append({
                        "title": h['text'],
                        "type": section_type,
                        "startPage": section_start,
                        "endPage": section_end
                    })
            
                # Smart Merge removed to ensure all chapters and headers remain perfectly split
                suggested_sections.extend(raw_sections)
                
            elif len(major_headings) == 1:
                # Only one heading found - create two sections: before and after it
                h = major_headings[0]
                if h['page'] > start_check:
                    for fm_page in range(start_check, h['page']):
                        try:
                            text_fm = page_text_map.get(fm_page, "")
                        
                            fm_title = f"Front Page {fm_page}"
                            if text_fm:
                                lines = [l.strip() for l in text_fm.split('\\n') if l.strip()]
                                if lines:
                                    fm_title = lines[0][:40]
                                
                                toc_indicators = sum(1 for l in lines[:25] if re.search(r'\.{3,}\s*\d+$', l) or re.search(r'\s\d+$', l))
                                if toc_indicators >= 3:
                                    fm_title = "Table of Contents"
                                elif '©' in text_fm[:1000] or 'copyright' in text_fm[:1000].lower():
                                    fm_title = "Copyright"
                        except:
                            fm_title = f"Front Page {fm_page}"
                        
                        if suggested_sections and suggested_sections[-1]['type'] == 'frontmatter' and suggested_sections[-1]['title'] == fm_title and fm_title in ["Table of Contents", f"Front Page {fm_page-1}"]:
                            if fm_title.startswith("Front Page"):
                                suggested_sections[-1]['title'] = "Front Matter"
                            suggested_sections[-1]['endPage'] = fm_page
                        else:
                            suggested_sections.append({
                                "title": fm_title,
                                "type": "frontmatter",
                                "startPage": fm_page,
                                "endPage": fm_page
                            })
            
                det_type = detect_section_type(h['text'], detected_language)
                section_type = "backmatter" if det_type == 'backmatter' else (
                    "frontmatter" if det_type == 'frontmatter' else "bodymatter"
                )
                suggested_sections.append({
                    "title": h['text'],
                    "type": section_type,
                    "startPage": h['page'],
                    "endPage": len(extracted_content)
                })
            else:
                # --- TIER 3: NO headings found at all ---
                # NEVER produce page-by-page splits or a single giant file.
                # Instead, create uniform chunks of ~15-25 pages each.
                session_logger.info("No headings found for splitting, using uniform chunking fallback")
            
                total_content_pages = len(extracted_content) - (1 if cover_section else 0)
            
                if total_content_pages <= 30:
                    # Short document: one content section is acceptable
                    suggested_sections.append({
                        "title": "Main Content",
                        "type": "bodymatter",
                        "startPage": start_check,
                        "endPage": len(extracted_content)
                    })
                else:
                    # Longer document: chunk evenly into ~20 page sections
                    target_chunk_size = 20
                    num_chunks = max(2, math.ceil(total_content_pages / target_chunk_size))
                    actual_chunk_size = math.ceil(total_content_pages / num_chunks)
                
                    for chunk_idx in range(num_chunks):
                        chunk_start = start_check + chunk_idx * actual_chunk_size
                        chunk_end = min(start_check + (chunk_idx + 1) * actual_chunk_size - 1, len(extracted_content))
                    
                        if chunk_start > len(extracted_content):
                            break
                    
                        suggested_sections.append({
                            "title": f"Section {chunk_idx + 1}",
                            "type": "bodymatter",
                            "startPage": chunk_start,
                            "endPage": chunk_end
                        })
                
                    session_logger.info(f"Created {len(suggested_sections) - (1 if cover_section else 0)} uniform content chunks of ~{actual_chunk_size} pages each")
            
        section_idx = len(suggested_sections)

        
        processing_time = time.time() - start_time
        session_logger.info(f"PDF extraction completed in {processing_time:.2f} seconds")
        session_logger.info(f"Extracted {len(extracted_content)} pages of content")
        session_logger.info(f"Generated {len(suggested_sections)} section suggestions")
        
        # Log performance metrics using structured format
        log_performance_metric(
            performance_logger, 
            'pdf_processing_time', 
            processing_time, 
            's',
            session_id=session_id,
            total_pages=total_pages,
            pages_per_second=round(total_pages/processing_time, 1),
            performance_mode=True
        )
        
        update_progress(session_id, 'complete', 100, 100, 'Processing complete!')
        
        # Extract embeddable fonts before processor is closed
        try:
            if hasattr(processor, 'extract_embeddable_fonts'):
                pdf_basename = os.path.basename(pdf_path)
                fonts = processor.extract_embeddable_fonts()
                if fonts:
                    _font_data_cache[pdf_basename] = fonts
                    session_logger.info(f"Cached {len(fonts)} embeddable fonts for EPUB")
                body_family = getattr(processor, '_body_font_family', 'serif')
                _font_body_family_cache[pdf_basename] = body_family
        except Exception as e:
            session_logger.warning(f"Font extraction failed (non-fatal): {e}")
                
    except Exception as e:
        session_logger.error(f"Error processing PDF: {str(e)}", exc_info=True)
        update_progress(session_id, 'error', 0, 1, f'Error: {str(e)}')
        raise e
    finally:
        # Always close the processor to release file handles
        if processor:
            processor.close()
            processor = None
            session_logger.info("PDF processor closed and resources released")
        # Force garbage collection to ensure file handles are released
        gc.collect()
            
    return extracted_content, suggested_sections, language


def convert_toc_to_lists(soup):
    """Convert table of contents paragraphs into semantic list markup."""
    toc_paragraphs = [p for p in soup.find_all('p') if '\x08' in p.get_text()]
    if not toc_paragraphs:
        return

    # Matches content preceding the delimiter along with the trailing page marker
    entry_pattern = re.compile(r'(.*?)(?:\x08(?:\s*</[^>]+>)*\s*([A-Za-z0-9]+))', re.S)

    def infer_level(text: str, is_first_block: bool) -> int:
        normalized = re.sub(r'\s+', ' ', text).strip()
        if not normalized:
            return 2
        lowered = normalized.lower()

        if re.match(r'^\d+[\.\s]', lowered):
            return 1
        if re.match(r'^(?:[ivxlcdm]+)[\.\s]', lowered):
            return 1

        # Use multilingual keyword detection for top-level prefixes
        top_level_prefixes = get_all_frontmatter_keywords()
        top_level_prefixes.extend(['appendix', 'chapter', 'part', 'bibliography', 'index', 'glossary'])
        
        if any(lowered.startswith(prefix) for prefix in top_level_prefixes) and ':' not in lowered:
            return 1

        return 1 if is_first_block else 2

    entries = []
    for idx, paragraph in enumerate(toc_paragraphs):
        content = paragraph.decode_contents()
        matches = entry_pattern.findall(content)
        if not matches:
            continue

        for raw_html, page in matches:
            snippet = raw_html.replace('\x07', ' ').replace('\t', ' ').replace('\xa0', ' ').strip()
            if not snippet:
                continue

            snippet_soup = BeautifulSoup(snippet, 'html.parser')
            text_value = snippet_soup.get_text(strip=True)
            if not text_value:
                continue

            entries.append({
                "html": snippet,
                "page": page.strip(),
                "level": infer_level(text_value, idx == 0)
            })

    if not entries:
        return

    toc_list = soup.new_tag('ul', attrs={'class': 'toc-list'})
    current_top = None

    for entry in entries:
        item_wrapper = BeautifulSoup(entry["html"], 'html.parser')
        list_item = soup.new_tag('li')

        for child in item_wrapper.contents:
            list_item.append(child)

        page_span = soup.new_tag('span', attrs={'class': 'toc-page'})
        page_span.string = entry["page"]
        list_item.append(page_span)

        if entry["level"] == 1:
            toc_list.append(list_item)
            current_top = list_item
        else:
            if current_top is None:
                toc_list.append(list_item)
                current_top = list_item
            else:
                sublist = current_top.find('ul', class_='toc-sublist')
                if not sublist:
                    sublist = soup.new_tag('ul', attrs={'class': 'toc-sublist'})
                    current_top.append(sublist)
                sublist.append(list_item)

    toc_paragraphs[0].insert_before(toc_list)
    for paragraph in toc_paragraphs:
        paragraph.decompose()

@app.route('/api/languages', methods=['GET'])
def get_languages_endpoint():
    """Get list of supported languages for dehyphenation."""
    from logics.pdf_tools.LanguageSupport import get_supported_languages as get_langs, DictionaryManager
    
    languages = get_langs()
    available = DictionaryManager.get_available_languages()
    
    return jsonify({
        "languages": languages,
        "available_dictionaries": available,
        "default": "en_US"
    })

# Store processing results
processing_results = {}
results_lock = threading.Lock()

# ── In-memory job tracker ───────────────────────────────────────────────────
_jobs_store = {}  # session_id -> job dict
_jobs_lock = threading.Lock()

def _track_job(session_id, filename, status, job_type='pdf_to_epub', s3_url=None, output_filename=None, error=None):
    """Create or update a tracked job."""
    with _jobs_lock:
        now = datetime.now().isoformat()
        if session_id in _jobs_store:
            job = _jobs_store[session_id]
            job['status'] = status
            job['updated_at'] = now
            if s3_url: job['s3_url'] = s3_url
            if output_filename: job['output_filename'] = output_filename
            if error: job['error'] = error
        else:
            _jobs_store[session_id] = {
                'job_id': session_id,
                'filename': filename,
                'status': status,
                'job_type': job_type,
                'created_at': now,
                'updated_at': now,
                's3_url': s3_url,
                'output_filename': output_filename,
                'error': error,
            }

def _upload_to_s3(file_path, s3_key):
    """Upload a file to S3 and return the URL, or None if S3 is not configured."""
    try:
        aws_key = os.environ.get('AWS_ACCESS_KEY_ID')
        aws_secret = os.environ.get('AWS_SECRET_ACCESS_KEY')
        region = os.environ.get('AWS_REGION', 'us-east-1')
        bucket = os.environ.get('S3_BUCKET_NAME', 'xml-instance-bucket')
        
        if not aws_key or not aws_secret or not bucket:
            app_logger.info("S3 not configured, skipping upload")
            return None
        
        s3 = boto3.client('s3',
            aws_access_key_id=aws_key,
            aws_secret_access_key=aws_secret,
            region_name=region,
        )
        
        # Determine content type
        if s3_key.endswith('.epub'):
            content_type = 'application/epub+zip'
        elif s3_key.endswith('.zip'):
            content_type = 'application/zip'
        elif s3_key.endswith('.html'):
            content_type = 'text/html'
        else:
            content_type = 'application/octet-stream'
        
        s3.upload_file(file_path, bucket, s3_key, ExtraArgs={'ContentType': content_type})
        
        url = f"https://{bucket}.s3.{region}.amazonaws.com/{s3_key}"
        app_logger.info(f"Uploaded to S3: {s3_key} -> {url}")
        return url
    except Exception as e:
        app_logger.warning(f"S3 upload failed for {s3_key}: {e}")
        return None

@app.route('/api/jobs', methods=['GET'])
def list_jobs():
    """List all tracked jobs."""
    with _jobs_lock:
        jobs = sorted(_jobs_store.values(), key=lambda j: j.get('created_at', ''), reverse=True)
    return jsonify(jobs), 200

@app.route('/api/jobs/<job_id>', methods=['GET'])
def get_job(job_id):
    """Get a specific job by ID."""
    with _jobs_lock:
        job = _jobs_store.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job), 200

@app.route('/api/jobs/<job_id>', methods=['DELETE'])
def delete_job(job_id):
    """Delete a tracked job by ID and clear its processed files."""
    with _jobs_lock:
        if job_id in _jobs_store:
            del _jobs_store[job_id]
            
            # Clean up files associated with the job
            for folder in [UPLOAD_FOLDER, OUTPUT_FOLDER, EXTRACTED_ASSETS_FOLDER, OUTPUT_HTML_FOLDER]:
                path = os.path.join(folder, job_id)
                if os.path.exists(path):
                    try:
                        shutil.rmtree(path)
                    except Exception as e:
                        app_logger.error(f"Failed to delete directory {path}: {e}")
                        
            return jsonify({"message": f"Job {job_id} deleted successfully and cache cleared"}), 200
        else:
            return jsonify({"error": "Job not found"}), 404



# Cache extracted font data per PDF for embedding in EPUB
_font_data_cache = {}   # pdf_filename -> list of font dicts
_font_body_family_cache = {}  # pdf_filename -> str

def process_pdf_async(filepath, filename, session_id, semantic_tagging, language, api_key=None, ai_mode=False, job_type='pdf_to_epub'):
    """Background task to process PDF"""
    try:
        # Check for cancellation before starting
        if is_cancelled(session_id):
            app_logger.info(f"Session {session_id}: Processing cancelled before start")
            with results_lock:
                processing_results[session_id] = {
                    "status": "cancelled",
                    "session_id": session_id
                }
            if job_type == 'pdf_to_html':
                clean_name = filename
                if '_' in filename and len(filename.split('_', 1)[0]) >= 32:
                    clean_name = filename.split('_', 1)[1]
                _track_job(session_id, clean_name, 'cancelled', 'pdf_to_html', error="Cancelled by user")
            return
        
        app_logger.info(f"Session {session_id}: Starting PDF extraction in background")
        structure, suggested_sections, detected_language = extract_structure(
            filepath, 
            session_id=session_id, 
            semantic_tagging=semantic_tagging,
            language=language,
            api_key=api_key,
            ai_mode=ai_mode
        )
        
        # Check for cancellation after extraction
        if is_cancelled(session_id):
            app_logger.info(f"Session {session_id}: Processing cancelled after extraction")
            with results_lock:
                processing_results[session_id] = {
                    "status": "cancelled",
                    "session_id": session_id
                }
            if job_type == 'pdf_to_html':
                clean_name = filename
                if '_' in filename and len(filename.split('_', 1)[0]) >= 32:
                    clean_name = filename.split('_', 1)[1]
                _track_job(session_id, clean_name, 'cancelled', 'pdf_to_html', error="Cancelled by user")
            return
        
        app_logger.info(f"Session {session_id}: PDF extraction completed successfully")
        
        # Package HTML ZIP exactly like pdf-to-html does during the extraction pipeline
        update_progress(session_id, 'complete', 98, 100, 'Packaging HTML ZIP...')
        import zipfile
        single_html_parts = []
        html_head = f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{filename}</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            line-height: 1.6;
            margin: 0 auto;
            max-width: 800px;
            padding: 2rem;
            color: #333;
        }}
        img {{
            max-width: 100%;
            height: auto;
            margin: 1rem 0;
            border-radius: 4px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            display: block;   /* Force display block */
            margin-left: auto;
            margin-right: auto;
        }}
        h1, h2, h3, h4, h5, h6 {{
            color: #2c3e50;
            margin-top: 2rem;
        }}
        a {{
            color: #3498db;
            text-decoration: none;
        }}
        a:hover {{
            text-decoration: underline;
        }}
    </style>
</head>
<body>'''
        single_html_parts.append(html_head)
        
        for page in structure:
            content = page.get('content', '')
            single_html_parts.append(content)
            
        single_html_parts.append('</body></html>')
        final_html = "\n".join(single_html_parts)
        
        if session_id:
            final_html = final_html.replace(f"/extracted_assets/{session_id}/", "")
            
        import re
        
        clean_name = filename
        if '_' in filename and len(filename.split('_', 1)[0]) >= 32:
            clean_name = filename.split('_', 1)[1]
            
        clean_name_base = os.path.splitext(clean_name)[0]
        zip_filename = f"{clean_name_base}.zip"
        zip_path = os.path.join(OUTPUT_FOLDER, zip_filename)
        html_filename = f"{clean_name_base}.html"
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(html_filename, final_html)
            
            if session_id:
                session_images_dir = os.path.join(EXTRACTED_ASSETS_FOLDER, session_id, "images")
                if os.path.exists(session_images_dir):
                    for img_file in os.listdir(session_images_dir):
                        img_path = os.path.join(session_images_dir, img_file)
                        if os.path.isfile(img_path):
                            zf.write(img_path, f"images/{img_file}")
                            
        html_zip_url = f"/api/download/{zip_filename}"
        
        # Store results
        with results_lock:
            processing_results[session_id] = {
                "status": "complete",
                "filename": filename,
                "structure": structure,
                "suggested_sections": suggested_sections,
                "url": f"/uploads/{filename}",
                "html_zip_url": html_zip_url,
                "session_id": session_id,
                "detected_language": detected_language
            }

        # Upload to S3 if configured & update job tracker
        if job_type == 'pdf_to_html':
            s3_url = None
            try:
                s3_key = f"pdf-to-html/{session_id or 'unknown'}/{zip_filename}"
                s3_url = _upload_to_s3(zip_path, s3_key)
            except Exception as e:
                app_logger.warning(f"S3 upload failed for HTML ZIP: {e}")
            _track_job(session_id, clean_name, 'completed', 'pdf_to_html', s3_url=s3_url, output_filename=zip_filename)

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        
        # Check if this was a cancellation exception
        if "cancelled by user" in str(e).lower():
            app_logger.info(f"Session {session_id}: Processing cancelled by user")
            with results_lock:
                processing_results[session_id] = {
                    "status": "cancelled",
                    "session_id": session_id
                }
            if job_type == 'pdf_to_html':
                clean_name = filename
                if '_' in filename and len(filename.split('_', 1)[0]) >= 32:
                    clean_name = filename.split('_', 1)[1]
                _track_job(session_id, clean_name, 'cancelled', 'pdf_to_html', error="Cancelled by user")
        else:
            app_logger.error(f"Session {session_id}: PDF processing failed - {str(e)}", exc_info=True)
            update_progress(session_id, 'error', 0, 1, f'Error: {str(e)}')
            
            # Store error
            with results_lock:
                processing_results[session_id] = {
                    "status": "error",
                    "error": str(e),
                    "details": error_details,
                    "session_id": session_id
                }
            if job_type == 'pdf_to_html':
                clean_name = filename
                if '_' in filename and len(filename.split('_', 1)[0]) >= 32:
                    clean_name = filename.split('_', 1)[1]
                _track_job(session_id, clean_name, 'error', 'pdf_to_html', error=str(e))

@app.route('/api/upload', methods=['POST'])
def upload_pdf():
    """Upload and process PDF file asynchronously."""
    # Force garbage collection to release any file handles from previous processing
    gc.collect()
    time.sleep(0.1)  # Small delay to ensure handles are released on Windows
    
    if 'file' not in request.files:
        app_logger.warning("Upload request missing file part")
        return jsonify({"error": "No file part"}), 400
    
    file = request.files['file']
    if file.filename == '':
        app_logger.warning("Upload request with empty filename")
        return jsonify({"error": "No selected file"}), 400

    # Get session ID — use per-session directories for isolation
    session_id = request.form.get('session_id', str(uuid.uuid4()))
    
    # Create session-scoped directories
    session_upload_dir = os.path.join(UPLOAD_FOLDER, session_id)
    session_output_dir = os.path.join(OUTPUT_FOLDER, session_id)
    os.makedirs(session_upload_dir, exist_ok=True)
    os.makedirs(session_output_dir, exist_ok=True)

    filename = f"{uuid.uuid4()}_{file.filename}"
    filepath = os.path.join(session_upload_dir, filename)
    file.save(filepath)
    
    file_size = os.path.getsize(filepath)
    app_logger.info(f"File uploaded: {file.filename} ({file_size} bytes) -> {filename}")

    semantic_tagging = False
    language = request.form.get('language', 'auto')  # Default to auto-detect
    ai_mode_str = request.form.get('ai_mode', 'false').lower()
    ai_mode = ai_mode_str == 'true'
    job_type = request.form.get('job_type', 'pdf_to_epub')
    
    api_key = request.form.get('api_key', '').strip() or os.environ.get("OPENAI_API_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL")
    if not api_key and base_url:
        api_key = "dummy-local-key"
    
    app_logger.info(f"Session {session_id}: Starting PDF processing (semantic_tagging forced to False, language: {language}, ai_mode: {ai_mode})")
    
    # Track job
    _track_job(session_id, file.filename, 'processing', job_type)
    
    # Initialize progress queue for this session
    with progress_lock:
        if session_id not in progress_queues:
            progress_queues[session_id] = queue.Queue()
    
    # Send initial progress update
    update_progress(session_id, 'starting', 0, 1, 'Starting PDF processing...')

    # Start background processing
    processing_thread = threading.Thread(
        target=process_pdf_async,
        args=(filepath, filename, session_id, semantic_tagging, language, api_key, ai_mode),
        kwargs={"job_type": job_type},
        daemon=True
    )
    processing_thread.start()
    
    # Return immediately with session ID for polling
    return jsonify({
        "session_id": session_id,
        "status": "processing",
        "message": "PDF upload successful, processing started",
        "original_filename": file.filename
    }), 202  # 202 Accepted

@app.route('/api/status/<session_id>', methods=['GET'])
def get_processing_status(session_id):
    """Get the status of PDF processing for a given session."""
    # Check if processing is complete
    with results_lock:
        if session_id in processing_results:
            result = processing_results[session_id]
            if result["status"] == "complete":
                # Return the complete result
                return jsonify(result), 200
            elif result["status"] == "error":
                # Return the error
                return jsonify(result), 500
            elif result["status"] == "cancelled":
                # Return cancelled status
                return jsonify(result), 200
    
    # Check if there's progress information
    with progress_lock:
        # Get latest progress update (non-blocking)
        latest_progress = None
        if session_id in progress_queues:
            try:
                while not progress_queues[session_id].empty():
                    latest_progress = progress_queues[session_id].get_nowait()
            except queue.Empty:
                pass
        
        # Fall back to the cached latest progress if queue is empty
        if not latest_progress and session_id in latest_progress_store:
            latest_progress = latest_progress_store[session_id]
            
        if latest_progress:
            return jsonify({
                "status": "processing",
                "session_id": session_id,
                "progress": latest_progress
            }), 200
    
    # No information found
    return jsonify({
        "status": "unknown",
        "session_id": session_id,
        "message": "No processing information found for this session"
    }), 404


# Helper for section attributes
def get_section_attributes(title, section_type, section_id):
    """
    Returns a dictionary of attributes for the section tag:
    epub:type, role, aria-labelledby, id
    Based on W3C EPUB 3 Structural Semantics Vocabulary.
    """
    title_lower = title.lower()
    attrs = {
        'id': section_id,
        'epub:type': 'chapter', # Default
        'role': 'doc-chapter'   # Default
    }
    
    # Map common section types based on keywords
    if 'cover' in title_lower:
        attrs['epub:type'] = 'cover'
        attrs['role'] = 'doc-cover'
    elif 'toc' in title_lower or 'table of contents' in title_lower:
        attrs['epub:type'] = 'toc'
        attrs['role'] = 'doc-toc'
    elif 'preface' in title_lower:
        attrs['epub:type'] = 'preface'
        attrs['role'] = 'doc-preface'
    elif 'introduction' in title_lower:
        attrs['epub:type'] = 'introduction'
        attrs['role'] = 'doc-introduction'
    elif 'prologue' in title_lower:
        attrs['epub:type'] = 'prologue'
        attrs['role'] = 'doc-prologue'
    elif 'epilogue' in title_lower:
        attrs['epub:type'] = 'epilogue'
        attrs['role'] = 'doc-epilogue'
    elif 'foreword' in title_lower:
        attrs['epub:type'] = 'foreword'
        attrs['role'] = 'doc-foreword'
    elif 'appendix' in title_lower:
        attrs['epub:type'] = 'appendix'
        attrs['role'] = 'doc-appendix'
    elif 'bibliography' in title_lower:
        attrs['epub:type'] = 'bibliography'
        attrs['role'] = 'doc-bibliography'
    elif 'glossary' in title_lower:
        attrs['epub:type'] = 'glossary'
        attrs['role'] = 'doc-glossary'
    elif 'index' in title_lower:
        attrs['epub:type'] = 'index'
        attrs['role'] = 'doc-index'
    elif 'abstract' in title_lower:
        attrs['epub:type'] = 'abstract'
        attrs['role'] = 'doc-abstract'
    elif 'acknowledgments' in title_lower or 'acknowledgements' in title_lower:
        attrs['epub:type'] = 'acknowledgments'
        attrs['role'] = 'doc-acknowledgments'
    elif 'colophon' in title_lower:
        attrs['epub:type'] = 'colophon'
        attrs['role'] = 'doc-colophon'
    elif 'copyright' in title_lower:
        attrs['epub:type'] = 'copyright-page'
        attrs['role'] = 'doc-copyright'
    elif 'dedication' in title_lower:
        attrs['epub:type'] = 'dedication'
        attrs['role'] = 'doc-dedication'
    elif 'part' in title_lower:
        attrs['epub:type'] = 'part'
        attrs['role'] = 'doc-part'
        
    return attrs


def extract_body_content_from_xhtml(full_xhtml):
    """Extract the editable body content from a full XHTML document."""
    if not full_xhtml:
        return ""

    section_match = re.search(r'<section[^>]*>([\s\S]*?)</section>', full_xhtml, re.IGNORECASE)
    if section_match:
        return section_match.group(1).strip()

    body_match = re.search(r'<body[^>]*>([\s\S]*?)</body>', full_xhtml, re.IGNORECASE)
    if body_match:
        return body_match.group(1).strip()

    return full_xhtml


def build_export_stylesheet(embedded_fonts=None, body_font_family=None):
    """Build a shared stylesheet for EPUB and HTML exports.
    
    Args:
        embedded_fonts: Optional list of font dicts from extract_embeddable_fonts()
        body_font_family: The dominant body font family detected from the PDF
    """
    # Generate @font-face rules for embedded fonts
    font_face_css = ""
    if embedded_fonts:
        faces = []
        seen = set()
        for font in embedded_fonts:
            key = (font["clean_name"], font["css_weight"], font["css_style"])
            if key in seen:
                continue
            seen.add(key)
            safe_name = font["name"].replace(" ", "_").replace(",", "")
            faces.append(f'''@font-face {{
  font-family: "{font["clean_name"]}";
  src: url("../Fonts/{safe_name}.{font["ext"]}");
  font-weight: {font["css_weight"]};
  font-style: {font["css_style"]};
}}''')
        font_face_css = "\n".join(faces) + "\n"
    
    # Determine body font-family stack
    if embedded_fonts and body_font_family:
        # Find the clean name of the most used embedded font matching the body family
        body_embedded = [f for f in embedded_fonts if f["css_family"] == body_font_family]
        if body_embedded:
            primary = body_embedded[0]["clean_name"]
            fallback_map = {
                "serif": 'Georgia, "Times New Roman", serif',
                "sans-serif": 'Helvetica, Arial, sans-serif',
                "monospace": '"Courier New", Courier, monospace',
            }
            fallback = fallback_map.get(body_font_family, 'Georgia, "Times New Roman", serif')
            body_font_stack = f'"{primary}", {fallback}'
        else:
            body_font_stack = 'Georgia, "Times New Roman", serif'
    else:
        body_font_stack = 'Georgia, "Times New Roman", serif'
    
    style = font_face_css + '''body
{
margin:1em;
font-family: ''' + body_font_stack + ''';
line-height: 1.6;
}
a
{
text-decoration:none;
color:rgb(51,102,204);
}
img
{
max-width:100%;
max-height:100%;
}
h1, h2, h3, h4, h5, h6
{
-webkit-hyphens:none;
hyphens:none;
adobe-hyphenate:none;
page-break-after:avoid;
font-family: Helvetica, Arial, sans-serif;
}
h1 { font-size: 1.8em; margin-top: 1.5em; margin-bottom: 0.5em; }
h2 { font-size: 1.4em; margin-top: 1.2em; margin-bottom: 0.4em; }
h3 { font-size: 1.2em; margin-top: 1em; margin-bottom: 0.3em; }
h4 { font-size: 1.1em; margin-top: 0.8em; margin-bottom: 0.3em; }
h5 { font-size: 1em; margin-top: 0.8em; margin-bottom: 0.2em; }
h6 { font-size: 0.9em; margin-top: 0.8em; margin-bottom: 0.2em; }
p
{
margin:0;
padding:0;
text-indent:0;
}
/* Paragraph classes */
p.noindent, p.para-noindent
{
text-indent: 0 !important;
margin-top: 0 !important;
margin-bottom: 0 !important;
}
p.indent, p.para-indent
{
text-indent: 1.5em !important;
margin-top: 0 !important;
margin-bottom: 0 !important;
}
p.linespace, p.para-linespace
{
text-indent: 0 !important;
margin-top: 1em !important;
margin-bottom: 0 !important;
}
p.linespace2, p.para-linespace2
{
text-indent: 0 !important;
margin-top: 2em !important;
margin-bottom: 0 !important;
}
/* Drop caps */
p.dropcap::first-letter,
p.drop-cap::first-letter
{
float: left;
font-size: 3em;
line-height: 0.8;
margin-right: 0.1em;
margin-top: 0.05em;
font-weight: bold;
}
/* Serif / Sans-serif overrides */
p.serif { font-family: Georgia, "Times New Roman", serif; }
p.sans-serif { font-family: Helvetica, Arial, sans-serif; }
/* Superscript and Subscript */
sup
{
font-family:sans-serif;
font-size:70%;
vertical-align:super;
line-height:65%;
}
sub
{
font-size:70%;
vertical-align:sub;
line-height:65%;
}
/* Blockquote / Extract */
blockquote
{
margin-top: 1em !important;
margin-bottom: 1em !important;
margin-left: 0.5em !important;
margin-right: 0.5em !important;
padding-left: 0.5em;
padding-right: 0.5em;
border-left: 3px solid #ccc;
font-style: italic;
}
blockquote p
{
text-indent: 0 !important;
}
/* Lists */
ul, ol
{
margin: 0.5em 0 0.5em 1.5em;
padding: 0;
}
ul { list-style-type: disc; }
ol { list-style-type: decimal; }
li { margin: 0.2em 0; }
/* Hyphen list */
ul.hyphen-list { list-style-type: none; margin-left: 1em; }
ul.hyphen-list li::before { content: "- "; }
/* Tables */
table
{
margin:0;
border-collapse:collapse;
page-break-inside:auto;
width:100%;
table-layout:fixed;
word-wrap:break-word;
}
td, th
{
vertical-align:top;
padding:0.3em 0.5em;
border: 1px solid #ccc;
}
th { font-weight: bold; background-color: #f5f5f5; }
/* Images */
figure.img_container { margin: 1.5em auto; text-align: center; max-width: 100%; display: block; }
.image { text-align: center; }
.image img { max-width: 100%; height: auto; display: block; margin: 0 auto; }
.vector-image { max-width: 100%; margin: 0 auto; overflow: hidden; }
.vector-image svg { max-width: 100%; height: auto; display: block; margin: 0 auto; }
figcaption.caption { font-size: 0.9em; margin-top: 0.5em; color: #555; }
/* TOC */
.toc-list, .toc-sublist { list-style: none; margin: 0; padding-left: 0; }
.toc-list > li { margin: 0.35em 0; }
.toc-sublist { margin-top: 0.3em; margin-left: 1.5em; }
.toc-page { float: right; margin-left: 1em; font-variant-numeric: tabular-nums; }
/* Notes / Footnotes */
.footnote, .endnote { font-size: 0.85em; margin-top: 0.5em; }
.footnote-ref, .endnote-ref { font-size: 0.75em; vertical-align: super; }
/* Boxes / Sidenotes */
.box, .sidenote
{
border: 1px solid #ccc;
padding: 0.5em 1em;
margin: 1em 0;
background: #f9f9f9;
}
/* Paragraph indentation styles */
p.noindent {
    text-indent: 0 !important;
    margin-top: 0 !important;
    margin-bottom: 0 !important;
}
p.indent {
    text-indent: 1.5em !important;
    margin-top: 0 !important;
    margin-bottom: 0 !important;
}
p.linespace {
    text-indent: 0 !important;
    margin-top: 1em !important;
    margin-bottom: 0 !important;
}
/* Line-level indentation */
p.line-indent {
    margin: 0 !important;
    padding-right: 0 !important;
}
/* Text alignment */
.text-center, p.text-center, h1.text-center, h2.text-center, h3.text-center, h4.text-center, h5.text-center, h6.text-center {
    text-align: center !important;
}
.text-right, p.text-right, h1.text-right, h2.text-right, h3.text-right, h4.text-right {
    text-align: right !important;
}
/* Relative font sizes */
.fs-xlarge, p.fs-xlarge { font-size: 1.6em !important; }
.fs-large, p.fs-large { font-size: 1.25em !important; }
.fs-small, p.fs-small { font-size: 0.88em !important; }
.fs-xsmall, p.fs-xsmall { font-size: 0.75em !important; }
/* Letter spacing */
.ls-wide, p.ls-wide, h1.ls-wide, h2.ls-wide, h3.ls-wide, h4.ls-wide {
    letter-spacing: 0.15em !important;
}
.ls-tight, p.ls-tight {
    letter-spacing: -0.02em !important;
}
/* Small caps utility (for blocks detected by LLM) */
.small-caps, span.small-caps {
    font-variant: small-caps !important;
}
/* All-caps detected by LLM */
.allcaps, p.allcaps {
    text-transform: uppercase !important;
    letter-spacing: 0.05em;
}
/* Drop cap */
p.dropcap::first-letter {
    float: left;
    font-size: 3em;
    line-height: 0.8;
    margin-right: 0.1em;
    margin-top: 0.05em;
    font-weight: bold;
}
/* Font family classes (auto-detected from PDF) */
.font-serif, span.font-serif { font-family: Georgia, "Times New Roman", serif !important; }
.font-sans, span.font-sans { font-family: Helvetica, Arial, sans-serif !important; }
.font-mono, span.font-mono { font-family: "Courier New", Courier, monospace !important; }
.font-cursive, span.font-cursive { font-family: "Brush Script MT", cursive !important; }
.font-fantasy, span.font-fantasy { font-family: Copperplate, Papyrus, fantasy !important; }
/* Font weight classes (granular weights from PDF font names) */
.fw-100 { font-weight: 100 !important; }
.fw-200 { font-weight: 200 !important; }
.fw-300 { font-weight: 300 !important; }
.fw-500 { font-weight: 500 !important; }
.fw-600 { font-weight: 600 !important; }
.fw-900 { font-weight: 900 !important; }
/* Formula block */
.formula-block {
    text-align: center;
    margin: 0.8em 0;
    font-family: "Times New Roman", serif;
}
/* Table block */
.table-block {
    margin: 0.8em 0;
    overflow-x: auto;
}
/* Sidebar / aside */
aside.sidebar {
    border: 1px solid #ccc;
    padding: 0.5em 1em;
    margin: 1em 0;
    background: #f9f9f9;
    font-size: 0.92em;
}
/* Figcaption */
figcaption {
    font-size: 0.9em;
    text-align: center;
    color: #555;
    margin-top: 0.4em;
    margin-bottom: 0.8em;
}
'''

    dynamic_css = []
    for i in range(151):
        # Headings keep their own margin-bottom; only paragraphs get margin-bottom: 0
        dynamic_css.append(f".pt-{i} {{ margin-top: {i}pt !important; }}")
        dynamic_css.append(f"p.pt-{i} {{ margin-bottom: 0 !important; }}")
    # Ensure headings always retain their bottom margin for heading-to-paragraph spacing
    dynamic_css.append('h1[class*="pt-"], h2[class*="pt-"], h3[class*="pt-"], h4[class*="pt-"], h5[class*="pt-"], h6[class*="pt-"] { margin-bottom: 0.4em !important; }')
    for i in range(51):
        val = f"{i/10:.1f}em"
        dynamic_css.append(f".ti-{i}, p.ti-{i} {{ text-indent: {val} !important; }}")
        dynamic_css.append(f".pl-{i}, p.pl-{i} {{ padding-left: {val} !important; }}")
        dynamic_css.append(f".hang-{i}, p.hang-{i} {{ padding-left: {val} !important; text-indent: -{val} !important; }}")
        dynamic_css.append(f".ml-neg-{i}, p.ml-neg-{i} {{ margin-left: -{val} !important; }}")

    return style + "\n/* Dynamic Text Indentation and Spacing Utilities */\n" + "\n".join(dynamic_css) + "\n"


@app.route('/api/generate-epub', methods=['POST'])
def generate_epub():
    """
    Takes the EDITED structure from the frontend and builds the EPUB.
    Expects 'sections' list with { title, type, content }.
    Also extracts and embeds images from the original PDF.
    """
    start_time = time.time()
    
    data = request.json
    book_title = data.get('title', 'Converted Book')
    sections_data = data.get('sections', [])
    pdf_filename = data.get('filename', '')  # Get original PDF filename
    language_code = data.get('language', 'en') # Get language from frontend
    session_id = data.get('session_id', None)  # Get session_id for cancellation support
    
    # Check for cancellation at the start
    if session_id and is_cancelled(session_id):
        app_logger.info(f"Session {session_id}: EPUB generation cancelled before start")
        return jsonify({"error": "Processing cancelled by user"}), 499  # Client Closed Request
    
    # Fix overlapping page ranges in sections to prevent content duplication
    # This ensures that when sections are created from page ranges, there's no repetition
    for i in range(len(sections_data)):
        section = sections_data[i]
        
        # Check for cancellation during preprocessing
        if session_id and is_cancelled(session_id):
            app_logger.info(f"Session {session_id}: EPUB generation cancelled during preprocessing")
            return jsonify({"error": "Processing cancelled by user"}), 499
        
        # Parse content to find actual page range from page anchors
        soup = BeautifulSoup(section.get('content', ''), 'html.parser')
        page_anchors = soup.find_all('a', id=lambda x: x and x.startswith('page-'))
        
        if page_anchors and i < len(sections_data) - 1:
            # Get the last page number in this section
            last_page_id = page_anchors[-1].get('id', '')
            if last_page_id.startswith('page-'):
                try:
                    last_page_num = int(last_page_id.replace('page-', ''))
                    
                    # Check if next section starts with the same page
                    next_section = sections_data[i + 1]
                    next_soup = BeautifulSoup(next_section.get('content', ''), 'html.parser')
                    next_page_anchors = next_soup.find_all('a', id=lambda x: x and x.startswith('page-'))
                    
                    if next_page_anchors:
                        first_next_page_id = next_page_anchors[0].get('id', '')
                        if first_next_page_id.startswith('page-'):
                            first_next_page_num = int(first_next_page_id.replace('page-', ''))
                            
                            # If the last page of current section equals first page of next section
                            if last_page_num == first_next_page_num:
                                app_logger.warning(f"Overlap detected: Section '{section.get('title')}' ends with page {last_page_num}, "
                                                 f"next section '{next_section.get('title')}' starts with page {first_next_page_num}")
                                
                                # Remove the last page anchor and all content after it from current section
                                # Find the last page anchor element
                                last_anchor = page_anchors[-1]
                                
                                # Remove the anchor and everything after it
                                current_elem = last_anchor
                                elements_to_remove = []
                                
                                # Collect all elements from last anchor onwards
                                while current_elem:
                                    elements_to_remove.append(current_elem)
                                    current_elem = current_elem.next_sibling
                                
                                # Remove collected elements
                                for elem in elements_to_remove:
                                    if hasattr(elem, 'extract'):
                                        elem.extract()
                                
                                # Update section content
                                section['content'] = str(soup)
                                app_logger.info(f"Removed duplicate page {last_page_num} from end of section '{section.get('title')}'")
                
                except (ValueError, AttributeError) as e:
                    app_logger.debug(f"Could not parse page numbers for overlap detection: {e}")
    
    app_logger.info(f"Starting EPUB generation: '{book_title}' with {len(sections_data)} sections in {language_code}")
    
    book = epub.EpubBook()
    # Set folder name to OEBPS as per standard and reference
    book.FOLDER_NAME = "OEBPS"
    
    metadata_override = data.get('metadata', {})

    # Namespace logic
    namespace_type = metadata_override.get('namespace', 'nordic')
    if namespace_type == 'nordic':
        xmlns_attrs = f'xmlns:nordic="http://www.mtm.se/epub/" xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/#" xml:lang="{language_code}" lang="{language_code}"'
    else:
        xmlns_attrs = f'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/#" lang="{language_code}" xml:lang="{language_code}"'
    
    # Standard Metadata with Overrides
    # Identifier (ISBN or UUID)
    identifier = metadata_override.get('identifier') or str(uuid.uuid4())
    book.set_identifier(identifier)
    
    # Title
    final_title = metadata_override.get('title') or book_title
    book.set_title(final_title)
    
    # Language
    final_language = metadata_override.get('language') or language_code
    book.set_language(final_language)
    
    # Extended Metadata - Extract from PDF if possible
    author_name = 'Unknown Author'
    publisher_name = 'Generated by PDF2EPUB'
    rights_info = f'Copyright {datetime.now().year}'
    
    # Open PDF to extract images and metadata
    pdf_processor = None
    if pdf_filename:
        pdf_path = os.path.join(UPLOAD_FOLDER, pdf_filename)
        if os.path.exists(pdf_path):
            try:
                # Initialize processor for later use (image extraction)
                pdf_processor = PDFToSemanticHTML(pdf_path)
                app_logger.info(f"PDF processor initialized for metadata/image extraction: {pdf_filename}")
                
                # Get PDF metadata if not overridden
                if pdf_processor.doc:
                    meta = pdf_processor.doc.metadata
                    pdf_title = meta.get('title')
                    pdf_author = meta.get('author')
                    
                    # Update book title if not overridden and PDF title is good
                    if not metadata_override.get('title') and pdf_title and pdf_title.strip():
                        if book_title == 'Converted Book' or not book_title:
                            book.set_title(pdf_title)
                    
                    # Update author if not overridden and PDF author is good
                    if not metadata_override.get('creator') and pdf_author and pdf_author.strip():
                        author_name = pdf_author
            except Exception as e:
                app_logger.warning(f"Error opening PDF for metadata extraction: {e}")
        else:
            app_logger.warning(f"PDF file not found for metadata extraction: {pdf_path}")

    # Set Author/Creator
    final_author = metadata_override.get('creator') or author_name
    author_file_as = metadata_override.get('creatorFileAs') or final_author
    author_role = metadata_override.get('creatorRole') or 'aut'
    
    # Add author with ID to allow refinement
    book.add_author(final_author, file_as=author_file_as, role=author_role, uid='creator01')
    
    # Add display-seq refinement for creator
    book.add_metadata(None, 'meta', '1', {'property': 'display-seq', 'refines': '#creator01'})
    
    # Publisher
    final_publisher = metadata_override.get('publisher') or publisher_name
    book.add_metadata('DC', 'publisher', final_publisher)
    
    # Rights
    final_rights = metadata_override.get('rights') or rights_info
    book.add_metadata('DC', 'rights', final_rights)
    
    # Date
    final_date = metadata_override.get('date') or datetime.now().strftime('%Y-%m-%d')
    book.add_metadata('DC', 'date', final_date)
    
    # Description
    if metadata_override.get('description'):
        book.add_metadata('DC', 'description', metadata_override['description'])
        
    # Source
    if metadata_override.get('source'):
        book.add_metadata('DC', 'source', metadata_override['source'], {'id': 'pg-src'})
    
    # Subtitle
    if metadata_override.get('subtitle'):
        book.add_metadata(None, 'meta', metadata_override['subtitle'], {'property': 'title-type', 'refines': '#title'})
        book.add_metadata('DC', 'title', metadata_override['subtitle'], {'id': 'subtitle'})
        book.add_metadata(None, 'meta', 'subtitle', {'property': 'title-type', 'refines': '#subtitle'})
    
    # Edition
    if metadata_override.get('edition'):
        book.add_metadata(None, 'meta', metadata_override['edition'], {'property': 'schema:bookEdition'})
    
    # Publication Year
    if metadata_override.get('publicationYear'):
        book.add_metadata(None, 'meta', metadata_override['publicationYear'], {'property': 'schema:copyrightYear'})
    
    # Print ISBN
    if metadata_override.get('isbnPrint'):
        book.add_metadata('DC', 'identifier', metadata_override['isbnPrint'], {'id': 'isbn-print'})
        book.add_metadata(None, 'meta', 'isbn', {'property': 'identifier-type', 'refines': '#isbn-print'})
    
    # eBook ISBN
    if metadata_override.get('isbnEbook'):
        book.add_metadata('DC', 'identifier', metadata_override['isbnEbook'], {'id': 'isbn-ebook'})
        book.add_metadata(None, 'meta', 'isbn', {'property': 'identifier-type', 'refines': '#isbn-ebook'})
    
    # Additional creators
    if metadata_override.get('additionalCreators'):
        creator_idx = 2
        for line in metadata_override['additionalCreators'].strip().split('\n'):
            line = line.strip()
            if not line:
                continue
            parts = line.split('|')
            c_name = parts[0].strip()
            c_role = parts[1].strip() if len(parts) > 1 else 'aut'
            c_file_as = parts[2].strip() if len(parts) > 2 else c_name
            if c_name:
                uid = f'creator{creator_idx:02d}'
                book.add_author(c_name, file_as=c_file_as, role=c_role, uid=uid)
                book.add_metadata(None, 'meta', str(creator_idx), {'property': 'display-seq', 'refines': f'#{uid}'})
                creator_idx += 1
    
    # Contributors / Editors
    if metadata_override.get('contributors'):
        contrib_idx = 1
        for line in metadata_override['contributors'].strip().split('\n'):
            line = line.strip()
            if not line:
                continue
            parts = line.split('|')
            c_name = parts[0].strip()
            c_role = parts[1].strip() if len(parts) > 1 else 'edt'
            c_file_as = parts[2].strip() if len(parts) > 2 else c_name
            if c_name:
                uid = f'contributor{contrib_idx:02d}'
                book.add_metadata('DC', 'contributor', c_name, {'id': uid})
                book.add_metadata(None, 'meta', c_role, {'property': 'role', 'refines': f'#{uid}', 'scheme': 'marc:relators'})
                book.add_metadata(None, 'meta', c_file_as, {'property': 'file-as', 'refines': f'#{uid}'})
                contrib_idx += 1
        
    # Format
    book.add_metadata('DC', 'format', 'epub')
    
    # DCTerms Modified
    modified_date = datetime.now().strftime('%Y-%m-%dT%H:%M:%SZ')
    book.add_metadata(None, 'meta', modified_date, {'property': 'dcterms:modified'})

    # Accessibility and Schema Metadata
    book.add_metadata(None, 'meta', 'textual', {'property': 'schema:accessMode'})
    book.add_metadata(None, 'meta', 'textual', {'property': 'schema:accessModeSufficient'})
    book.add_metadata(None, 'meta', 'structuralNavigation', {'property': 'schema:accessibilityFeature'})
    book.add_metadata(None, 'meta', 'alternativeText', {'property': 'schema:accessibilityFeature'})
    book.add_metadata(None, 'meta', 'tableOfContents', {'property': 'schema:accessibilityFeature'})
    book.add_metadata(None, 'meta', 'readingOrder', {'property': 'schema:accessibilityFeature'})
    book.add_metadata(None, 'meta', 'none', {'property': 'schema:accessibilityHazard'})
    book.add_metadata(None, 'meta', '1.9.20', {'name': 'Sigil version'})

    epub_items = []
    embedded_images = {}  # Track embedded images by xref
    
    # Retrieve cached font data for this PDF (extracted during processing)
    cached_fonts = _font_data_cache.pop(pdf_filename, None)
    cached_body_family = _font_body_family_cache.pop(pdf_filename, None)
    
    style = build_export_stylesheet(
        embedded_fonts=cached_fonts,
        body_font_family=cached_body_family
    )

    # Note: We use "Styles/styles.css" to match requested structure
    nav_css = epub.EpubItem(uid="styles", file_name="Styles/styles.css", media_type="text/css", content=style)
    book.add_item(nav_css)
    
    # Embed font files in the EPUB
    if cached_fonts:
        for font in cached_fonts:
            safe_name = font["name"].replace(" ", "_").replace(",", "")
            font_filename = f"Fonts/{safe_name}.{font['ext']}"
            font_item = epub.EpubItem(
                uid=f"font_{safe_name}",
                file_name=font_filename,
                media_type=font["media_type"],
                content=font["data"]
            )
            book.add_item(font_item)
        app_logger.info(f"Embedded {len(cached_fonts)} fonts in EPUB")

    # --- Cover Image Handling ---
    # Try to extract cover from PDF first page, then create placeholder if not found
    cover_image_data = None
    cover_xhtml_item = None
    cover_image_media_type = 'image/jpeg'
    cover_page_name = metadata_override.get('coverPageName') or 'cover.xhtml'
    
    # Ensure cover page name ends with .xhtml
    if not cover_page_name.endswith('.xhtml'):
        cover_page_name = cover_page_name + '.xhtml'
    
    if pdf_processor and pdf_processor.doc and len(pdf_processor.doc) > 0:
        try:
            # Try to extract cover image from first page at 300dpi (scale=300/72 ≈ 4.17)
            # Target width: 1400px
            first_page = pdf_processor.doc[0]
            page_width = first_page.rect.width  # in points (72 dpi)
            # Scale to get 1400px width at 300dpi
            scale = 1400.0 / page_width
            mat = fitz.Matrix(scale, scale)
            pix = first_page.get_pixmap(matrix=mat, alpha=False)
            
            # Convert to JPEG bytes
            cover_image_data = pix.tobytes("jpeg")
            cover_image_media_type = 'image/jpeg'
            app_logger.info(f"Extracted cover image: {pix.width}x{pix.height}px from PDF first page")
        except Exception as e:
            app_logger.warning(f"Could not extract cover from PDF: {e}")
    
    if not cover_image_data:
        # Create a simple placeholder cover image (1400x1980 white JPEG with title text)
        try:
            # Create minimal valid JPEG placeholder (1x1 white pixel, will be scaled by readers)
            # Use a simple white JPEG
            import struct, zlib
            # Minimal white 1400x1980 JPEG - use fitz to create it
            try:
                import fitz as _fitz
                placeholder_doc = _fitz.open()
                placeholder_page = placeholder_doc.new_page(width=1400, height=1980)
                placeholder_page.draw_rect(_fitz.Rect(0, 0, 1400, 1980), color=(1, 1, 1), fill=(1, 1, 1))
                # Add title text
                placeholder_page.insert_text(
                    _fitz.Point(100, 900),
                    final_title[:60],
                    fontsize=48,
                    color=(0, 0, 0)
                )
                pix = placeholder_page.get_pixmap(matrix=_fitz.Matrix(1, 1), alpha=False)
                cover_image_data = pix.tobytes("jpeg")
                placeholder_doc.close()
                app_logger.info("Created placeholder cover image")
            except Exception:
                # Absolute fallback: minimal JPEG bytes (1x1 white)
                cover_image_data = bytes([
                    0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
                    0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43,
                    0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07, 0x07, 0x07, 0x09,
                    0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
                    0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20,
                    0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29,
                    0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32,
                    0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
                    0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x1F, 0x00, 0x00,
                    0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00,
                    0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
                    0x09, 0x0A, 0x0B, 0xFF, 0xC4, 0x00, 0xB5, 0x10, 0x00, 0x02, 0x01, 0x03,
                    0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D,
                    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06,
                    0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08,
                    0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0, 0x24, 0x33, 0x62, 0x72,
                    0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
                    0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45,
                    0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
                    0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75,
                    0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
                    0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3,
                    0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6,
                    0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9,
                    0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
                    0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4,
                    0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01,
                    0x00, 0x00, 0x3F, 0x00, 0xFB, 0xD2, 0x8A, 0x28, 0x03, 0xFF, 0xD9
                ])
        except Exception as e:
            app_logger.warning(f"Could not create placeholder cover: {e}")
    
    if cover_image_data:
        # Add cover image to EPUB
        cover_img_item = epub.EpubItem(
            uid='cover-image',
            file_name='Images/cover.jpg',
            media_type='image/jpeg',
            content=cover_image_data
        )
        book.add_item(cover_img_item)
        added_image_uids = {'cover-image'}
        
        # Add cover metadata
        book.add_metadata(None, 'meta', '', {'name': 'cover', 'content': 'cover-image'})
        
        # Create cover XHTML page
        cover_xhtml_content = f'''<?xml version='1.0' encoding='utf-8'?>
<!DOCTYPE html>
<html {xmlns_attrs}>
<head>
  <title>Cover</title>
  <link href="Styles/styles.css" rel="stylesheet" type="text/css"/>
  <style>body {{ margin: 0; padding: 0; }} img.cover {{ width: 100%; height: auto; display: block; }}</style>
</head>
<body>
<section epub:type="cover" id="cover" role="doc-cover">
  <img src="../Images/cover.jpg" alt="Cover" class="cover"/>
</section>
</body>
</html>'''
        cover_xhtml_item = epub.EpubItem(
            uid='cover',
            file_name=f'Text/{cover_page_name}',
            media_type='application/xhtml+xml',
            content=cover_xhtml_content.encode('utf-8')
        )
        cover_xhtml_item.title = 'Cover'
        book.add_item(cover_xhtml_item)
    else:
        added_image_uids = set()
    
    # First pass: Collect all image references from HTML and extract session_id
    all_image_refs = {}  # xref -> image_id (filename)
    session_id_from_html = None  # Extract session_id from image paths
    
    # Parse all sections to find images and their file references
    def parse_section_images(section):
        soup = BeautifulSoup(section.get('content', ''), 'html.parser')
        img_refs = {}
        found_session_id = None
        local_asset_sources = set()
        
        # Find all img tags
        images = soup.find_all('img')
        for img_tag in images:
            xref_str = img_tag.get('data-xref')
            img_id = img_tag.get('data-image-id')  # The actual filename
            src = img_tag.get('src', '')
            if '/extracted_assets/' in src:
                local_asset_sources.add(src)
            
            if xref_str and img_id:
                try:
                    xref_int = int(xref_str)
                    img_refs[xref_int] = img_id
                    
                    # Extract session_id from src path if available
                    if '/extracted_assets/' in src and not found_session_id:
                        # Format: /extracted_assets/<session_id>/images/filename.png
                        parts = src.split('/extracted_assets/')
                        if len(parts) > 1:
                            path_parts = parts[1].split('/')
                            if len(path_parts) > 0:
                                found_session_id = path_parts[0]
                except (ValueError, AttributeError):
                    pass
            elif xref_str and '/extracted_assets/' in src:
                # Extract image ID from path
                # Format: /extracted_assets/<session_id>/images/page0_img0.png
                try:
                    filename = os.path.basename(src)
                    xref_int = int(xref_str)
                    img_refs[xref_int] = filename
                    
                    # Extract session_id
                    if not found_session_id:
                        parts = src.split('/extracted_assets/')
                        if len(parts) > 1:
                            path_parts = parts[1].split('/')
                            if len(path_parts) > 0:
                                found_session_id = path_parts[0]
                except Exception as e:
                    app_logger.debug("Could not parse image path %s: %s", src, e)
        
        return img_refs, found_session_id, local_asset_sources
    
    max_workers = resolve_worker_count(len(sections_data), purpose='general')
    all_local_asset_sources = set()
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_section = {executor.submit(parse_section_images, section): i for i, section in enumerate(sections_data)}
        for future in as_completed(future_to_section):
            # Check for cancellation during image parsing
            if session_id and is_cancelled(session_id):
                app_logger.info(f"Session {session_id}: EPUB generation cancelled during image parsing")
                return jsonify({"error": "Processing cancelled by user"}), 499
            
            try:
                img_refs, found_session_id, local_asset_sources = future.result()
                all_image_refs.update(img_refs)
                all_local_asset_sources.update(local_asset_sources)
                if found_session_id and not session_id_from_html:
                    session_id_from_html = found_session_id
            except Exception as exc:
                app_logger.warning("Section image parsing failed: %s", exc)

    app_logger.info(
        "Prepared EPUB image references: xref_images=%s local_images=%s session_hint=%s",
        len(all_image_refs),
        len(all_local_asset_sources),
        session_id_from_html or "none",
    )
    
    # Extract all images from the extracted_assets folder
    # This ensures we use the color-corrected images saved by ReliableImageExtractor
    def load_image_from_assets(xref_int, img_id, target_session_id=None):
        try:
            # Try to find the image in extracted_assets folder
            # The structure is: extracted_assets/<session_id>/images/<img_id>
            
            if not os.path.exists(EXTRACTED_ASSETS_FOLDER):
                app_logger.warning("Extracted assets folder not found: %s", EXTRACTED_ASSETS_FOLDER)
                return None
            
            # If we have a specific session_id, use it directly
            if target_session_id:
                session_images_dir = os.path.join(EXTRACTED_ASSETS_FOLDER, target_session_id, 'images')
                if os.path.isdir(session_images_dir):
                    img_path = os.path.join(session_images_dir, img_id)
                    if os.path.exists(img_path):
                        # Read the image file
                        with open(img_path, 'rb') as f:
                            img_data = f.read()
                        
                        # Get extension from filename
                        img_ext = os.path.splitext(img_id)[1][1:].lower()
                        if not img_ext:
                            img_ext = 'png'
                        
                        # Determine media type
                        media_type_map = {
                            'png': 'image/png',
                            'jpg': 'image/jpeg',
                            'jpeg': 'image/jpeg',
                            'gif': 'image/gif',
                            'bmp': 'image/bmp',
                            'svg': 'image/svg+xml'
                        }
                        media_type = media_type_map.get(img_ext, 'image/jpeg')
                        img_filename = f'Images/{img_id}'
                        
                        return xref_int, img_data, img_ext, media_type, img_filename
                else:
                    app_logger.debug("Session images folder not found: %s", session_images_dir)
            
            # Fallback: Search through all session folders
            found_path = None
            for session_folder in os.listdir(EXTRACTED_ASSETS_FOLDER):
                session_images_dir = os.path.join(EXTRACTED_ASSETS_FOLDER, session_folder, 'images')
                if os.path.isdir(session_images_dir):
                    img_path = os.path.join(session_images_dir, img_id)
                    if os.path.exists(img_path):
                        found_path = img_path
                        break
            
            if found_path:
                # Read the image file
                with open(found_path, 'rb') as f:
                    img_data = f.read()
                
                # Get extension from filename
                img_ext = os.path.splitext(img_id)[1][1:].lower()
                if not img_ext:
                    img_ext = 'png'
                
                # Determine media type
                media_type_map = {
                    'png': 'image/png',
                    'jpg': 'image/jpeg',
                    'jpeg': 'image/jpeg',
                    'gif': 'image/gif',
                    'bmp': 'image/bmp',
                    'svg': 'image/svg+xml'
                }
                media_type = media_type_map.get(img_ext, 'image/jpeg')
                img_filename = f'Images/{img_id}'
                
                return xref_int, img_data, img_ext, media_type, img_filename
            else:
                app_logger.debug(
                    "Image %s was not found in extracted assets (target_session=%s)",
                    img_id,
                    target_session_id or "any",
                )
                return None
            
        except Exception as e:
            app_logger.warning("Failed to load image %s (xref=%s): %s", img_id, xref_int, e)
            return None
    
    # Parallel image loading from extracted_assets
    # Note: added_image_uids already initialized above (includes cover-image if present)
    if all_image_refs:
        app_logger.info(
            "Loading %s unique extracted images for EPUB packaging with %s workers",
            len(all_image_refs),
            max_workers,
        )
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_xref = {executor.submit(load_image_from_assets, xref, img_id, session_id_from_html): xref 
                            for xref, img_id in all_image_refs.items()}
            for future in as_completed(future_to_xref):
                try:
                    result = future.result()
                except Exception as exc:
                    app_logger.warning("EPUB image load worker failed: %s", exc)
                    result = None
                if result:
                    xref_int, img_data, img_ext, media_type, img_filename = result
                    
                    # Use filename base as UID for images
                    img_id = os.path.basename(img_filename)
                    img_uid = os.path.splitext(img_id)[0]
                    
                    # Ensure we only add each unique image item once to the manifest
                    if img_uid not in added_image_uids:
                        img_item = epub.EpubItem(
                            uid=img_uid,
                            file_name=img_filename,
                            media_type=media_type,
                            content=img_data
                        )
                        book.add_item(img_item)
                        added_image_uids.add(img_uid)
                    
                    embedded_images[xref_int] = img_filename
    
    app_logger.info("Embedded %s extracted images into EPUB manifest", len(embedded_images))
    
    # Process local images referenced by path (new method)
    local_images = {} # path -> filename in epub
    # Process local images referenced by path (new method)
    # This handles images from FastPDFProcessor which use file paths instead of xrefs
    local_images = {} # path -> filename in epub
    app_logger.info(
        "Processing local extracted images from %s sections for EPUB packaging",
        len(sections_data),
    )
    
    import urllib.parse
    
    total_local_images = 0
    for sect_idx, section in enumerate(sections_data):
        soup = BeautifulSoup(section.get('content', ''), 'html.parser')
        images = soup.find_all('img')
        
        if images:
            app_logger.debug("Section %s contains %s local image tags", sect_idx, len(images))
        
        for img in images:
            src = img.get('src', '')
            # If it points to our extracted assets folder
            if '/extracted_assets/' in src:
                try:
                    # 1. Decode URL (handle space as %20 etc)
                    decoded_src = urllib.parse.unquote(src)
                    
                    # 2. Strip query parameters if any
                    if '?' in decoded_src:
                        decoded_src = decoded_src.split('?')[0]
                        
                    # 3. Parse path
                    # Format: .../extracted_assets/<session_id>/images/page0_img0.png
                    if '/extracted_assets/' in decoded_src:
                        parts = decoded_src.split('/extracted_assets/')
                        if len(parts) > 1:
                            rel_path = parts[1] # <session_id>/images/page0_img0.png
                            
                            # 4. Construct full local path safely
                            # rel_path contains forward slashes, need to adapt to OS
                            rel_path_os = rel_path.replace('/', os.sep)
                            local_path = os.path.join(EXTRACTED_ASSETS_FOLDER, rel_path_os)
                            
                            if os.path.exists(local_path):
                                if src not in local_images:
                                    # Generate unique filename for EPUB
                                    img_filename = os.path.basename(local_path)
                                    epub_img_path = f"Images/{img_filename}"
                                    
                                    # Read file content
                                    with open(local_path, 'rb') as f:
                                        img_content = f.read()
                                        
                                    # Add to book
                                    img_ext = os.path.splitext(img_filename)[1][1:].lower()
                                    media_type_map = {
                                        'png': 'image/png',
                                        'jpg': 'image/jpeg',
                                        'jpeg': 'image/jpeg',
                                        'gif': 'image/gif',
                                        'bmp': 'image/bmp',
                                        'webp': 'image/webp',
                                        'svg': 'image/svg+xml'
                                    }
                                    media_type = media_type_map.get(img_ext, 'image/jpeg')
                                    
                                    img_uid = os.path.splitext(img_filename)[0]
                                    # Handle potential collisions
                                    if img_uid in added_image_uids:
                                        # If content is same, reuse? No, safer to rename
                                        img_uid = f"{img_uid}_{len(added_image_uids)}"
                                    
                                    img_item = epub.EpubItem(
                                        uid=img_uid,
                                        file_name=epub_img_path,
                                        media_type=media_type,
                                        content=img_content
                                    )
                                    book.add_item(img_item)
                                    added_image_uids.add(img_uid)
                                    
                                    # Map ORIGINAL src to EPUB path
                                    local_images[src] = epub_img_path
                                    total_local_images += 1
                                    img_size_kb = len(img_content) / 1024
                                    app_logger.debug(
                                        "Embedded local image %s (%.1f KB) -> %s",
                                        img_filename,
                                        img_size_kb,
                                        epub_img_path,
                                    )
                            else:
                                app_logger.debug("Missing local image asset: %s", local_path)
                        else:
                            app_logger.debug("Could not parse local image path from %s", decoded_src)
                except Exception as e:
                    app_logger.warning("Failed to process local image %s: %s", src, e)
    
    app_logger.info("Embedded %s local extracted images into EPUB manifest", total_local_images)
    
    # Collect page anchors for the page-list
    page_mapping = []
    
    # Second pass: build chapters with pre-extracted images
    anchor_index = {}  # token+idx -> chapter file
    used_filenames = set()
    def sanitize_filename(text):
        # Keep alphanumeric, hyphens, and underscores
        sanitized = re.sub(r'[^\w\-\s]', '', text)
        # Replace spaces with underscores
        sanitized = re.sub(r'\s+', '_', sanitized)
        return sanitized.lower()[:50]

    for i, section in enumerate(sections_data):
        # Check for cancellation at the start of each section
        if session_id and is_cancelled(session_id):
            app_logger.info(f"Session {session_id}: EPUB generation cancelled during section {i+1} processing")
            return jsonify({"error": "Processing cancelled by user"}), 499
        
        title = section.get('title', f'Chapter {i+1}')
        
        base_name = sanitize_filename(title)
        # If the base_name is just a number or empty, use 'chapterN'
        if not base_name or base_name.isdigit():
            # If base_name is a number, use that, otherwise use index
            num = base_name if base_name and base_name.isdigit() else str(i + 1)
            base_name = f'chapter{num}'
        
        # Ensure uniqueness
        filename_candidate = f'{base_name}.xhtml'
        counter = 1
        while filename_candidate in used_filenames:
            filename_candidate = f'{base_name}_{counter}.xhtml'
            counter += 1
            
        used_filenames.add(filename_candidate)
        chapter_file = f'Text/{filename_candidate}'

        content = section.get('content', '')
        
        # Parse content to replace figure tags with actual images
        soup = BeautifulSoup(content, 'html.parser')
        
        convert_toc_to_lists(soup)

        # Determine if we are in a subdirectory (Text/) or root
        is_in_subdir = '/' in chapter_file
        rel_prefix = '../' if is_in_subdir else ''

        # Update image references for standalone img tags (not in figure with xref)
        for img in soup.find_all('img'):
            src = img.get('src', '')
            if src in local_images:
                img['src'] = f"{rel_prefix}{local_images[src]}"

        # Find all figure tags with data-xref attribute
        figures = soup.find_all('figure', attrs={'data-xref': True})
        
        for fig_idx, figure in enumerate(figures):
            xref = figure.get('data-xref')
            page_num = figure.get('data-page', '0')
            
            try:
                xref_int = int(xref)
                # Find the img tag inside the figure (might be inside a div.image wrapper)
                img_tag = figure.find('img')
                
                if xref_int in embedded_images and img_tag:
                    # Update the img src to use the EPUB file reference (relative to Text/ folder)
                    img_tag['src'] = f"{rel_prefix}{embedded_images[xref_int]}"
                    # Keep the alt text if present, otherwise set a default
                    if not img_tag.get('alt'):
                        img_tag['alt'] = f'Image from page {int(page_num) + 1}'
                    # Remove data-xref from img (no longer needed)
                    if img_tag.get('data-xref'):
                        del img_tag['data-xref']
                
                # Also check if the img tag has a src that matches a local file we embedded
                if img_tag and img_tag.get('src') in local_images:
                    img_tag['src'] = f"../{local_images[img_tag['src']]}"
                # Handle case where we have xref but need to embed new tag
                elif xref_int in embedded_images:
                    # No img tag found, create one in the figure
                    alt_text = f'Image from page {int(page_num) + 1}'
                    new_img = soup.new_tag('img', src=embedded_images[xref_int], alt=alt_text)
                    
                    # Find or create the image wrapper div
                    img_wrapper = figure.find('div', class_='image')
                    if img_wrapper:
                        img_wrapper.clear()
                        img_wrapper.append(new_img)
                    else:
                        # Insert at beginning of figure
                        figure.insert(0, new_img)
            except Exception as e:
                app_logger.warning("Error replacing figure %s: %s", xref, e)
        
        # Collect footnote target anchors present in this chapter
        # Use clearer filename convention matching reference (optional, but good for standardization)
        # Generate meaningful filename from title

        
        for a in soup.find_all('a'):
            aid = a.get('id') or ''
            if aid.startswith('fn-'):
                # key like fn-1-2
                key = aid
                anchor_index[key] = chapter_file
        
        # Collect page anchors for page-list
        # These are anchors with epub:type="pagebreak" or id starting with "page-"
        for a in soup.find_all('a'):
            is_page_anchor = False
            # Check epub:type (BeautifulSoup might attribute it as 'epub:type')
            if a.get('epub:type') == 'pagebreak':
                is_page_anchor = True
            elif a.get('id', '').startswith('page-'):
                is_page_anchor = True
                
            if is_page_anchor:
                pid = a.get('id')
                if pid:
                    # Get cleaner label
                    label = a.get('aria-label') or a.get_text()
                    if not label:
                        # Extract number from ID page-123
                        label = pid.replace('page-', '')
                    
                    page_mapping.append({
                        'label': label,
                        'href': f"{chapter_file}#{pid}"
                    })

        # Ensure the first h1 has a unique ID for aria-labelledby
        chapter_id = filename_candidate.replace('.xhtml', '')
        
        # Find first h1 and set ID if missing
        first_h1 = soup.find('h1')
        h1_id = None
        if first_h1:
            h1_id = first_h1.get('id')
            if not h1_id:
                h1_id = f"{chapter_id}_h1"
                first_h1['id'] = h1_id
        
        # Convert soup back to HTML
        processed_content = str(soup)
        
        # Calculate CSS Path
        is_in_subdir = '/' in chapter_file
        css_path = '../Styles/styles.css' if is_in_subdir else 'Styles/styles.css'

        # Wrap content in a single section tag with required ARIA attributes
        # Get dynamic attributes based on title and type
        sec_attrs = get_section_attributes(title, section.get('type', ''), chapter_id)
        
        # Build attribute string
        # Use existing h1_id if available for aria-labelledby, otherwise construct one
        aria_label_id = h1_id if h1_id else f"{chapter_id}_h1"
        
        # Check if full_xhtml was provided by frontend to preserve custom tag edits
        full_xhtml = section.get('fullXhtml')
        
        if full_xhtml:
            def p_replacement(m):
                return m.group(1) + "\n" + processed_content + "\n" + m.group(3)
                
            if re.search(r'<section[^>]*>', full_xhtml, re.IGNORECASE):
                full_html = re.sub(r'(<section[^>]*>)(.*?)(</section>)', p_replacement, full_xhtml, flags=re.IGNORECASE | re.DOTALL)
            elif re.search(r'<body[^>]*>', full_xhtml, re.IGNORECASE):
                full_html = re.sub(r'(<body[^>]*>)(.*?)(</body>)', p_replacement, full_xhtml, flags=re.IGNORECASE | re.DOTALL)
            else:
                full_html = full_xhtml
                
            # Ensure CSS path is correct for potential subdirectories
            full_html = full_html.replace('"Styles/styles.css"', f'"{css_path}"')
        else:
            # Construct FULL HTML with specific namespace (fallback)
            full_html = f'''<?xml version='1.0' encoding='utf-8'?>
<!DOCTYPE html>
<html {xmlns_attrs}>
<head>
  <title>{title}</title>
  <link href="{css_path}" rel="stylesheet" type="text/css"/>
</head>
<body>
<section aria-labelledby="{aria_label_id}" epub:type="{sec_attrs['epub:type']}" id="{sec_attrs['id']}" role="{sec_attrs['role']}">
{processed_content}
</section>
</body>
</html>'''

        # Create chapter using EpubItem for full control
        # Note: We must encode content to bytes for EpubItem
        c = epub.EpubItem(uid=chapter_id, file_name=chapter_file, media_type='application/xhtml+xml', content=full_html.encode('utf-8'))
        
        book.add_item(c)
        epub_items.append(c)
        
        # Add to TOC (set title explicitly for TOC usage)
        c.title = title
        book.toc.append(c)

    # Second pass: rewrite footnote reference hrefs to absolute targets with chapter filenames
    # Process chapters in parallel for faster footnote rewriting
    def rewrite_chapter_footnotes(chapter_item):
        soup = BeautifulSoup(chapter_item.content, 'html.parser')
        # Determine current chapter's directory
        is_in_subdir = '/' in chapter_item.file_name
        changed = False
        
        for a in soup.find_all('a'):
            href = a.get('href') or ''
            if href.startswith('#fn-'):
                key = href[1:]  # drop leading '#'
                target_chapter = anchor_index.get(key)
                if target_chapter:
                    # Calculate relative path from current chapter to target chapter
                    if is_in_subdir:
                        if '/' in target_chapter:
                            # Both in Text/
                            rel_target = target_chapter.replace('Text/', '')
                        else:
                            # From Text/ to root
                            rel_target = f'../{target_chapter}'
                    else:
                        if '/' in target_chapter:
                            # From root to Text/
                            rel_target = target_chapter
                        else:
                            # Both in root
                            rel_target = target_chapter
                    
                    a['href'] = f"{rel_target}#{key}"
                    changed = True
        if changed:
            chapter_item.content = str(soup).encode('utf-8')
            return chapter_item.file_name
        return None
    
    rewritten_items = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(rewrite_chapter_footnotes, c) for c in epub_items]
        for future in as_completed(futures):
            result = future.result()
            if result:
                rewritten_items.append(result)

    # Navigation files - EPUB 2 NCX
    book.add_item(epub.EpubNcx())
    
    # Custom EPUB 3 Navigation Document with Page List
    # We construct the HTML manually to ensure it includes the page-list
    nav_content = f'''<?xml version='1.0' encoding='utf-8'?>
<!DOCTYPE html>
<html {xmlns_attrs}>
  <head>
    <title>Navigation</title>
    <meta charset="utf-8"/>
    <link href="Styles/styles.css" rel="stylesheet" type="text/css"/>
  </head>
  <body>
    <nav epub:type="toc" id="toc" role="doc-toc" aria-labelledby="toc-id">
      <h1 id="toc-id">Table of Contents</h1>
      <ol>
'''
    
    # Add TOC items from book.toc (assuming flat list for now based on implementation)
    # Add cover to TOC if present
    if cover_image_data:
        nav_content += f'        <li><a href="Text/{cover_page_name}">Cover</a></li>\n'
    
    for item in book.toc:
        href = None
        title = None
        
        # Check standard properties for EpubItem/EpubHtml
        if hasattr(item, 'file_name'):
            href = item.file_name
        elif hasattr(item, 'href'):
            href = item.href
            
        if hasattr(item, 'title'):
            title = item.title
            
        if href and title:
             nav_content += f'        <li><a href="{href}">{html.escape(title)}</a></li>\n'
    
    nav_content += '''      </ol>
    </nav>
'''

    # Add Landmarks Navigation
    landmarks = []
    
    # 1. Cover
    if cover_image_data:
        landmarks.append({'type': 'cover', 'href': f'Text/{cover_page_name}', 'label': 'Cover'})
    elif len(epub_items) > 0:
        first_item = epub_items[0]
        if 'cover' in first_item.title.lower() or 'copertina' in first_item.title.lower():
            landmarks.append({'type': 'cover', 'href': first_item.file_name, 'label': first_item.title or 'Cover'})
    
    # 2. Start of Content (bodymatter)
    start_index = 0
    if landmarks and landmarks[0]['type'] == 'cover' and len(epub_items) > 1:
        start_index = 1
    if start_index < len(epub_items):
        start_item = epub_items[start_index]
        landmarks.append({'type': 'bodymatter', 'href': start_item.file_name, 'label': start_item.title or 'Start of Content'})

    # 3. Copyright - Search by title
    for item in epub_items:
        if 'copyright' in item.title.lower():
            landmarks.append({'type': 'copyright-page', 'href': item.file_name, 'label': item.title or 'Copyright'})
            break

    if landmarks:
        nav_content += '''    <nav epub:type="landmarks" role="navigation" aria-labelledby="landmarks-id">
      <h1 id="landmarks-id">Navigation</h1>
      <ol>
'''
        for lm in landmarks:
            nav_content += f'        <li><a epub:type="{lm["type"]}" href="{lm["href"]}">{lm["label"]}</a></li>\n'
            
        nav_content += '''      </ol>
    </nav>
'''

    # Add Page List if we found page anchors
    if page_mapping:
        nav_content += '''    <nav epub:type="page-list" role="doc-pagelist" aria-labelledby="pagelist-id">
      <h1 id="pagelist-id">Page List</h1>
      <ol>
'''
        for page in page_mapping:
             nav_content += f'        <li><a href="{page["href"]}">{page["label"]}</a></li>\n'
             
        nav_content += '''      </ol>
    </nav>
'''
    
    nav_content += '''  </body>
</html>'''

    # Create a custom class to handle properties on an EpubItem (raw content)
    # This avoids ebooklib's EpubHtml templating which can cause empty/invalid files for manual XML
    class NavItem(epub.EpubItem):
        def __init__(self, uid=None, file_name=None, media_type=None, content=None, manifest=True):
            super(NavItem, self).__init__(uid, file_name, media_type, content, manifest)
            self.properties = []

    # Create the Nav Item using the custom class
    # Encode content to bytes to ensure it's written exactly as is
    nav_item = NavItem(uid='nav', file_name='nav.xhtml', media_type='application/xhtml+xml', content=nav_content.encode('utf-8'))
    nav_item.properties.append('nav')
    book.add_item(nav_item)
    
    # Spine definition - include our custom nav and cover if present
    if cover_image_data and cover_xhtml_item:
        book.spine = [nav_item, cover_xhtml_item] + epub_items
    else:
        book.spine = [nav_item] + epub_items

    # Add Guide section (EPUB 2 compatibility)
    book.guide = []
    if cover_image_data:
        book.guide.append({'type': 'cover', 'title': 'Cover', 'href': f'Text/{cover_page_name}'})
    elif len(sections_data) > 0:
        cover_title = sections_data[0].get('title', 'Cover Image')
        if not cover_title or cover_title.startswith('000_') or 'Page' in cover_title:
             cover_title = 'Cover Image'
        book.guide.append({'type': 'cover', 'title': cover_title, 'href': epub_items[0].file_name})
    
    # TOC is always present
    book.guide.append({'type': 'toc', 'title': 'Table of Contents', 'href': 'nav.xhtml'})
    
    if len(sections_data) > 1:
        start_title = sections_data[1].get('title', 'Start')
        # If title is placeholder, use requested default
        if not start_title or start_title.startswith('001_') or 'Page' in start_title:
            start_title = 'Start'
        book.guide.append({'type': 'text', 'title': start_title, 'href': epub_items[1].file_name})

    # Save - use ISBN_Title or Title naming convention
    # Build a clean filename from metadata
    isbn = metadata_override.get('identifier') or metadata_override.get('isbnPrint') or metadata_override.get('isbnEbook') or ''
    clean_title = re.sub(r'[^\w\s\-]', '', final_title).strip()
    clean_title = re.sub(r'\s+', '_', clean_title)[:60]
    
    if isbn and isbn.strip():
        clean_isbn = re.sub(r'[^\w\-]', '', isbn.strip())
        output_filename = f"{clean_isbn}_{clean_title}.epub" if clean_title else f"{clean_isbn}.epub"
    elif clean_title:
        output_filename = f"{clean_title}.epub"
    else:
        output_filename = f"output_{uuid.uuid4()}.epub"
    
    output_path = os.path.join(OUTPUT_FOLDER, output_filename)
    epub.write_epub(output_path, book)
    
    # helper to post-process container.xml
    try:
        temp_output = output_path + ".tmp"
        with zipfile.ZipFile(output_path, 'r') as zin:
            with zipfile.ZipFile(temp_output, 'w') as zout:
                for item in zin.infolist():
                    if item.filename == 'META-INF/container.xml':
                        # Read and modify container.xml
                        xml_content = zin.read(item.filename).decode('utf-8')
                        
                        # standardize encoding declaration
                        if not xml_content.strip().startswith('<?xml version="1.0" encoding="utf-8"?>'):
                            xml_content = re.sub(r'<\?xml.*?\?>', '', xml_content).strip()
                            xml_content = '<?xml version="1.0" encoding="utf-8"?>\n' + xml_content
                        
                        # Ensure we write it back as utf-8
                        zout.writestr(item, xml_content.encode('utf-8'))
                    else:
                        zout.writestr(item, zin.read(item.filename))
        
        # Move temp file to overwrite original
        shutil.move(temp_output, output_path)
        app_logger.info("Standardized META-INF/container.xml encoding")
    except Exception as e:
        app_logger.warning(f"Error post-processing container.xml: {e}")
    
    # Close the PDF processor to release file handle
    if pdf_processor:
        try:
            if hasattr(pdf_processor, 'close'):
                pdf_processor.close()
            elif hasattr(pdf_processor, 'doc') and pdf_processor.doc:
                pdf_processor.doc.close()
            # Explicitly delete reference
            pdf_processor = None
        except Exception as e:
            app_logger.warning(f"Error closing PDF processor: {e}")
    
    # Force garbage collection to ensure all file handles are released
    gc.collect()
    
    generation_time = time.time() - start_time
    app_logger.info(f"EPUB generated successfully: '{book_title}'")
    app_logger.info(f"Total images embedded: {len(embedded_images)}")
    app_logger.info(f"Output file: {output_filename}")
    app_logger.info(f"Generation completed in {generation_time:.2f} seconds")
    
    # Log performance metrics using structured format
    log_performance_metric(
        performance_logger,
        'epub_generation_time',
        generation_time,
        's',
        book_title=book_title,
        sections_count=len(sections_data),
        images_count=len(embedded_images),
        output_file=output_filename
    )

    # Upload to S3 if configured
    s3_url = None
    try:
        s3_key = f"pdf-to-epub/{session_id or 'unknown'}/{output_filename}"
        s3_url = _upload_to_s3(output_path, s3_key)
    except Exception as e:
        app_logger.warning(f"S3 upload failed: {e}")
    
    # Update job tracker
    if session_id:
        _track_job(session_id, output_filename, 'completed', 'pdf_to_epub', s3_url=s3_url, output_filename=output_filename)

    return jsonify({
        "download_url": f"/api/download/{output_filename}",
        "download_name": output_filename,
        "s3_url": s3_url,
    })

@app.route('/uploads/<filename>')
def get_upload(filename):
    # Check directly in UPLOAD_FOLDER first
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    if os.path.isfile(filepath):
        return send_file(filepath)
        
    # Search recursively for the filename in case it is in a session subfolder
    for root, _, files in os.walk(UPLOAD_FOLDER):
        if filename in files:
            target_path = os.path.join(root, filename)
            if os.path.isfile(target_path):
                return send_file(target_path)
                
    app_logger.error(f"Upload requested for non-existent file: {filename}")
    return jsonify({"error": "File not found"}), 404

@app.route('/api/download/<filename>')
def download_file(filename):
    """Download generated EPUB or ZIP file"""
    file_path = os.path.join(OUTPUT_FOLDER, filename)
    
    if not os.path.exists(file_path):
        html_path = os.path.join(OUTPUT_HTML_FOLDER, filename)
        if os.path.exists(html_path):
            file_path = html_path
        else:
            app_logger.error(f"Download requested for non-existent file: {filename}")
            return jsonify({"error": "File not found"}), 404
    
    app_logger.info(f"Downloading file: {filename}")
    
    # Extract a cleaner filename (remove UUID prefix if present)
    clean_filename = filename
    if filename.startswith('output_'):
        # Try to use a better name
        if filename.endswith('.zip'):
            clean_filename = 'converted_book.zip'
        else:
            clean_filename = 'converted_book.epub'
    
    mimetype = 'application/zip' if filename.endswith('.zip') else 'application/epub+zip'
    
    return send_file(
        file_path, 
        as_attachment=True,
        download_name=clean_filename,
        mimetype=mimetype
    )

@app.route('/api/generate-html-zip', methods=['POST'])
def generate_html_zip():
    """Generates a ZIP folder with HTML file and local images"""
    import zipfile
    data = request.json
    book_title = data.get('title', 'Converted_Book')
    sections_data = data.get('sections', [])
    session_id = data.get('session_id', None)
    
    single_html_parts = []
    
    export_css = build_export_stylesheet() + '''
.page-break { page-break-after: always; height: 1rem; margin: 2rem 0; border-top: 1px dashed #ccc; }
'''

    html_head = f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{book_title}</title>
    <style>
{export_css}
    </style>
</head>
<body>
'''

    single_html_parts.append(html_head)
    
    for section in sections_data:
        content = extract_body_content_from_xhtml(section.get('fullXhtml')) or section.get('content', '')
        single_html_parts.append(content)
        single_html_parts.append('<div class="page-break"></div>')
        
    single_html_parts.append('</body></html>')
    
    final_html = "\n".join(single_html_parts)
    
    if session_id:
        final_html = final_html.replace(f"/extracted_assets/{session_id}/", "")
    
    clean_title = re.sub(r'[^\w\s\-]', '', book_title).strip()
    clean_title = re.sub(r'\s+', '_', clean_title)[:60] or "html_export"
    
    output_filename = f"{clean_title}.zip"
    output_path = os.path.join(OUTPUT_HTML_FOLDER, output_filename)
    
    html_filename = f"{clean_title}.html"
    
    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(html_filename, final_html)
        
        if session_id:
            session_images_dir = os.path.join(EXTRACTED_ASSETS_FOLDER, session_id, "images")
            if os.path.exists(session_images_dir):
                for img_file in os.listdir(session_images_dir):
                    img_path = os.path.join(session_images_dir, img_file)
                    if os.path.isfile(img_path):
                        zf.write(img_path, f"images/{img_file}")
    
    # Upload to S3 if configured
    s3_url = None
    try:
        s3_key = f"pdf-to-html/{session_id or 'unknown'}/{output_filename}"
        s3_url = _upload_to_s3(output_path, s3_key)
    except Exception as e:
        app_logger.warning(f"S3 upload failed for HTML ZIP: {e}")
    
    # Update job tracker
    if session_id:
        _track_job(session_id, output_filename, 'completed', 'pdf_to_html', s3_url=s3_url, output_filename=output_filename)
    
    return send_file(output_path, as_attachment=True, download_name=output_filename, mimetype='application/zip')

@app.route('/extracted_assets/<path:filename>')
def get_extracted_asset(filename):
    return send_file(os.path.join(EXTRACTED_ASSETS_FOLDER, filename))

@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('static', filename)

@app.route('/api/cancel/<session_id>', methods=['POST'])
def cancel_processing(session_id):
    """Cancel processing for a specific session"""
    app_logger.info(f"Session {session_id}: Cancellation requested")
    cancel_session(session_id)
    
    # Clean up progress queue
    with progress_lock:
        if session_id in progress_queues:
            # Clear the queue
            try:
                while not progress_queues[session_id].empty():
                    progress_queues[session_id].get_nowait()
            except queue.Empty:
                pass
    
    # Clean up processing results
    with results_lock:
        if session_id in processing_results:
            processing_results[session_id] = {
                "status": "cancelled",
                "session_id": session_id
            }
    
    # Schedule cleanup of cancelled session data after 60 seconds
    cleanup_cancelled_session(session_id, delay=60)
    
    return jsonify({"status": "cancelled", "message": "Processing cancellation requested"})

@app.route('/api/progress/<session_id>')
def progress_stream(session_id):
    """Server-Sent Events endpoint for real-time progress updates"""
    def generate():
        while True:
            try:
                # Check if session has progress queue
                with progress_lock:
                    if session_id not in progress_queues:
                        progress_queues[session_id] = queue.Queue()
                    progress_queue = progress_queues[session_id]
                
                # Try to get progress update (non-blocking)
                try:
                    progress_data = progress_queue.get(timeout=1)
                    yield f"data: {json.dumps(progress_data)}\n\n"
                except queue.Empty:
                    # Send heartbeat to keep connection alive
                    yield f"data: {json.dumps({'heartbeat': True})}\n\n"
                    
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"
                break
    
    return Response(generate(), mimetype='text/event-stream')

@app.route('/login')
def login_page():
    # If already logged in, redirect to index
    if session.get('logged_in'):
        return redirect(url_for('index'))
    return send_file('login.html')

@app.route('/api/login', methods=['POST'])
def api_login():
    username = request.form.get('username')
    password = request.form.get('password')
    
    try:
        if os.path.exists('users.json'):
            with open('users.json', 'r') as f:
                users_data = json.load(f)
                users = users_data.get('users', [])
                
            for user in users:
                if user.get('username') == username and user.get('password') == password:
                    session['logged_in'] = True
                    return jsonify({"success": True})
            
            return jsonify({"success": False, "message": "Invalid credentials"}), 401
        else:
            # Fallback for when users.json is missing
            if username == 'admin' and password == 'admin':
                session['logged_in'] = True
                return jsonify({"success": True})
            return jsonify({"success": False, "message": "Invalid credentials"}), 401
    except Exception as e:
        app_logger.warning("Login error: %s", e)
        return jsonify({"success": False, "message": "Login error"}), 500

@app.route('/api/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login_page'))

@app.route('/')
def index():
    if not session.get('logged_in'):
        return redirect(url_for('login_page'))
    return send_file('index.html')

def check_yolo_status():
    """Check if YOLO model is installed and if weights are resolved."""
    try:
        from logics.pdf_tools.model_paths import resolve_doclayout_yolo_weight_path
        from doclayout_yolo import YOLOv10
        weight_path = resolve_doclayout_yolo_weight_path()
        if weight_path:
            return True, "Available"
        else:
            return False, "Weights missing (doclayout_yolo_docstructbench_imgsz1024.pt)"
    except ImportError:
        return False, "doclayout-yolo package is not installed in the python environment"
    except Exception as e:
        return False, f"Error initializing YOLO: {str(e)}"

@app.route('/health')
def health():
    """Health check endpoint for load balancers and monitoring"""
    yolo_ok, yolo_msg = check_yolo_status()
    return jsonify({
        "status": "healthy",
        "service": "PDF to EPUB Converter",
        "version": "9.0",
        "timestamp": datetime.now().isoformat(),
        "yolo_available": yolo_ok,
        "yolo_message": yolo_msg
    }), 200

@app.route('/favicon.ico')
def favicon():
    return '', 204

if __name__ == '__main__':
    from waitress import serve

    # ── YOLO Model Diagnostics (visible in `docker logs` on EC2) ──────────────
    app_logger.info("=" * 60)
    app_logger.info("DocLayout-YOLO startup diagnostics")
    try:
        from logics.pdf_tools.model_paths import (
            resolve_doclayout_yolo_weight_path,
            describe_doclayout_yolo_candidates,
        )
        weight_path = resolve_doclayout_yolo_weight_path()
        if weight_path:
            weight_size_mb = os.path.getsize(weight_path) / 1_000_000
            app_logger.info(f"  [OK] YOLO weights found: {weight_path} ({weight_size_mb:.1f} MB)")
        else:
            app_logger.warning("  [WARN] No valid YOLO weights found — will use heuristic fallback")
            app_logger.warning(f"  Candidates checked: {describe_doclayout_yolo_candidates()}")
            app_logger.warning("  → To fix: set YOLO_ALLOW_DOWNLOAD=1 and DOCLAYOUT_YOLO_REPO=juliozhao/DocLayout-YOLO-DocStructBench")
            app_logger.warning("           OR mount the weights file via a Docker volume")
    except Exception as _yolo_diag_err:
        app_logger.warning(f"  [WARN] YOLO diagnostics failed: {_yolo_diag_err}")

    # ── Memory headroom check ─────────────────────────────────────────────────
    try:
        import shutil as _shutil
        total_ram_gb = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9
        app_logger.info(f"  System RAM: {total_ram_gb:.1f} GB")
        if total_ram_gb < 7.5:
            app_logger.warning("  [WARN] Less than 8 GB RAM detected — YOLO inference may OOM.")
            app_logger.warning("         Recommended instance: t3.xlarge (16 GB) or larger.")
    except Exception:
        pass
    app_logger.info("=" * 60)

    # ── Pre-initialize Matplotlib and YOLO in the main thread ─────────────────
    # This prevents thread deadlocks when processing runs in a background thread.
    try:
        import matplotlib.pyplot as plt
        plt.figure()
        plt.close()
        from logics.pdf_tools.YOLOLayoutDetector import YOLOLayoutDetector
    except Exception as e:
        app_logger.warning(f"Pre-initialization warning: {e}")

    app_logger.info("Starting PDF to EPUB Converter")
    app_logger.info("Server configuration:")
    app_logger.info(f"  - Server: Waitress (Production)")
    app_logger.info(f"  - Host: 0.0.0.0")
    app_logger.info(f"  - Port: 7005")
    app_logger.info(f"  - Upload folder: {UPLOAD_FOLDER}")
    app_logger.info(f"  - Output folder: {OUTPUT_FOLDER}")

    try:
        serve(app, host='0.0.0.0', port=7005, threads=8, channel_timeout=600)
    except KeyboardInterrupt:
        app_logger.info("Server shutdown requested by user")
    except Exception as e:
        app_logger.error(f"Server error: {e}", exc_info=True)
    finally:
        app_logger.info("PDF to EPUB Converter stopped")
