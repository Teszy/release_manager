#!/bin/bash
set -e

IMAGE_NAME=${DOCKER_IMAGE:-release-manager:latest}

# ----------------------------
# Step 1: Start DevPI server
# ----------------------------
echo "Starting DevPI container..."
docker rm -f devpi-server || true
docker run -d --name devpi-server \
  -e DEVPI_PASSWORD=localtest123 \
  -p 3141:3141 \
  jonasal/devpi-server

# ----------------------------
# Step 1b: Wait for DevPI server to be ready
# ----------------------------
echo "Waiting for DevPI to start..."
RETRIES=10
until curl -s http://localhost:3141/+api > /dev/null || [ $RETRIES -eq 0 ]; do
    echo "Waiting for DevPI server to be ready..."
    sleep 2
    RETRIES=$((RETRIES - 1))
done
if [ $RETRIES -eq 0 ]; then
    echo "DevPI server did not start in time."
    exit 1
fi

# ----------------------------
# Step 2: Run GitHub Actions locally with act
# ----------------------------
echo "Running workflow with act using docker image: $IMAGE_NAME ..."
act push \
  -e .github/workflows/event.json \
  -P ubuntu-latest=$IMAGE_NAME \
  -s LOCAL_PYPI_URL=http://host.docker.internal:3141 \
  -s PYPI_REPOSITORY_URL=https://upload.pypi.org/legacy/ \
  -s PYPI_API_TOKEN=fake_token \
  --pull=false

# ----------------------------
# Step 3: Clean up DevPI container
# ----------------------------
echo "Cleaning up DevPI container..."
docker rm -f devpi-server || true

echo "✅ Local DevPI workflow test complete!"