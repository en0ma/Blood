#!/bin/sh
# Blood agent alpha installer (M12 #115).
#
# Installs the pinned Blood toolchain (checksum-verified, same pin as
# CI), builds the engine, and installs:
#   $PREFIX/bin/blood-engine   engine binary (serve/request/script/...)
#   $PREFIX/bin/blood-mcp      MCP stdio adapter (Python 3 stdlib)
#   $PREFIX/bin/blood-agent    CLI client (Python 3 stdlib)
#   $PREFIX/share/blood/examples/*.jsonl
#
# Usage: ./install.sh [PREFIX]     (default: ~/.local)
# Run from a Blood checkout. Linux x86_64 only for now (the pinned
# toolchain archive CI uses); other platforms: install Blood v0.0.22
# manually, `blood build`, then copy app + tools/ yourself.
set -eu

PREFIX="${1:-$HOME/.local}"
VER="0.0.22"
ARCHIVE="blood-$VER-linux-x86_64.tar.gz"
BASE="https://github.com/anomalyco/blood/releases/download/v$VER"
ROOT="$(cd "$(dirname "$0")" && pwd)"

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) ;;
  *) echo "install.sh: only Linux x86_64 is wired up; see header" >&2; exit 1 ;;
esac
command -v clang >/dev/null || { echo "install.sh: clang 16+ required" >&2; exit 1; }
command -v python3 >/dev/null || { echo "install.sh: python3 required for adapters" >&2; exit 1; }
[ -f "$ROOT/package.blood" ] || { echo "install.sh: run from a Blood checkout" >&2; exit 1; }

TOOLCHAIN="$PREFIX/share/blood/toolchain-$VER"
if [ ! -x "$TOOLCHAIN/blood" ]; then
  mkdir -p "$PREFIX/share/blood"
  TMP="$(mktemp -d "$PREFIX/share/blood/.install.XXXXXX")"
  trap 'rm -rf "$TMP"' EXIT
  echo "downloading Blood v$VER toolchain..."
  curl -fsSL "$BASE/$ARCHIVE" -o "$TMP/$ARCHIVE"
  curl -fsSL "$BASE/SHA256SUMS.txt" -o "$TMP/SHA256SUMS.txt"
  grep "  $ARCHIVE\$" "$TMP/SHA256SUMS.txt" > "$TMP/archive.sha256"
  (cd "$TMP" && sha256sum -c archive.sha256)
  mkdir -p "$TOOLCHAIN"
  tar -xzf "$TMP/$ARCHIVE" -C "$TOOLCHAIN"
fi
"$TOOLCHAIN/blood" --version

echo "building engine..."
(cd "$ROOT" && "$TOOLCHAIN/blood" build)

mkdir -p "$PREFIX/bin" "$PREFIX/share/blood/examples"
install -m 755 "$ROOT/app" "$PREFIX/bin/blood-engine"
install -m 755 "$ROOT/tools/blood_mcp.py" "$PREFIX/bin/blood-mcp"
install -m 755 "$ROOT/tools/blood_agent.py" "$PREFIX/bin/blood-agent"
# blood-agent imports blood_mcp from its own directory; keep a copy beside it.
install -m 644 "$ROOT/tools/blood_mcp.py" "$PREFIX/bin/blood_mcp.py"
install -m 755 "$ROOT/tools/blood_http.py" "$PREFIX/bin/blood-http"
install -m 644 "$ROOT/tools/blood_http.py" "$PREFIX/bin/blood_http.py"
cp "$ROOT"/examples/*.jsonl "$PREFIX/share/blood/examples/"

echo
echo "installed:"
echo "  $PREFIX/bin/blood-engine   (try: blood-engine discover)"
echo "  $PREFIX/bin/blood-mcp      (MCP stdio server)"
echo "  $PREFIX/bin/blood-agent    (try: blood-agent script $PREFIX/share/blood/examples/district.jsonl)"
echo "  $PREFIX/bin/blood-http     (authenticated HTTP; needs BLOOD_HTTP_TOKEN)"
echo
echo "MCP client config snippet:"
cat <<EOF
{
  "mcpServers": {
    "blood": { "command": "$PREFIX/bin/blood-mcp" }
  }
}
EOF
echo
echo "Or drive it directly:"
echo "  printf '%s\\n' '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"protocol.discover\"}' | $PREFIX/bin/blood-engine serve"
