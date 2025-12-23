# Stage 1: Get SonarScanner from official image
FROM sonarsource/sonar-scanner-cli:latest AS sonar

# Stage 2: Lightweight base with Python + Java
FROM python:3.11-slim

# Install tools & Java
RUN apt-get update && apt-get install -y --no-install-recommends \
      default-jdk-headless curl make unzip bash \
      nodejs npm \
    && rm -rf /var/lib/apt/lists/*

# Copy SonarScanner from stage 1
COPY --from=sonar /opt/sonar-scanner /opt/sonar-scanner

ENV PATH="/opt/sonar-scanner/bin:${PATH}"
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64

WORKDIR /app
COPY . /app

# Install Python tools
RUN pip install --no-cache-dir \
    black ruff coverage pytest pytest-cov requests-mock rich