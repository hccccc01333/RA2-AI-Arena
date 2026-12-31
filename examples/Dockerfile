FROM python:3.12-slim
WORKDIR /app
COPY sdk.py /app/
COPY bots/__init__.py bots/starter.py /app/bots/
USER 65534:65534
ENTRYPOINT ["python","-B","-u","-m","bots.starter","spear"]