#!/usr/bin/env bash
# Download the AMI ES2004a meeting audio and its manual annotations into this folder.
# The AMI Meeting Corpus is released under CC BY 4.0 (https://groups.inf.ed.ac.uk/ami/corpus/).
# Nothing downloaded here is committed: audio, annotations and derived files are git-ignored.
set -euo pipefail
cd "$(dirname "$0")"

AUDIO_URL="https://groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/ES2004a/audio/ES2004a.Mix-Headset.wav"
ANNOT_URL="https://groups.inf.ed.ac.uk/ami/AMICorpusAnnotations/ami_public_manual_1.6.2.zip"

if [ ! -f ES2004a.Mix-Headset.wav ]; then
  echo "Downloading ES2004a mix-headset audio..."
  curl -fL --retry 3 -o ES2004a.Mix-Headset.wav "$AUDIO_URL"
fi

if [ ! -d words ] || [ ! -d segments ]; then
  echo "Downloading AMI manual annotations..."
  curl -fL --retry 3 -o ami_public_manual_1.6.2.zip "$ANNOT_URL"
  unzip -q -o ami_public_manual_1.6.2.zip 'words/ES2004a.*' 'segments/ES2004a.*' 'LICENCE.txt'
fi

echo "Done. Next: python3 prep.py"
