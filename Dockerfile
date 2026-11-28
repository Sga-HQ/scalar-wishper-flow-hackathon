FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY civic_agent/ ./civic_agent/
COPY voice_client/ ./voice_client/
COPY ui_preview/dist/ ./ui_preview/dist/
COPY voice_server.py run_agent.py ./
RUN useradd --create-home civic
USER civic
ENV HOST=0.0.0.0 PORT=3000
EXPOSE 3000
CMD ["python", "run_agent.py", "voice", "--host", "0.0.0.0", "--port", "3000"]
