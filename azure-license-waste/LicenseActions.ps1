# Unassign requests from the azure-license-dashboard app, for
# LicenseWasteAudit.ps1, which dot-sources this file and calls
# Invoke-LicenseRequests before it reads any account, so the report it writes
# already shows what was removed.
#
# An admin's click in the dashboard writes requests/<id>.json to the dashboard's
# storage, which this job reads because its pdt.yml lists
# azure-license-dashboard under storage: read:. Each request runs once: its
# outcome goes into
# license-actions.json in this job's saved state, keyed by request id, where the
# dashboard reads it back:
#
#   removed          the license was taken off the account
#   already-removed  the account no longer had it, or no longer exists
#   failed           Microsoft Graph refused; message says why (for example a
#                    license that comes from a group, which only the group can drop)
#
# The app registration needs the LicenseAssignment.ReadWrite.All application
# permission in the tenant it reads.

# Returns "<upn>|<sku>" (lowercase upn) for each license this run removed, because
# Graph can still list it on the account for a few minutes afterwards.
function Invoke-LicenseRequests([hashtable]$SkuIds, [int]$MaxPerRun) {
    $removedNow = @{}
    $statePath = Join-Path $env:PDT_STATE_DIR 'license-actions.json'
    $results = if (Test-Path $statePath) { Get-Content $statePath -Raw | ConvertFrom-Json -AsHashtable } else { @{} }
    $results ??= @{}

    # `ls` exits 1 until the first request makes the folder, and a failing native
    # command would otherwise stop the script in the job's container.
    $PSNativeCommandUseErrorActionPreference = $false
    $errors = Join-Path ([IO.Path]::GetTempPath()) "license-requests-ls-$PID.txt"
    $listing = pdt storage azure-license-dashboard ls requests/ --json 2>$errors
    $entries = if ($LASTEXITCODE -eq 0 -and $listing) { @(($listing -join "`n") | ConvertFrom-Json) } else { @() }
    if ($LASTEXITCODE -ne 0) {
        $reason = (Get-Content $errors -ErrorAction Ignore | Select-Object -Last 1) ?? ''
        if ($reason -notmatch 'FileNotFoundError|No such file') {
            Write-Warning "Could not list the dashboard's unassign requests, so none ran: $reason"
        }
    }
    Remove-Item $errors -ErrorAction Ignore
    $todo = @($entries | Where-Object { $_.type -eq 'file' -and $_.name -like '*.json' } |
        Where-Object { -not $results.ContainsKey([IO.Path]::GetFileNameWithoutExtension($_.name)) } |
        Sort-Object name)
    if (-not $todo) {
        Write-Host 'No new unassign requests.'
        return @{}
    }
    if ($todo.Count -gt $MaxPerRun) {
        Write-Warning "$($todo.Count) unassign requests wait; this run carries out $MaxPerRun (unassign.max_per_run), the rest wait for the next run."
        $todo = @($todo | Select-Object -First $MaxPerRun)
    }

    $download = Join-Path ([IO.Path]::GetTempPath()) "license-requests-$PID"
    New-Item -ItemType Directory -Force $download | Out-Null
    foreach ($entry in $todo) {
        $file = Join-Path $download ([IO.Path]::GetFileName($entry.name))
        pdt storage azure-license-dashboard get $entry.name $file *> $null
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $file)) {
            Write-Warning "Could not read request $($entry.name); it stays pending for the next run."
            continue
        }
        $request = Get-Content $file -Raw | ConvertFrom-Json
        $outcome = Invoke-Unassign $request $SkuIds
        if ($outcome.Status -eq 'removed') { $removedNow["$($request.userPrincipalName.ToLowerInvariant())|$($request.skuPartNumber)"] = $true }
        $results[[IO.Path]::GetFileNameWithoutExtension($entry.name)] = [ordered]@{
            status  = $outcome.Status
            at      = (Get-Date).ToUniversalTime().ToString('o')
            message = $outcome.Message
        }
        Write-Host ("Unassign {0} from {1} (asked by {2}): {3}{4}" -f $request.skuPartNumber,
            $request.userPrincipalName, $request.requestedBy, $outcome.Status,
            $(if ($outcome.Message) { " - $($outcome.Message)" }))
        # Save after each one, so a later failure in this run cannot make it run twice.
        $results | ConvertTo-Json -Depth 4 | Set-Content $statePath -Encoding utf8
    }
    Remove-Item $download -Recurse -Force -ErrorAction Ignore
    $removedNow
}

function Invoke-Unassign($Request, [hashtable]$SkuIds) {
    if ($Request.action -ne 'unassign') { return @{ Status = 'failed'; Message = "unknown action $($Request.action)" } }
    $skuId = $SkuIds[$Request.skuPartNumber]
    if (-not $skuId) { return @{ Status = 'already-removed'; Message = 'The tenant no longer has this license.' } }
    $upn = [uri]::EscapeDataString($Request.userPrincipalName)
    try {
        $user = Invoke-MgGraphRequest -Method GET "v1.0/users/${upn}?`$select=id,assignedLicenses,licenseAssignmentStates"
    } catch {
        if ($_.Exception.Response.StatusCode -eq 404) { return @{ Status = 'already-removed'; Message = 'The account no longer exists.' } }
        return @{ Status = 'failed'; Message = $_.Exception.Message }
    }
    if ($skuId -notin @($user.assignedLicenses.skuId)) {
        return @{ Status = 'already-removed'; Message = 'The account no longer had this license.' }
    }
    $states = @($user.licenseAssignmentStates | Where-Object { $_.skuId -eq $skuId })
    if ($states -and -not ($states | Where-Object { -not $_.assignedByGroup })) {
        return @{ Status = 'failed'; Message = 'This license comes from a group membership; remove the account from that group instead.' }
    }
    try {
        Invoke-MgGraphRequest -Method POST "v1.0/users/$($user.id)/assignLicense" -Body (@{
            addLicenses    = @()
            removeLicenses = @($skuId)
        } | ConvertTo-Json) -ContentType 'application/json' | Out-Null
        @{ Status = 'removed'; Message = $null }
    } catch {
        @{ Status = 'failed'; Message = ($_.ErrorDetails.Message ?? $_.Exception.Message) }
    }
}
