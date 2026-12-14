#!/bin/bash

set -euo pipefail

CYBERCHEF_VERSION="v11.7.0"
CYBERCHEF_URL="https://github.com/gchq/CyberChef/releases/download/${CYBERCHEF_VERSION}/CyberChef_2380912b8dc8bff57db7bee5826f03ce1ea9cbba.zip"
CYBERCHEF_HTML="./static/cyberchef/CyberChef_${CYBERCHEF_VERSION}.html"

if [ ! -f "${CYBERCHEF_HTML}" ]; then
  echo "Downloading CyberChef"
  rm -rf static/cyberchef/*
  mkdir -p static/cyberchef
  curl -L "${CYBERCHEF_URL}" -o cyberchef.zip
  unzip cyberchef.zip -d static/cyberchef
  rm cyberchef.zip
  cp static/cyberchef/CyberChef_${CYBERCHEF_VERSION}.html static/cyberchef/CyberChef.html
else
  echo "CyberChef already exists. Skipping download."
fi
