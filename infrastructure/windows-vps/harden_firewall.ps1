# DBS TRADE — Windows VPS Firewall Hardening Script (Run as Administrator)
param(
    [Parameter(Mandatory=$true)]
    [string]$AdminAllowedIp,
    [Parameter(Mandatory=$true)]
    [string]$BackendHostIp
)

Write-Host "Applying DBS TRADE Windows VPS firewall baseline..." -ForegroundColor Cyan

# Restrict RDP (TCP 3389) strictly to Admin IP / VPN
New-NetFirewallRule -DisplayName "DBS TRADE - Allow RDP Admin Only" `
    -Direction Inbound -Protocol TCP -LocalPort 3389 `
    -RemoteAddress $AdminAllowedIp -Action Allow -Profile Any

# Allow outbound HTTPS (443) to DBS TRADE Backend
New-NetFirewallRule -DisplayName "DBS TRADE - Outbound HTTPS Backend" `
    -Direction Outbound -Protocol TCP -RemotePort 443 `
    -RemoteAddress $BackendHostIp -Action Allow -Profile Any

# Ensure Windows Defender Firewall is enabled across all profiles
Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True

Write-Host "Firewall baseline applied. Remember to verify MT5 broker server port 443 outbound." -ForegroundColor Green
