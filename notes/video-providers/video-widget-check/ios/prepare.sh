#!/bin/sh
# Copy the check app and the iOS wheels here, ready for kivyforge.
# Usage: ./prepare.sh <wheelhouse-prefix> <audio-notes checkout> <Kivy checkout>
# The signing table and the icon come from the audio notes' ios-check app.
set -e
cd "$(dirname "$0")"
audio=$2/notes/audio-providers/ios-check
rm -rf src wheels
mkdir -p src wheels assets
cp ../src/main.py src/
cp -R ../src/clips src/clips
cp "$3/examples/widgets/cityCC0.mp4" src/clips/
cp "$1"-*/kivy-*.whl wheels/
cp "$audio/assets/icon-ios.png" assets/
version=$(ls wheels | head -1 | cut -d- -f2)
sed -e 's/^name = .*/name = "video-widget-check"/' \
    -e 's/^display_name = .*/display_name = "Video Widget Check"/' \
    -e 's/^bundle_id = .*/bundle_id = "org.kivy.video-widget-check"/' \
    -e "s/\"kivy==.*\"/\"kivy==$version\"/" \
    -e '/"pytest"/d' "$audio/pyproject.toml" > pyproject.toml
grep -E 'name|kivy==' pyproject.toml
ls wheels src/clips
