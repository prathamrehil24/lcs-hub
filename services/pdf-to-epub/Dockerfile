# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    enchant-2 \
    libenchant-2-2 \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements file
COPY requirements.txt .

# Install CPU-only PyTorch first to reduce image size and build time
# This usually prevents "EOF" errors during Docker export due to massive layer sizes
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu

# Install remaining Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code first so the model file is available before runtime
COPY . .



RUN mkdir -p uploads outputs extracted_assets output_html/images

# Expose port
EXPOSE 7005

# Set environment variables
ENV FLASK_APP=app.py
ENV PYTHONUNBUFFERED=1
ENV YOLO_ALLOW_DOWNLOAD=0


# Run the application
CMD ["python", "app.py"]
