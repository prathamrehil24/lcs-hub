
## Project Overview

This project is a **PDF to EPUB converter** web application, built primarily with Python (Flask backend) and supporting tools for PDF parsing, semantic analysis, and EPUB generation. It provides a web interface for users to upload PDF files, processes them to extract structured content, and outputs high-quality EPUB files with semantic HTML, images, and sectioning.

---

## Main Components

### 1. **app.py**
- **Role:** Main application entry point (Flask server).
- **Responsibilities:**
  - Handles HTTP API endpoints for uploading PDFs, checking processing status, and language support.
  - Manages session, progress tracking, and cancellation.
  - Orchestrates PDF processing using processors from pdf_tools.
  - Converts extracted content into structured sections for EPUB output.
  - Handles error reporting and logging.

### 2. **logics/pdf_tools/**
- **Role:** Core PDF processing logic.
- **Key Files:**
  - **SemanticPDFProcessor.py:** Original semantic HTML extractor.
  - **EnhancedPDFProcessor.py:** Advanced processor with better table/image detection.
  - **FastPDFProcessor.py:** Fast, PyMuPDF-only processor for quick extraction.
  - **LanguageSupport.py:** Language detection and dehyphenation support.
  - **Other modules:** Font analysis, layout detection, image extraction, etc.

### 3. **logging_config.py**
- **Role:** Centralized logging setup.
- **Responsibilities:** Configures loggers for app, processing, and performance metrics. Suppresses noisy third-party logs.

### 4. **requirements.txt**
- **Role:** Python dependencies.
- **Key Libraries:** Flask, PyMuPDF, ebooklib, BeautifulSoup, Pillow, TQDM, PyTorch, etc.

### 5. **Dockerfile & docker-compose.yml**
- **Role:** Containerization and deployment.
- **Dockerfile:** Builds a minimal Python 3.11 image, installs system and Python dependencies, sets up directories, exposes port 7005.
- **docker-compose.yml:** Defines the service, mounts volumes for uploads/outputs, sets environment variables, and manages networking.

### 6. **Frontend Files**
- **index.html, dashboard.html, login.html, pdf-to-html.html:** Web UI for user interaction.
- **static/assets, static/css, static/js:** Static resources (Tailwind CSS, JS icons, etc.).

### 7. **Data & Output Folders**
- **uploads/**: Temporary storage for uploaded PDFs.
- **outputs/**: Final EPUB files.
- **extracted_assets/**: Extracted images and assets per session.
- **output_html/**: Intermediate HTML output.

---

## Workflow

### 1. **User Uploads PDF**
- User accesses the web UI and uploads a PDF file.
- The file is saved to uploads and a background processing thread is started.

### 2. **PDF Processing**
- The backend selects the appropriate processor (`FastPDFProcessor` for speed, `EnhancedPDFProcessor` for accuracy).
- The processor:
  - Extracts text, images, and layout from each page.
  - Merges paragraphs, detects headings, and splits content into logical sections.
  - Handles language-specific dehyphenation and semantic tagging if enabled.
  - Saves extracted images to extracted_assets.

### 3. **Progress & Status**
- Progress is tracked per session and can be polled via the API.
- Users can cancel processing if needed.

### 4. **Section Suggestion**
- The app analyzes extracted HTML to suggest logical sections (chapters, front matter, etc.) using heading detection and multilingual keyword analysis.

### 5. **EPUB Generation**
- The structured content and assets are compiled into an EPUB file using `ebooklib`.
- The EPUB is saved to outputs with a unique filename.

### 6. **Download**
- The user is notified when processing is complete and can download the EPUB.

---

## Data Flow Diagram

```mermaid
flowchart TD
    A[User Uploads PDF] --> B[Flask API /api/upload]
    B --> C[Save to uploads/]
    C --> D[Start Processing Thread]
    D --> E[PDF Processor (logics/pdf_tools)]
    E --> F[Extract Text, Images, Structure]
    F --> G[Save Images to extracted_assets/]
    F --> H[Suggest Sections]
    H --> I[Generate EPUB (ebooklib)]
    I --> J[Save to outputs/]
    J --> K[User Downloads EPUB]
    D --> L[Progress Tracking]
    L --> M[User Polls /api/status]
```

---

## Key Technologies

- **Flask:** Web server and API.
- **PyMuPDF:** PDF parsing and rendering.
- **ebooklib:** EPUB creation.
- **BeautifulSoup:** HTML parsing and manipulation.
- **Docker:** Containerization for deployment.
- **Tailwind CSS:** Frontend styling.

---

## Extensibility

- **Processors** in pdf_tools can be extended for new PDF features or improved extraction.
- **LanguageSupport** allows adding new languages for dehyphenation.
- **Frontend** can be customized for new workflows or user roles.

---
