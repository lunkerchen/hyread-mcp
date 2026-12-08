#!/usr/bin/env bash
# tw-ebook-mcp installer — sets up the MCP server for Hermes Agent.
# 用法：./install.sh [--no-hyread]
#   --no-hyread：不下載 Camoufox 瀏覽器（約 1.3GB）；HyRead 之外的四個平台照常可用，HyRead 查詢會回報錯誤。
set -euo pipefail

WITH_HYREAD=1
for arg in "$@"; do
  case "$arg" in
    --no-hyread) WITH_HYREAD=0 ;;
    *) echo "未知參數: $arg（可用：--no-hyread）" >&2; exit 2 ;;
  esac
done

MCP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$MCP_DIR/.venv"
CAMOUFOX_VER="158.0.1-beta.41"  # 與 requirements.txt 鎖定的 playwright 一起實測過的版本

echo "==> 1/4 Creating venv"
uv venv "$VENV_DIR" --python 3.12 2>/dev/null || python3 -m venv "$VENV_DIR"

echo "==> 2/4 Installing dependencies"
uv pip install --python "$VENV_DIR/bin/python" -r "$MCP_DIR/requirements.txt" 2>/dev/null \
  || "$VENV_DIR/bin/pip" install -r "$MCP_DIR/requirements.txt"

if [ "$WITH_HYREAD" = 1 ]; then
  # detect macOS architecture (Apple Silicon vs Intel)
  # sha256 取自 GitHub release 的 asset digest；升 CAMOUFOX_VER 時要一起換：
  #   gh api repos/daijro/camoufox/releases/tags/v<版本> --jq '.assets[] | [.name,.digest] | @tsv'
  case "$(uname -m)" in
    arm64)  CAMOUFOX_ARCH="arm64";  CAMOUFOX_SHA256="9038f86d666c9780b6fff199d488737b8596c01f24e3e517845a0ecfb0cf8add" ;;
    x86_64) CAMOUFOX_ARCH="x86_64"; CAMOUFOX_SHA256="1afd6caa1e82caa41a4f56d8519f673e36b0835700b1c9c904e78a84c5711f3a" ;;
    *) echo "❌ 不支援的架構: $(uname -m)（僅支援 macOS arm64 / x86_64）"; exit 1 ;;
  esac
  CAMOUFOX_ZIP_URL="https://github.com/daijro/camoufox/releases/download/v${CAMOUFOX_VER}/camoufox-${CAMOUFOX_VER}-mac.${CAMOUFOX_ARCH}.zip"

  echo "==> 偵測架構: ${CAMOUFOX_ARCH}"

  echo "==> 3/4 Downloading Camoufox browser ($CAMOUFOX_VER, ~1.3GB)"
  CAMOUFOX_CACHE="$HOME/Library/Caches/camoufox"
  VDIR="$CAMOUFOX_CACHE/browsers/official/${CAMOUFOX_VER}-00000000"
  if [ ! -d "$VDIR/Camoufox.app" ]; then
    mkdir -p "$VDIR"
    TMP_ZIP="$(mktemp -d)/camoufox.zip"
    curl -fsSL --retry 3 --connect-timeout 15 --max-time 3600 -o "$TMP_ZIP" "$CAMOUFOX_ZIP_URL"
    if ! echo "$CAMOUFOX_SHA256  $TMP_ZIP" | shasum -a 256 -c - >/dev/null 2>&1; then
      echo "❌ Camoufox 下載檔的 sha256 不符（預期 $CAMOUFOX_SHA256，實際 $(shasum -a 256 "$TMP_ZIP" | cut -d' ' -f1)）"
      echo "   檔案可能下載不完整或被竄改，已刪除。請重跑；若剛改過 CAMOUFOX_VER，記得一併更新 CAMOUFOX_SHA256。"
      rm -f "$TMP_ZIP"
      exit 1
    fi
    unzip -q -o "$TMP_ZIP" -d "$VDIR"
    rm -f "$TMP_ZIP"
    echo "{\"version\":\"${CAMOUFOX_VER%%-*}\",\"build\":\"${CAMOUFOX_VER#*-}\",\"prerelease\":false,\"asset_id\":0,\"asset_size\":0,\"asset_updated_at\":\"\",\"sha256\":\"00000000\",\"created_at\":\"\"}" > "$VDIR/version.json"
    # point the active-version config at this install
    mkdir -p "$CAMOUFOX_CACHE"
    echo "{\"active_version\": \"browsers/official/${CAMOUFOX_VER}-00000000\"}" > "$CAMOUFOX_CACHE/config.json"
    # camoufox fetch 裝完會建這個旗標；少了它，camoufox_path() 會把整個快取當舊格式刪掉
    touch "$CAMOUFOX_CACHE/.0.5_FLAG"
  else
    echo "    already installed"
  fi
else
  echo "==> 3/4 Skipping Camoufox download (--no-hyread)"
fi

echo "==> 4/4 Registering MCP server with Hermes"
yes | hermes mcp add hyread --command "$VENV_DIR/bin/python" --args "$MCP_DIR/server.py" 2>/dev/null || true
hermes config set mcp_servers.hyread.timeout 900 >/dev/null 2>&1 || true
hermes config set mcp_servers.hyread.connect_timeout 60 >/dev/null 2>&1 || true

echo ""
if [ "$WITH_HYREAD" = 1 ]; then
  echo "✅ Done. Restart your Hermes session, then try: 查《書名》哪些電子書平台有（ebook_search_all）"
else
  echo "✅ Done (--no-hyread). Restart your Hermes session, then try: 查《書名》哪些電子書平台有（HyRead 不在查詢範圍內）"
fi
