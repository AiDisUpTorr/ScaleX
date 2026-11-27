FROM python:3.11-slim
WORKDIR /app
COPY requiements.txt .
RUN pip install --no-cache-dir -r requiements.txt
COPY . .
CMD ["streamlit", "run", "loaner.py", "--server.port=8501", "--server.address=0.0.0.0"]