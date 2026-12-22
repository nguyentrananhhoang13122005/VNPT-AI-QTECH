# Development image. The official private-round entry point still needs confirmation.
FROM python:3.13-slim
WORKDIR /opt/qtech
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY harness ./harness
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/qtech LITELLM_LOCAL_MODEL_COST_MAP=True
CMD ["python","-c","from harness.agent import BaselineAgent; print(BaselineAgent.import_path())"]
