# The hosted check-and-monitor demo: built from the context that build_context.py stages, not
# from the repository root. Typed questions stay off unless SKILLC_ALLOW_MODEL_CALLS=1 is set on
# the container app (see README.md); it is not set here on purpose.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SKILLC_DEMO_HOSTED=1 PORT=8000
# Packages come only from the Microsoft feed proxy, at pinned versions.
RUN PIP_INDEX_URL=https://packagefeedproxy.microsoft.io/pypi/simple/ pip install --no-cache-dir "z3-solver==5.1.0.0" "pyyaml==6.0.2"
WORKDIR /app
COPY app/ /app/
RUN useradd --system --uid 10001 demo
USER 10001
EXPOSE 8000
CMD ["python", "demo/skillc-check-and-monitor/app.py"]
