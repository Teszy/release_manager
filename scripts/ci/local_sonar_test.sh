#!/bin/bash
set -e

IMAGE_NAME=${DOCKER_IMAGE:-release-manager:latest}

# ----------------------------
# Step 0: Set required env variables
# ----------------------------
export $(grep -v '^#' .env | xargs)

# ----------------------------
# Step 1: Run workflow locally with act
# ----------------------------
echo "Running local Sonar workflow with act using docker image: $IMAGE_NAME ..."
act workflow_dispatch \
  -W .github/workflows/sonar.yml \
  -s LOCAL_RUN=true \
  -P ubuntu-latest=$IMAGE_NAME \
  -s GITHUB_TOKEN=${ACT_GH_TOKEN} \
  --pull=false

echo "✅ Local Sonar workflow test complete!"