#!/bin/zsh

set -euo pipefail
export COPYFILE_DISABLE=1

usage() {
  cat <<'EOF'
Usage: ./build_mac_app.sh [--arch x64|arm64]

Examples:
  ./build_mac_app.sh --arch x64
  ./build_mac_app.sh --arch arm64
EOF
}

normalize_arch() {
  case "${1:l}" in
    x64|intel|x86_64)
      echo "x64"
      ;;
    arm64|apple-silicon|aarch64)
      echo "arm64"
      ;;
    *)
      return 1
      ;;
  esac
}

detect_default_arch() {
  case "$(uname -m)" in
    x86_64|i386)
      echo "x64"
      ;;
    arm64|arm64e)
      echo "arm64"
      ;;
    *)
      echo "Unsupported host architecture: $(uname -m)" >&2
      exit 1
      ;;
  esac
}

TARGET_ARCH_INPUT="${TARGET_ARCH:-}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --arch)
      [[ $# -ge 2 ]] || {
        echo "--arch requires a value" >&2
        usage >&2
        exit 1
      }
      TARGET_ARCH_INPUT="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ -n "$TARGET_ARCH_INPUT" ]]; then
  TARGET_ARCH="$(normalize_arch "$TARGET_ARCH_INPUT")" || {
    echo "Unsupported target architecture: $TARGET_ARCH_INPUT" >&2
    usage >&2
    exit 1
  }
else
  TARGET_ARCH="$(detect_default_arch)"
fi

case "$TARGET_ARCH" in
  x64)
    ARCH_LABEL="intel"
    ARCH_SWITCH="x86_64"
    SWIFT_TARGET="x86_64-apple-macos12.0"
    ;;
  arm64)
    ARCH_LABEL="apple-silicon"
    ARCH_SWITCH="arm64"
    SWIFT_TARGET="arm64-apple-macos12.0"
    ;;
esac

ARCH_PREFIX=(arch "-$ARCH_SWITCH")
BASE_PYTHON="${BASE_PYTHON:-/usr/bin/python3}"
ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="WeChatPdfExporter"
DIST_DIR="$ROOT_DIR/dist"
APP_BUNDLE="$DIST_DIR/$APP_NAME.app"
ZIP_PATH="$DIST_DIR/$APP_NAME-mac-$ARCH_LABEL.zip"
CONTENTS_DIR="$APP_BUNDLE/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
RESOURCES_DIR="$CONTENTS_DIR/Resources"
RUNTIME_DIR="$RESOURCES_DIR/runtime"
BUILD_DIR="$ROOT_DIR/build/native-app/$TARGET_ARCH"
ICONSET_DIR="$BUILD_DIR/AppIcon.iconset"
ICON_MASTER="$BUILD_DIR/app-icon-master.png"
ICON_ICNS="$BUILD_DIR/AppIcon.icns"
BUILD_VENV="$(mktemp -d "${TMPDIR:-/tmp}/${APP_NAME}-${TARGET_ARCH}-build-venv.XXXXXX")"
PYINSTALLER_SPEC="$ROOT_DIR/packaging/WeChatPdfRuntime.spec"
PYINSTALLER_DIST_DIR="$ROOT_DIR/build/pyinstaller/dist/$TARGET_ARCH"
PYINSTALLER_WORK_DIR="$ROOT_DIR/build/pyinstaller/work/$TARGET_ARCH"
PYINSTALLER_RUNTIME_DIR="$PYINSTALLER_DIST_DIR/WeChatPdfRuntime"

cleanup() {
  [[ -d "$BUILD_VENV" ]] && rm -rf "$BUILD_VENV"
}
trap cleanup EXIT

if ! "${ARCH_PREFIX[@]}" "$BASE_PYTHON" -c 'import platform; print(platform.machine())' >/dev/null 2>&1; then
  if [[ "$TARGET_ARCH" == "x64" ]]; then
    echo "Unable to start an x86_64 Python interpreter. Install Rosetta 2 and try again." >&2
  else
    echo "Unable to start an arm64 Python interpreter with $BASE_PYTHON." >&2
  fi
  exit 1
fi

rm -rf "$APP_BUNDLE" "$ZIP_PATH" "$BUILD_DIR" "$PYINSTALLER_DIST_DIR" "$PYINSTALLER_WORK_DIR"
mkdir -p "$DIST_DIR" "$BUILD_DIR" "$MACOS_DIR" "$RUNTIME_DIR"

echo "Building $APP_NAME for $TARGET_ARCH ($ARCH_LABEL)..."

"${ARCH_PREFIX[@]}" "$BASE_PYTHON" -m venv "$BUILD_VENV"
"${ARCH_PREFIX[@]}" "$BUILD_VENV/bin/python3" -m pip install --upgrade pip setuptools wheel
"${ARCH_PREFIX[@]}" "$BUILD_VENV/bin/python3" -m pip install pyinstaller -r "$ROOT_DIR/requirements.txt"
"${ARCH_PREFIX[@]}" "$BUILD_VENV/bin/python3" "$ROOT_DIR/scripts/generate_app_icon.py" \
  --master "$ICON_MASTER" \
  --iconset "$ICONSET_DIR" \
  --preview "$ROOT_DIR/packaging/logo-preview.png"
/usr/bin/iconutil -c icns "$ICONSET_DIR" -o "$ICON_ICNS"

env PYINSTALLER_TARGET_ARCH="$ARCH_SWITCH" "${ARCH_PREFIX[@]}" \
  "$BUILD_VENV/bin/pyinstaller" \
  --clean \
  --noconfirm \
  --distpath "$PYINSTALLER_DIST_DIR" \
  --workpath "$PYINSTALLER_WORK_DIR" \
  "$PYINSTALLER_SPEC"

if [[ ! -x "$PYINSTALLER_RUNTIME_DIR/WeChatPdfRuntime" ]]; then
  echo "PyInstaller runtime was not created at $PYINSTALLER_RUNTIME_DIR" >&2
  exit 1
fi

cp -R "$PYINSTALLER_RUNTIME_DIR" "$RUNTIME_DIR/"
cp "$ROOT_DIR/packaging/Info.plist" "$CONTENTS_DIR/Info.plist"
cp "$ICON_ICNS" "$RESOURCES_DIR/AppIcon.icns"

"${ARCH_PREFIX[@]}" xcrun swiftc \
  "$ROOT_DIR/Sources/WeChatPdfExporter/main.swift" \
  -parse-as-library \
  -target "$SWIFT_TARGET" \
  -module-cache-path "$BUILD_DIR/swift-module-cache" \
  -framework SwiftUI \
  -framework AppKit \
  -o "$MACOS_DIR/$APP_NAME"

chmod +x "$MACOS_DIR/$APP_NAME"
xattr -cr "$APP_BUNDLE"
if ! codesign --force --deep --sign - "$APP_BUNDLE" >/dev/null 2>&1; then
  echo "Warning: ad-hoc code signing was skipped because macOS metadata prevented signing." >&2
fi
ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$ZIP_PATH"

echo "App bundle created at: $APP_BUNDLE"
echo "Zip package created at: $ZIP_PATH"
