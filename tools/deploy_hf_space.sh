#!/bin/sh
# Deploy the committed version of AgriVerse to a Hugging Face Space.
#
#   sh tools/deploy_hf_space.sh <hf-username>/<space-name>            # Gradio SDK (works on free accounts)
#   sh tools/deploy_hf_space.sh <hf-username>/<space-name> --docker   # Docker SDK (uses the Dockerfile)
#
# Git asks for your Hugging Face username and an access token with write permission when it pushes.
# Optional Space secrets: JWT_SECRET (generated at start-up if missing), OFFICER_PASSWORD (creates officer_pune).
set -e
SPACE="$1"
MODE="${2:-}"
[ -n "$SPACE" ] || { echo "usage: sh tools/deploy_hf_space.sh <hf-username>/<space-name> [--docker]"; exit 1; }
ROOT="$(git rev-parse --show-toplevel)"
WORK="$(mktemp -d)"
git -C "$ROOT" archive HEAD | tar -x -C "$WORK"
# Only what the app needs to run: reports, screenshots and the training experiments (with their chart images) stay out.
rm -rf "$WORK/docs" "$WORK/backend/ml_training"
find "$WORK" \( -name "*.db" -o -name "*.db.bak-*" -o -name "*.sqlite*" \) -exec rm -f {} +   # never ship user data

if [ "$MODE" = "--docker" ]; then
  HEADER='---\ntitle: AgriVerse\nemoji: 🌱\ncolorFrom: green\ncolorTo: yellow\nsdk: docker\napp_port: 7860\npinned: false\n---\n\n'
else
  # Gradio SDK: the Space installs requirements.txt and packages.txt, then runs app.py (which starts FastAPI on 7860)
  HEADER='---\ntitle: AgriVerse\nemoji: 🌱\ncolorFrom: green\ncolorTo: yellow\nsdk: gradio\nsdk_version: 4.44.1\npython_version: "3.11"\napp_file: app.py\npinned: false\n---\n\n'
  rm -f "$WORK/Dockerfile"
  # CPU-only PyTorch: the default Linux wheels pull in about 2 GB of CUDA libraries
  { echo "--extra-index-url https://download.pytorch.org/whl/cpu"
    sed -e 's/^torch==\([0-9.]*\)/torch==\1+cpu/' -e 's/^torchvision==\([0-9.]*\)/torchvision==\1+cpu/' \
      "$WORK/backend/requirements.txt"; } > "$WORK/requirements.txt"
  printf 'libgl1\nlibglib2.0-0\n' > "$WORK/packages.txt"
fi
{ printf -- "$HEADER"; cat "$WORK/README.md"; } > "$WORK/README.tmp" && mv "$WORK/README.tmp" "$WORK/README.md"

cd "$WORK"
git init -q -b main
# Hugging Face accepts binary files only through Git LFS: the trained crop model and the image reference vectors
git lfs install --local >/dev/null
git lfs track "*.joblib" "*.npz" "*.png" "*.jpg" "*.ico" "*.pdf" >/dev/null
git add .gitattributes
git add -A
git -c user.name="$(git -C "$ROOT" config user.name)" -c user.email="$(git -C "$ROOT" config user.email)" \
  commit -q -m "Deploy AgriVerse"
git push --force "https://huggingface.co/spaces/$SPACE" main
echo "Pushed. Build progress: https://huggingface.co/spaces/$SPACE"
