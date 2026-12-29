# DBS TRADE — Windows VPS Firewall Hardening Script (Run as Administrator)
param(
    [Parameter(Mandatory=$true)]
    [string]$AdminAllowedIp,
    [Parameter(Mandatory=$true)]
    [string]$BackendHostIp
)

Write-Host "Applying DBS TRADE Windows VPS firewall baseline..." -ForegroundColor Cyan

# SEC-018: Restrict built-in Windows RDP rules to AdminAllowedIp (prevent default Any-IP RDP exposure)
Get-NetFirewallRule -Name "RemoteDesktop-UserMode-In-*" -ErrorAction SilentlyContinue | ForEach-Object {
    Set-NetFirewallRule -Name $_.Name -RemoteAddress $AdminAllowedIp -Enabled True
}

# Add explicit Admin-only RDP rule if built-in rule is absent
if (-not (Get-NetFirewallRule -DisplayName "DBS TRADE - Allow RDP Admin Only" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "DBS TRADE - Allow RDP Admin Only" `
        -Direction Inbound -Protocol TCP -LocalPort 3389 `
        -RemoteAddress $AdminAllowedIp -Action Allow -Profile Any
}

# Allow outbound HTTPS (443) to DBS TRADE Backend
if (-not (Get-NetFirewallRule -DisplayName "DBS TRADE - Outbound HTTPS Backend" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "DBS TRADE - Outbound HTTPS Backend" `
        -Direction Outbound -Protocol TCP -RemotePort 443 `
        -RemoteAddress $BackendHostIp -Action Allow -Profile Any
}

# Ensure Windows Defender Firewall is enabled with DefaultInboundAction Block across all profiles
Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True -DefaultInboundAction Block -DefaultOutboundAction Allow

Write-Host "Firewall baseline applied (DefaultInboundAction=Block, RDP locked to $AdminAllowedIp)." -ForegroundColor Green
