# Run on a laptop with internet (MSI), from this folder: it fills models\ so the server needs no internet.
# Qwen3.5 2B, 4B and 9B, Q4_K_M (Apache 2.0), plus the picture add-on of the 4B. About 10 GB. Safe to run again: done files are skipped.
$ErrorActionPreference = "Stop"
$dir = Join-Path $PSScriptRoot "models"; New-Item -ItemType Directory -Force $dir | Out-Null
$files = @(
  @{u="https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf"; n="qwen3.5-2b-Q4_K_M.gguf"},
  @{u="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf"; n="qwen3.5-4b-Q4_K_M.gguf"},
  @{u="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/mmproj-F16.gguf"; n="qwen3.5-4b-mmproj-F16.gguf"},
  @{u="https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf"; n="qwen3.5-9b-Q4_K_M.gguf"}
)
foreach ($f in $files) {
  $out = Join-Path $dir $f.n
  if (Test-Path $out) { Write-Host "have $($f.n)"; continue }
  Write-Host "downloading $($f.n) ..."
  curl.exe -L --fail --retry 5 -C - -o "$out.part" $f.u
  if ($LASTEXITCODE -ne 0) { Write-Host "FAILED $($f.n): try again later, or open the link in a browser"; continue }
  Move-Item "$out.part" $out
}
Get-ChildItem $dir | Format-Table Name, @{n="GB";e={[math]::Round($_.Length/1GB,2)}}
