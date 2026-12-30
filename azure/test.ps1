# Offline command doubles. No credential files, cloud resources or images are used.
$ErrorActionPreference = 'Stop'
$subscription = '11111111-1111-1111-1111-111111111111'
$user = '22222222-2222-2222-2222-222222222222'

$state = @{enabled=$true;events=@()}
function node {
    $global:LASTEXITCODE = 0
    @{
        API_KEY_USER_A=('a'*32); API_KEY_USER_B=('b'*32); POSTGRES_PASSWORD='dummy'
        BI_PASSWORD_USER_A='one'; BI_PASSWORD_USER_B='two'; DATABRICKS_TOKEN='dummy'
        DATABRICKS_SERVER_HOSTNAME='example'; DATABRICKS_HTTP_PATH='path'; LLM_DATABRICKS_ENDPOINT='endpoint'
        ENTRA_SECRET='dummy'; ENTRA_CLIENT_ID=$subscription; ENTRA_USER_IDS=$user
    } | ConvertTo-Json -Compress
}
function docker { $global:LASTEXITCODE = 0; $state.events += $args[0] }
function az {
    $global:LASTEXITCODE = 0
    switch -Wildcard ($args -join ' ') {
        'account show *' { return $subscription }
        'group create *' { return }
        'acr login *' { return }
        'deployment group show *' { return '{"server":{"value":"test.io"},"registryName":{"value":"test"},"dbHost":{"value":"db"},"hostname":{"value":"example"}}' }
        'resource show *' { return '{"id":"/test","properties":{"provisioningState":"Succeeded","template":{"containers":[{"image":"test.io/frontend:v1"},{"image":"test.io/backend:v1"}]}}}' }
        'rest *' {
            return (@{properties=@{
                platform=@{enabled=$state.enabled}
                globalValidation=@{unauthenticatedClientAction='RedirectToLoginPage'}
                identityProviders=@{azureActiveDirectory=@{
                    enabled=$true;registration=@{clientId=$subscription}
                    validation=@{defaultAuthorizationPolicy=@{allowedPrincipals=@{identities=@($user)}}}
                }}
            }} | ConvertTo-Json -Depth 12 -Compress)
        }
        'deployment group create *' {
            if ($env:MERIDIAN_RELEASE) {
                $release = $env:MERIDIAN_RELEASE | ConvertFrom-Json
                $state.events += "publish=$($release.publish)"
            } else { $state.events += 'infra' }
            return
        }
        default { throw "Unexpected command $args" }
    }
}
foreach ($action in 'Check','Infrastructure','Stage','Publish') {
    & "$PSScriptRoot/deploy.ps1" -Action $action -Subscription $subscription -Tag v1
}
$state.enabled = $false
try {
    & "$PSScriptRoot/deploy.ps1" -Action Publish -Subscription $subscription -Tag v1
    throw 'Missing auth check'
} catch {
    if ($_.Exception.Message -notlike 'Stage this release*') { throw }
}
if (($state.events -join ',') -ne 'infra,build,push,build,push,publish=False,publish=True') { throw 'Wrong deployment order' }
Write-Output 'Offline deployment checks passed.'
