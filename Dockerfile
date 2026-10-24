# AgriVerse container (used for the Hugging Face Spaces deployment; works with any Docker host).
FROM python:3.11-slim

# OpenCV needs these system libraries
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs the container as user 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH PYTHONUNBUFFERED=1 \
    APP_ENV=prod HF_HOME=/home/user/.cache/huggingface PORT=7860
WORKDIR /home/user/app

# CPU-only PyTorch first (the default wheels pull in large CUDA libraries), then the rest
COPY --chown=user backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir --user torch==2.4.1 torchvision==0.19.1 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir --user -r backend/requirements.txt

COPY --chown=user backend backend
COPY --chown=user frontend frontend

# Download the disease model at build time so the first plant check is fast
RUN python -c "from app.config import PLANT_DISEASE_MODEL as m; from transformers import AutoImageProcessor, AutoModelForImageClassification as M; AutoImageProcessor.from_pretrained(m); M.from_pretrained(m)" \
    || echo "model will be downloaded on first use"

EXPOSE 7860
CMD ["sh", "backend/start.sh"]
