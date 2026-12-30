param(
    [ValidateSet('Check','Infrastructure','Stage','Publish')]
    [string]$Action = 'Check',
    [string]$Group = 'meridian-rg',
    [string]$Location = 'centralindia',
    [string]$Subscription,
    [string]$Tag
)
$ErrorActionPreference = 'Stop'
function Invoke-Azure {
    $result = & az @args --only-show-errors
    if ($LASTEXITCODE) { throw 'Azure CLI failed. Deployment stopped.' }
    return $result
}
Push-Location (Split-Path $PSScriptRoot)
try {
    $raw = node -e "console.log(JSON.stringify(require('node:util').parseEnv(require('node:fs').readFileSync('.env.production','utf8'))))"
    if ($LASTEXITCODE) { throw 'Run setup:production first.' }
    $file = $raw | ConvertFrom-Json
    $credentials = @{}
    $required = @('POSTGRES_PASSWORD','API_KEY_USER_A','API_KEY_USER_B','BI_PASSWORD_USER_A','BI_PASSWORD_USER_B',
        'DATABRICKS_SERVER_HOSTNAME','DATABRICKS_HTTP_PATH','LLM_DATABRICKS_ENDPOINT','DATABRICKS_TOKEN')
    if ($Action -in 'Stage','Publish') { $required += 'ENTRA_SECRET' }
    foreach ($key in $required) {
        if ([string]::IsNullOrWhiteSpace($file.$key)) { throw "Missing $key in .env.production" }
        $credentials[$key] = $file.$key
    }
    if ($file.API_KEY_USER_A.Length -lt 32 -or $file.API_KEY_USER_B.Length -lt 32 -or
        $file.API_KEY_USER_A.Trim() -eq $file.API_KEY_USER_B.Trim()) { throw 'Use two distinct API keys of 32+ characters.' }
    if ($file.BI_PASSWORD_USER_A -eq $file.BI_PASSWORD_USER_B) { throw 'Use distinct sign-in passwords.' }
    if ($Action -eq 'Check') { Write-Output 'Base configuration present. No cloud calls made.'; return }
    if (!$Subscription -or $Group -notmatch '^[a-zA-Z0-9_-]+$' -or $Location -notmatch '^[a-z0-9]+$') { throw 'Check subscription ID, resource group and region.' }
    $Subscription = ([guid]$Subscription).ToString()
    if ((Invoke-Azure account show --query id -o tsv) -ne $Subscription) { throw 'Select the intended Azure subscription with az account set.' }
    if ($Action -eq 'Infrastructure') {
        Invoke-Azure group create -n $Group -l $Location -o none
        $env:MERIDIAN_DB_PASSWORD = $file.POSTGRES_PASSWORD
        Invoke-Azure deployment group create -g $Group -n meridian-infra --parameters azure/infra.bicepparam --query properties.outputs.hostname.value -o tsv
        return
    }
    if ($Tag -notmatch '^[a-z0-9][a-z0-9.-]{0,62}$') { throw 'Specify a unique lowercase release tag.' }
    $client = ([guid]$file.ENTRA_CLIENT_ID).ToString()
    $users = @($file.ENTRA_USER_IDS -split ',' | ForEach-Object { ([guid]$_.Trim()).ToString() })
    if (!$users.Count -or $users -contains [guid]::Empty.ToString() -or $client -eq [guid]::Empty.ToString()) { throw 'Provide Entra client and user object IDs.' }
    $infra = (Invoke-Azure deployment group show -g $Group -n meridian-infra --query properties.outputs -o json) | ConvertFrom-Json
    $server = $infra.server.value
    if ($Action -eq 'Stage') {
        Invoke-Azure acr login -n $infra.registryName.value
        foreach ($part in 'backend','frontend') {
            $image = "$server/$part`:$Tag"
            docker build --platform linux/amd64 -t $image $part
            if ($LASTEXITCODE) { throw "Build failed for $part" }
            docker push $image
            if ($LASTEXITCODE) { throw "Push failed for $part" }
        }
    } else {
        $app = (Invoke-Azure resource show -g $Group --resource-type Microsoft.App/containerApps -n meridian -o json) | ConvertFrom-Json
        $auth = (Invoke-Azure rest --url "https://management.azure.com$($app.id)/authConfigs/current?api-version=2025-01-01" -o json) | ConvertFrom-Json
        $aad = $auth.properties.identityProviders.azureActiveDirectory
        $allowed = $aad.validation.defaultAuthorizationPolicy.allowedPrincipals.identities
        if (!$auth.properties.platform.enabled -or !$aad.enabled -or $aad.registration.clientId -ne $client -or
            $auth.properties.globalValidation.unauthenticatedClientAction -ne 'RedirectToLoginPage' -or
            !$allowed -or (Compare-Object $users $allowed) -or $app.properties.provisioningState -ne 'Succeeded' -or
            $app.properties.template.containers.image -notcontains "$server/frontend`:$Tag" -or
            $app.properties.template.containers.image -notcontains "$server/backend`:$Tag") { throw 'Stage this release and verify Entra access first.' }
    }
    $env:MERIDIAN_RELEASE = @{tag=$Tag;server=$server;dbHost=$infra.dbHost.value;clientId=$client;users=$users;publish=($Action -eq 'Publish')} | ConvertTo-Json -Compress
    $env:MERIDIAN_CREDENTIALS = $credentials | ConvertTo-Json -Compress
    Invoke-Azure deployment group create -g $Group -n meridian-app --parameters azure/app.bicepparam -o none
    Write-Output "$Action complete for $($infra.hostname.value)"
} finally {
    Remove-Item Env:MERIDIAN_DB_PASSWORD,Env:MERIDIAN_RELEASE,Env:MERIDIAN_CREDENTIALS -ErrorAction SilentlyContinue
    Pop-Location
}
