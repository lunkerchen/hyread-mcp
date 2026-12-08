# tw-ebook-mcp installer for Windows (PowerShell 5.1+).
# 用法：powershell -ExecutionPolicy Bypass -File install.ps1 [-NoHyread]
#   -NoHyread：不下載 Camoufox 瀏覽器（約 1.3GB）；HyRead 之外的四個平台照常可用。
param([switch]$NoHyread)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$McpDir = $PSScriptRoot
$VenvDir = Join-Path $McpDir '.venv'
$Py = Join-Path $VenvDir 'Scripts\python.exe'
$CamoufoxVer = '158.0.1-beta.41'  # 與 install.sh 相同版本
# sha256 取自 GitHub release 的 asset digest；升版時要一起換：
#   gh api repos/daijro/camoufox/releases/tags/v<版本> --jq '.assets[] | [.name,.digest] | @tsv'
$CamoufoxSha256 = '2644bd14f1cc345c768f6a70b576bcc87eb3d0bf0df54856d6fe0bbc3027515f'

function Invoke-Checked([scriptblock]$Cmd) { & $Cmd; if ($LASTEXITCODE -ne 0) { throw "指令失敗（exit $LASTEXITCODE）：$Cmd" } }
$HasUv = [bool](Get-Command uv -ErrorAction SilentlyContinue)

Write-Host '==> 1/4 Creating venv'
if ($HasUv) { Invoke-Checked { uv venv $VenvDir --python 3.12 --allow-existing } }  # 重跑安裝時沿用既有 venv
else { Invoke-Checked { python -m venv $VenvDir } }

Write-Host '==> 2/4 Installing dependencies'
$Req = Join-Path $McpDir 'requirements.txt'
if ($HasUv) { Invoke-Checked { uv pip install --python $Py -r $Req } }
else { Invoke-Checked { & $Py -m pip install -r $Req } }

if (-not $NoHyread) {
  if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw "不支援的架構：$env:PROCESSOR_ARCHITECTURE（僅支援 Windows x64）；可改用 -NoHyread" }
  # Camoufox 的快取位置由套件自己決定（platformdirs），問它就不會猜錯
  $Cache = (& $Py -c 'from camoufox.pkgman import INSTALL_DIR; print(INSTALL_DIR)').Trim()
  $Rel = "browsers/official/$CamoufoxVer-00000000"
  $VDir = Join-Path $Cache $Rel
  Write-Host "==> 3/4 Downloading Camoufox browser ($CamoufoxVer, ~1.3GB) to $VDir"
  if (-not (Test-Path (Join-Path $VDir 'camoufox.exe'))) {
    New-Item -ItemType Directory -Force -Path $VDir | Out-Null
    $Zip = Join-Path ([IO.Path]::GetTempPath()) "camoufox-$CamoufoxVer.zip"
    $Url = "https://github.com/daijro/camoufox/releases/download/v$CamoufoxVer/camoufox-$CamoufoxVer-win.x86_64.zip"
    Invoke-Checked { curl.exe -fsSL --retry 3 --connect-timeout 15 --max-time 3600 -o $Zip $Url }
    $Actual = (Get-FileHash -Algorithm SHA256 $Zip).Hash.ToLower()
    if ($Actual -ne $CamoufoxSha256) {
      Remove-Item -Force $Zip
      throw "Camoufox 下載檔的 sha256 不符（預期 $CamoufoxSha256，實際 $Actual）。檔案可能不完整或被竄改，已刪除，請重跑。"
    }
    Invoke-Checked { tar.exe -xf $Zip -C $VDir }
    Remove-Item -Force $Zip
    $V = $CamoufoxVer -split '-', 2
    # 用 WriteAllText：PowerShell 5.1 的 Set-Content -Encoding utf8 會加 BOM，camoufox 讀 JSON 時會失敗
    [IO.File]::WriteAllText((Join-Path $VDir 'version.json'), "{`"version`":`"$($V[0])`",`"build`":`"$($V[1])`",`"prerelease`":false,`"asset_id`":0,`"asset_size`":0,`"asset_updated_at`":`"`",`"sha256`":`"00000000`",`"created_at`":`"`"}")
    [IO.File]::WriteAllText((Join-Path $Cache 'config.json'), "{`"active_version`": `"$Rel`"}")
    # camoufox fetch 裝完會建這個旗標；少了它，camoufox_path() 會把整個快取當舊格式刪掉
    [IO.File]::WriteAllText((Join-Path $Cache '.0.5_FLAG'), '')
  } else {
    Write-Host '    already installed'
  }
} else {
  Write-Host '==> 3/4 Skipping Camoufox download (-NoHyread)'
}

Write-Host '==> 4/4 Registering MCP server'
$Server = Join-Path $McpDir 'server.py'
if (Get-Command hermes -ErrorAction SilentlyContinue) {
  try {  # 與 install.sh 相同：已註冊過或設定失敗都不中斷安裝
    'y' | hermes mcp add hyread --command $Py --args $Server 2>$null | Out-Null
    hermes config set mcp_servers.hyread.timeout 900 2>$null | Out-Null
    hermes config set mcp_servers.hyread.connect_timeout 60 2>$null | Out-Null
  } catch {}
  Write-Host '✅ Done. Restart your Hermes session.'
} else {
  Write-Host '找不到 hermes。請把下面這段加進你的 MCP client 設定（例如 Claude Desktop 的 claude_desktop_config.json）：'
  @{ mcpServers = @{ hyread = @{ command = $Py; args = @($Server); timeout = 900 } } } | ConvertTo-Json -Depth 4
}
