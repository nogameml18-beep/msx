# Teste isolado da RC4 no Windows. Execute no PowerShell com Git e Docker Desktop ativos.
[CmdletBinding()]
param([switch]$SmokeOnly, [ValidateRange(1024,65535)][int]$Port=18080)
$ErrorActionPreference = 'Stop'
$sha = '341c6c8c75175a8a56808ad63256fe0260c5aec6'
$runId = [Guid]::NewGuid().ToString('N').Substring(0,12)
$work = Join-Path ([System.IO.Path]::GetTempPath()) "whovision-rc4-$runId"
$image = "whovision-rc4:$runId"
$container = "whovision-rc4-$runId"
$volume = "whovision-rc4-data-$runId"
function Assert-Exit($step) { if ($LASTEXITCODE -ne 0) { throw "$step falhou ($LASTEXITCODE)." } }
Get-Command git,docker -ErrorAction Stop | Out-Null
docker info --format '{{.ServerVersion}}'
Assert-Exit 'Docker Desktop'
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw "A porta $port ja esta em uso. Nenhum servico foi alterado." }
git clone --single-branch --branch homologacao-cinema-341c6c8 https://github.com/nogameml18-beep/msx.git $work
Assert-Exit 'Clone'
$actual = (git -C $work rev-parse HEAD).Trim()
Assert-Exit 'Revisao'
if ($actual -ne $sha) { throw "Revisao inesperada: $actual" }
docker build -t $image $work
Assert-Exit 'Build'
$password = 'Wv!' + [Guid]::NewGuid().ToString('N')
$email = 'teste@whovision.invalid'
docker volume create --label whovision.purpose=local-rc4 $volume | Out-Null
Assert-Exit 'Volume'
try {
  docker run -d --name $container -p "127.0.0.1:${port}:8080" --mount "type=volume,source=$volume,target=/data" -e WV_DB=/data/whovision.sqlite3 -e "WV_ADMIN_EMAIL=$email" -e "WV_ADMIN_PASSWORD=$password" -e "WV_PUBLIC_URL=http://127.0.0.1:$port" $image | Out-Null
  Assert-Exit 'Inicializacao'
  $base = "http://127.0.0.1:$port"
  $healthy = $false
  for ($i=0; $i -lt 40; $i++) {
    try { if ((Invoke-RestMethod "$base/health" -TimeoutSec 2).ok -eq $true) { $healthy = $true; break } } catch {}
    Start-Sleep -Milliseconds 750
  }
  if (-not $healthy) { docker logs --tail 30 $container; throw 'Servidor local indisponivel.' }
  $start = Invoke-RestMethod "$base/msx/start.json"
  if ($start.parameter -ne "content:request:interaction:home@$base/msx/plugin.html") { throw 'Parametro MSX inesperado.' }
  $login = Invoke-RestMethod "$base/api/admin/login" -Method Post -ContentType 'application/json' -Body (@{email=$email;password=$password}|ConvertTo-Json -Compress) -SessionVariable session
  if ($login.ok -ne $true) { throw 'Login local falhou.' }
  if ($SmokeOnly) { Write-Host 'SMOKE OK: health, start.json, login'; return }
  Write-Host "RC4 local: $base/admin"
  Write-Host "Player web: $base/tv"
  Write-Host "Email de teste: $email"
  Write-Host "Senha temporaria exclusiva: $password"
  Write-Host "Banco isolado: $volume"
  Write-Host "Apenas neste computador. O MSX fisico nao e validado por este teste."
  Start-Process "$base/admin"
  Read-Host 'Pressione Enter para parar o servidor local' | Out-Null
} finally {
  docker stop $container 2>$null | Out-Null
  if ($SmokeOnly) {
    docker rm $container 2>$null | Out-Null
    docker volume rm $volume | Out-Null
  } else { Write-Host "Container parado. Volume mantido: $volume. Nenhum dado de producao foi usado." }
}
