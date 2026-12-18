# The monthly price of each license, for LicenseWasteAudit.ps1, which dot-sources
# this file and calls Get-PriceBook.
#
# Prices refresh once every config.prices.refresh_days (30 when unset) and are
# kept in the job's saved state (prices.json) between refreshes. A refresh asks
# these sources in turn, and the first price found for a license wins:
#
#   billing         What the tenant actually pays: the last monthly charge of each
#                   product in its Microsoft Customer Agreement billing account,
#                   divided by its seats. The app registration needs the Billing
#                   account reader role on that billing account.
#   partner_center  Microsoft's retail price from the Partner Center price sheet.
#                   Needs an enrolled CSP partner's app registration and the
#                   refresh token of a Sales Agent user. Do not use an Admin
#                   Agent: its token can administer the partner's customer
#                   tenants, and the price sheet needs only Sales Agent:
#                   PARTNER_CENTER_TENANT_ID, PARTNER_CENTER_CLIENT_ID,
#                   PARTNER_CENTER_CLIENT_SECRET, PARTNER_CENTER_REFRESH_TOKEN,
#                   and optionally PARTNER_CENTER_MARKET (US when unset).
#   csv             license-prices.csv next to this script. Always asked last.
#
# A price of 0 in license-prices.csv marks a free license, and no source
# overrides it. With config.prices.mock set, a refresh skips billing and Partner
# Center and makes realistic made-up prices instead, for a developer tenant whose
# licenses bill $0. Every price says which source it came from.

# Microsoft's official list of license names: SKU code (String_Id) -> product name.
$script:MicrosoftNamesUrl = 'https://download.microsoft.com/download/e/3/e/e3e9faf2-f28b-490a-9ada-c6089a1fc5b0/Product%20names%20and%20service%20plan%20identifiers%20for%20licensing.csv'

function ConvertTo-NameKey([string]$Name) { ($Name ?? '').ToLowerInvariant() -replace '[^a-z0-9]' }

function Get-MicrosoftLicenseNames {
    $names = @{}
    try {
        $rows = Invoke-RestMethod $script:MicrosoftNamesUrl | ConvertFrom-Csv
        foreach ($row in $rows) { $names[$row.String_Id] ??= $row.Product_Display_Name }
    } catch {
        Write-Warning "Could not read Microsoft's license names list: $($_.Exception.Message)"
    }
    $names
}

# A price per SKU code from the products of each billing account the app can read.
function Get-BillingPrices([hashtable]$NameToSku) {
    $token = (Invoke-RestMethod -Method Post "https://login.microsoftonline.com/$env:PDT_AZURE_TENANT_ID/oauth2/v2.0/token" -Body @{
        grant_type    = 'client_credentials'
        client_id     = $env:PDT_AZURE_CLIENT_ID
        client_secret = $env:PDT_AZURE_CLIENT_SECRET
        scope         = 'https://management.azure.com/.default'
    }).access_token
    $headers = @{ Authorization = "Bearer $token" }
    $api = 'https://management.azure.com/providers/Microsoft.Billing/billingAccounts'
    $prices = @{}
    $accounts = (Invoke-RestMethod "${api}?api-version=2024-04-01" -Headers $headers).value |
        Where-Object { $_.properties.agreementType -eq 'MicrosoftCustomerAgreement' }
    foreach ($account in $accounts) {
        $url = "$api/$($account.name)/products?api-version=2024-04-01"
        while ($url) {
            $page = Invoke-RestMethod $url -Headers $headers
            foreach ($product in $page.value.properties) {
                $sku = $NameToSku[(ConvertTo-NameKey $product.displayName)]
                $charge = [decimal]($product.lastCharge.value ?? 0)
                if (-not $sku -or $charge -le 0 -or $product.quantity -le 0 -or $product.lastCharge.currency -ne 'USD') { continue }
                $months = switch ($product.billingFrequency) { 'P1Y' { 12 } 'P3M' { 3 } default { 1 } }
                $prices[$sku] ??= [math]::Round($charge / $product.quantity / $months, 2)
            }
            $url = $page.nextLink
        }
    }
    $prices
}

# A price per SKU code from the Partner Center new-commerce price sheet, for
# PARTNER_CENTER_MARKET (US when unset) in USD. The sheet needs an app+user
# token of a Sales Agent of an enrolled CSP partner.
function Get-PartnerCenterPrices([hashtable]$NameToSku) {
    $names = 'PARTNER_CENTER_TENANT_ID', 'PARTNER_CENTER_CLIENT_ID', 'PARTNER_CENTER_CLIENT_SECRET', 'PARTNER_CENTER_REFRESH_TOKEN'
    if ($names | Where-Object { -not [Environment]::GetEnvironmentVariable($_) }) { return @{} }
    $token = (Invoke-RestMethod -Method Post "https://login.microsoftonline.com/$env:PARTNER_CENTER_TENANT_ID/oauth2/v2.0/token" -Body @{
        grant_type    = 'refresh_token'
        client_id     = $env:PARTNER_CENTER_CLIENT_ID
        client_secret = $env:PARTNER_CENTER_CLIENT_SECRET
        refresh_token = $env:PARTNER_CENTER_REFRESH_TOKEN
        scope         = 'https://api.partner.microsoft.com/user_impersonation offline_access'
    }).access_token
    $market = $env:PARTNER_CENTER_MARKET ?? 'US'
    $sheet = Invoke-WebRequest "https://api.partner.microsoft.com/v1.0/sales/pricesheets(Market='$market',PricesheetView='updatedlicensebased')/`$value" `
        -Headers @{ Authorization = "Bearer $token" }
    $text = if ($sheet.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($sheet.Content) } else { "$($sheet.Content)" }
    ConvertFrom-PartnerPriceSheet $text $NameToSku
}

# The sheet's price is for the whole term (P1Y: a year), so divide by its months.
# ERP Price is Microsoft's retail price, what a customer pays; UnitPrice, the
# partner's cost, is the fallback. A one-year term wins over one month, and the
# lowest seat tier over higher ones.
function ConvertFrom-PartnerPriceSheet([string]$Csv, [hashtable]$NameToSku) {
    $months = @{ P1M = 1; P1Y = 12; P3Y = 36 }
    $rows = $Csv.TrimStart([char]0xFEFF) | ConvertFrom-Csv |
        Where-Object { $_.Currency -eq 'USD' -and $months.ContainsKey($_.TermDuration) }
    $prices = @{}
    $order = { @('P1Y', 'P1M', 'P3Y').IndexOf($_.TermDuration) }, { $_.BillingPlan -ne 'Monthly' }, { [int]($_.PricingTierRangeMin -as [int]) }
    foreach ($row in $rows | Sort-Object $order) {
        $sku = $NameToSku[(ConvertTo-NameKey $row.SkuTitle)] ?? $NameToSku[(ConvertTo-NameKey $row.ProductTitle)]
        $termPrice = [decimal]$(if ("$($row.'ERP Price')".Trim()) { $row.'ERP Price' } else { $row.UnitPrice })
        if ($sku -and $termPrice -gt 0) { $prices[$sku] ??= [math]::Round($termPrice / $months[$row.TermDuration], 2) }
    }
    $prices
}

# Made-up prices for a developer tenant: the license-prices.csv price less a
# discount of 0 to 12 percent that is the same for a SKU every month.
function Get-MockPrices([hashtable]$Csv) {
    $prices = @{}
    foreach ($sku in $Csv.Keys) {
        $list = [decimal]$Csv[$sku].MonthlyPrice
        if ($list -le 0) { continue }
        $discount = (($sku.ToCharArray() | ForEach-Object { [int]$_ } | Measure-Object -Sum).Sum % 13) / 100
        $prices[$sku] = [math]::Round($list * (1 - $discount), 2)
    }
    $prices
}

# SKU code -> Name, MonthlyPrice ($null when no source has one) and Source.
function Get-PriceBook($Config) {
    $csv = @{}
    Import-Csv (Join-Path $PSScriptRoot 'license-prices.csv') | ForEach-Object { $csv[$_.SkuPartNumber] = $_ }
    $mock = [bool]$Config.mock
    $refreshDays = [int]($Config.refresh_days ?? 30)
    $sources = @($Config.sources ?? @('billing', 'partner_center', 'csv'))
    $statePath = if ($env:PDT_STATE_DIR) { Join-Path $env:PDT_STATE_DIR 'prices.json' }

    $book = if ($statePath -and (Test-Path $statePath)) { Get-Content $statePath -Raw | ConvertFrom-Json -AsHashtable }
    $age = if ($book) { ((Get-Date) - [datetime]$book.fetched).TotalDays }
    if (-not $book -or $age -ge $refreshDays -or [bool]$book.mock -ne $mock) {
        Write-Host "Refreshing license prices ($(if ($mock) { 'mock' } else { $sources -join ', ' }))..."
        $names = Get-MicrosoftLicenseNames
        foreach ($sku in $csv.Keys) { $names[$sku] ??= $csv[$sku].Name }
        $nameToSku = @{}
        foreach ($sku in $names.Keys) { $nameToSku[(ConvertTo-NameKey $names[$sku])] ??= $sku }
        foreach ($sku in $csv.Keys) { $nameToSku[(ConvertTo-NameKey $csv[$sku].Name)] = $sku }

        $fetched = @{}
        $found = if ($mock) { [ordered]@{ mock = Get-MockPrices $csv } } else {
            $each = [ordered]@{}
            foreach ($source in $sources | Where-Object { $_ -ne 'csv' }) {
                try {
                    $each[$source] = switch ($source) {
                        'billing'        { Get-BillingPrices $nameToSku }
                        'partner_center' { Get-PartnerCenterPrices $nameToSku }
                        default          { throw "unknown price source $source" }
                    }
                } catch {
                    Write-Warning "Price source ${source} failed, so the next one fills in: $($_.Exception.Message)"
                }
            }
            $each
        }
        foreach ($source in $found.Keys) {
            foreach ($sku in $found[$source].Keys) {
                $fetched[$sku] ??= @{ monthlyPrice = $found[$source][$sku]; source = $source }
            }
            Write-Host "  ${source}: $($found[$source].Count) price(s)"
        }
        $book = @{ fetched = (Get-Date).ToUniversalTime().ToString('o'); mock = $mock; names = $names; prices = $fetched }
        if ($statePath) { $book | ConvertTo-Json -Depth 5 -Compress | Set-Content $statePath -Encoding utf8 }
    }

    $result = @{}
    foreach ($sku in @($csv.Keys) + @($book.prices.Keys) | Select-Object -Unique) {
        $row = $csv[$sku]
        $hit = $book.prices[$sku]
        $price, $source = if ($row -and [decimal]$row.MonthlyPrice -eq 0) { 0, 'free' }
            elseif ($hit) { [decimal]$hit.monthlyPrice, $hit.source }
            elseif ($row) { [decimal]$row.MonthlyPrice, 'csv' }
            else { $null, $null }
        $result[$sku] = [pscustomobject]@{
            Name         = if ($row) { $row.Name } else { $book.names[$sku] ?? $sku }
            MonthlyPrice = $price
            Source       = $source
        }
    }
    # A SKU no source prices still gets Microsoft's name for it.
    foreach ($sku in $book.names.Keys) {
        if (-not $result.ContainsKey($sku)) {
            $result[$sku] = [pscustomobject]@{ Name = $book.names[$sku]; MonthlyPrice = $null; Source = $null }
        }
    }
    @{ Prices = $result; Fetched = $book.fetched; Mock = $mock }
}
