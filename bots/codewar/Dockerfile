FROM python:3.12-slim
WORKDIR /app
COPY sdk.py .
COPY bots/__init__.py bots/
COPY bots/codewar/*.py bots/codewar/
COPY bots/codewar/LICENSE bots/codewar/
USER 65534:65534
ENTRYPOINT ["python","-B","-u","-m","bots.codewar"]
