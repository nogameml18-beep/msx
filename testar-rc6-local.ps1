# Teste isolado da RC6 no Windows. Execute no PowerShell com Git e Docker Desktop ativos.
[CmdletBinding()]
param([switch]$SmokeOnly, [ValidateRange(1024,65535)][int]$Port=18080, [string]$LanAddress='')
$ErrorActionPreference = 'Stop'
$sha = '90f71c0e5663b4263ac3e8387ff4a78da75bdf77'
$runId = [Guid]::NewGuid().ToString('N').Substring(0,12)
$work = Join-Path ([System.IO.Path]::GetTempPath()) "whovision-rc6-$runId"
$image = "whovision-rc6:$runId"
$container = "whovision-rc6-$runId"
$volume = "whovision-rc6-data-$runId"
function Assert-Exit($step) { if ($LASTEXITCODE -ne 0) { throw "$step falhou ($LASTEXITCODE)." } }
$bindAddress = '127.0.0.1'
if ($LanAddress) {
  if ($SmokeOnly) { throw 'SmokeOnly usa somente loopback.' }
  $parsed = $null
  if (-not [System.Net.IPAddress]::TryParse($LanAddress,[ref]$parsed)) { throw 'IPv4 invalido.' }
  if ($parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or $parsed.ToString() -ne $LanAddress) { throw 'Informe IPv4 em formato decimal.' }
  $octets = $parsed.GetAddressBytes()
  if (-not ($octets[0] -eq 10 -or ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or ($octets[0] -eq 192 -and $octets[1] -eq 168))) { throw 'Use apenas IPv4 privado RFC1918 da rede local.' }
  $adapter = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanAddress -ErrorAction Stop | Select-Object -First 1
  $network = Get-NetConnectionProfile -InterfaceIndex $adapter.InterfaceIndex -ErrorAction Stop
  if ($network.NetworkCategory -ne 'Private') { throw 'A interface deve estar em rede privada confiavel. Nenhuma configuracao sera alterada.' }
  Write-Warning 'HTTP sem criptografia. Use somente uma rede privada confiavel e dados de teste descartaveis. Nao importe backups, credenciais ou listas reais.'
  $bindAddress = $LanAddress
}
Get-Command git,docker -ErrorAction Stop | Out-Null
docker info --format '{{.ServerVersion}}'
Assert-Exit 'Docker Desktop'
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw "A porta $port ja esta em uso. Nenhum servico foi alterado." }
git clone --single-branch --branch homologacao-cinema-90f71c0 https://github.com/nogameml18-beep/msx.git $work
Assert-Exit 'Clone'
$actual = (git -C $work rev-parse HEAD).Trim()
Assert-Exit 'Revisao'
if ($actual -ne $sha) { throw "Revisao inesperada: $actual" }
docker build -t $image $work
Assert-Exit 'Build'
$password = 'Wv!' + [Guid]::NewGuid().ToString('N')
$email = 'teste@whovision.invalid'
docker volume create --label whovision.purpose=local-rc6 $volume | Out-Null
Assert-Exit 'Volume'
try {
  docker run -d --name $container -p "${bindAddress}:${port}:8080" --mount "type=volume,source=$volume,target=/data" -e WV_DB=/data/whovision.sqlite3 -e "WV_ADMIN_EMAIL=$email" -e "WV_ADMIN_PASSWORD=$password" -e "WV_PUBLIC_URL=http://${bindAddress}:$port" $image | Out-Null
  Assert-Exit 'Inicializacao'
  $base = "http://${bindAddress}:$port"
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
  Write-Host "RC6 local: $base/admin"
  Write-Host "Player web: $base/tv"
  Write-Host "Email de teste: $email"
  Write-Host "Senha temporaria exclusiva: $password"
  Write-Host "Banco isolado: $volume"
  if ($LanAddress) {
    Write-Host "MSX nativo na mesma rede: Settings > Start Parameter > Setup > ${bindAddress}:$port (sem cadeado HTTPS)"
    Write-Host 'Nenhuma regra de firewall ou roteador foi criada. Compatibilidade HTTP depende do aparelho.'
  } else { Write-Host 'Somente neste computador. Para teste na TV, informe -LanAddress com o IPv4 privado deste PC.' }
  Start-Process "$base/admin"
  Read-Host 'Pressione Enter para parar o servidor local' | Out-Null
} finally {
  docker stop $container 2>$null | Out-Null
  if ($SmokeOnly) {
    docker rm $container 2>$null | Out-Null
    docker volume rm $volume | Out-Null
  } else { Write-Host "Container parado. Volume mantido: $volume. Nenhum dado de producao foi usado." }
}
