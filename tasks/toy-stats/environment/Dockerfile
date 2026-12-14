FROM python:3.12-slim
RUN useradd -m -u 1000 agent
WORKDIR /app
COPY app/ /app/
RUN chown -R agent:agent /app
