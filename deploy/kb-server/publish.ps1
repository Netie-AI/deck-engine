# Owner laptop (Windows): build a de-identified pack from the KB, check it, copy it to the company server.
# Objects and releases go first, latest.json last, so a user never sees a version whose files are not there yet.
#   powershell -ExecutionPolicy Bypass -File deploy\kb-server\publish.ps1 -Server \\192.168.1.20\netie-kb
#   (or -Server user@192.168.1.20:/srv/netie/kb to copy with scp)
param(
  [Parameter(Mandatory=$true)][string]$Server,
  [string]$Kb = "$env:USERPROFILE\.deck-studio\kb",
  [string]$Releases = "$env:USERPROFILE\.deck-studio\kb-releases",
  [string]$Key = "$env:USERPROFILE\.deck-studio\kb-pack.key",
  [string]$Deny = "$env:USERPROFILE\.deck-studio\kb-deny.txt",
  [string]$Allow = "$env:USERPROFILE\.deck-studio\kb-allow.txt",
  [string]$Py = ".venv\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
$denyArg = @(); if (Test-Path $Deny) { $denyArg += @("--deny", $Deny) }
if (Test-Path $Allow) { $denyArg += @("--allow", $Allow) }
& $Py -m deck_engine.studio.kb_pack build --kb $Kb --out $Releases --key $Key @denyArg
if ($LASTEXITCODE) { throw "build failed" }
$rel = Get-ChildItem $Releases -Directory | Where-Object Name -Match '^\d{4}\.\d{2}\.\d{2}-\d+$' |
       Sort-Object { $_.Name.Split('-')[0] }, { [int]$_.Name.Split('-')[1] } | Select-Object -Last 1
Write-Host "Release $($rel.Name): read $Releases\reports\$($rel.Name).json (pages shared, dropped, which terms cost pages)."
$site = Join-Path $Releases "_site"
& $Py -m deck_engine.studio.kb_pack publish --release $rel.FullName --site $site
& $Py -m deck_engine.studio.kb_pack verify-site --site $site
if ($LASTEXITCODE) { throw "the local site does not verify" }
if ($Server -match '^\\\\') {
  robocopy "$site\objects" "$Server\objects" /E /XC /XN /XO /NFL /NDL /NJH | Out-Null
  robocopy "$site\releases" "$Server\releases" /E /NFL /NDL /NJH | Out-Null
  Copy-Item "$site\latest.json" "$Server\latest.json.tmp" -Force
  Move-Item "$Server\latest.json.tmp" "$Server\latest.json" -Force
} else {
  scp -r "$site/objects" "$site/releases" "$Server/"
  scp "$site/latest.json" "$Server/latest.json.tmp"
  $hostPart, $path = $Server.Split(':', 2)
  ssh $hostPart "mv '$path/latest.json.tmp' '$path/latest.json'"
}
Write-Host "Published $($rel.Name). Users get it on their next start (or the Update button)."
