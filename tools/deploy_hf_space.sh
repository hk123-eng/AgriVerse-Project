#!/bin/sh
# Deploy the committed version of AgriVerse to a Hugging Face Space (Docker SDK).
#
#   sh tools/deploy_hf_space.sh <hf-username>/<space-name>
#
# Before running: create the Space on huggingface.co (SDK: Docker), and add the secret JWT_SECRET
# (32+ random characters) under the Space's Settings -> Variables and secrets. Git asks for your Hugging Face
# username and an access token with write permission when it pushes.
set -e
SPACE="$1"
[ -n "$SPACE" ] || { echo "usage: sh tools/deploy_hf_space.sh <hf-username>/<space-name>"; exit 1; }
ROOT="$(git rev-parse --show-toplevel)"
WORK="$(mktemp -d)"
git -C "$ROOT" archive HEAD | tar -x -C "$WORK"

# Hugging Face reads the Space settings from the YAML header of README.md
{
  printf -- '---\ntitle: AgriVerse\nemoji: 🌱\ncolorFrom: green\ncolorTo: yellow\nsdk: docker\napp_port: 7860\npinned: false\n---\n\n'
  cat "$WORK/README.md"
} > "$WORK/README.tmp" && mv "$WORK/README.tmp" "$WORK/README.md"
rm -rf "$WORK/docs"   # reports and screenshots are not needed to run the app

cd "$WORK"
git init -q -b main
git add -A
git -c user.name="$(git -C "$ROOT" config user.name)" -c user.email="$(git -C "$ROOT" config user.email)" \
  commit -q -m "Deploy AgriVerse"
git push --force "https://huggingface.co/spaces/$SPACE" main
echo "Pushed. Build progress: https://huggingface.co/spaces/$SPACE"
