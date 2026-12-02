# The hosted check-and-monitor demo: built from the context that build_context.py stages, not
# from the repository root. No model is called unless real runs are switched on with
# SKILLC_DEMO_REAL_RUNS=1, SKILLC_ALLOW_MODEL_CALLS=1 and AZURE_OPENAI_ENDPOINT on the container
# app (see README.md); none of them is set here on purpose.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SKILLC_DEMO_HOSTED=1 PORT=8000
# Packages come only from the Microsoft feed proxy, at pinned versions.
RUN PIP_INDEX_URL=https://packagefeedproxy.microsoft.io/pypi/simple/ pip install --no-cache-dir "z3-solver==5.1.0.0" "pyyaml==6.0.2"
WORKDIR /app
COPY app/ /app/
RUN useradd --system --uid 10001 demo
USER 10001
# Prove the POSIX path of a real run with a stub in place of the model (no model, no network):
# the build fails unless both scenarios behave and nothing of the runs is left behind.
RUN python demo/skillc-check-and-monitor/selfcheck.py
EXPOSE 8000
CMD ["python", "demo/skillc-check-and-monitor/app.py"]
