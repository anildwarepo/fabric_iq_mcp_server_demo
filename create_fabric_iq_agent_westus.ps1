<#
.SYNOPSIS
Creates a version of fabric-iq-agent in project-westus from version 2, without reasoning overrides.
.DESCRIPTION
Uses your Azure CLI login. Run with -WhatIf to read the source and preview without writing.
Each run without -WhatIf creates a new version; version 2 and the Fabric connection are unchanged.
#>
[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'
$project = 'https://anildwa-foundry-westus.services.ai.azure.com/api/projects/project-westus'
$versions = "$project/agents/fabric-iq-agent/versions"
$token = az account get-access-token --resource https://ai.azure.com --query accessToken -o tsv
if ($LASTEXITCODE -ne 0 -or -not $token) { throw 'Sign in with az login using an account with access to project-westus.' }
$headers = @{ Authorization = "Bearer $token" }
$source = Invoke-RestMethod -Uri "$versions/2?api-version=v1" -Headers $headers
$definition = $source.definition
if ($definition.kind -ne 'prompt' -or -not ($definition.tools | Where-Object {
    $_.type -eq 'mcp' -and $_.project_connection_id -eq 'anildwa-fabric-iq-mcp'
})) { throw 'Source version 2 does not have the expected prompt agent and Fabric IQ connection.' }

$definition.PSObject.Properties.Remove('reasoning')
$body = @{ definition = $definition }
foreach ($field in 'description', 'metadata') {
    if ($null -ne $source.$field) { $body[$field] = $source.$field }
}
$json = ConvertTo-Json -InputObject $body -Depth 100 -Compress
if (-not $PSCmdlet.ShouldProcess("$project / fabric-iq-agent", "Create version from v2 with model $($definition.model), existing Fabric connection, and no reasoning field")) { return }

$created = Invoke-RestMethod -Method Post -Uri "${versions}?api-version=v1" -Headers $headers `
    -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($json))
if (-not $created.version) { throw 'Create returned no version number; inspect the project before retrying.' }
$saved = Invoke-RestMethod -Uri "$versions/$($created.version)?api-version=v1" -Headers $headers
if (-not $saved.definition -or $saved.definition.PSObject.Properties['reasoning']) {
    throw "Created v$($created.version), but could not verify omission of reasoning. Inspect this version before retrying."
}
Write-Output "Verified fabric-iq-agent v$($created.version) in project-westus: reasoning field absent."
