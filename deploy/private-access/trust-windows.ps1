param(
    [Parameter(Mandatory = $true)][string]$CertificatePath,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-f0-9]{64}$')][string]$ExpectedDerSha256,
    [switch]$Remove
)
$ErrorActionPreference = 'Stop'
$certificate = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 (Resolve-Path -LiteralPath $CertificatePath).Path
$sha = [System.Security.Cryptography.SHA256]::Create()
try { $actual = ([BitConverter]::ToString($sha.ComputeHash($certificate.RawData))).Replace('-', '').ToLowerInvariant() }
finally { $sha.Dispose() }
if ($actual -ne $ExpectedDerSha256) { throw 'Public CA fingerprint differs from the independently SSH-verified receipt.' }
if ($certificate.HasPrivateKey -or $certificate.Subject -ne $certificate.Issuer -or $certificate.Subject -notlike '*Forge Lab Private CA*') {
    throw 'Expected the public Forge lab root certificate only.'
}
$constraints = $certificate.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.19' }
if (-not $constraints.CertificateAuthority) { throw 'Certificate is not a CA.' }
$store = New-Object System.Security.Cryptography.X509Certificates.X509Store 'Root', 'CurrentUser'
$store.Open([System.Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
try {
    if ($Remove) { $store.Remove($certificate); Write-Output "Removed current-user lab trust: $actual" }
    else { $store.Add($certificate); Write-Output "Trusted current-user lab root: $actual" }
} finally { $store.Close(); $certificate.Dispose() }
