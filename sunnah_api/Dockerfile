FROM python:3.12-slim
WORKDIR /app
COPY . /app
RUN chmod +x entrypoint.sh && mkdir -p data
EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
