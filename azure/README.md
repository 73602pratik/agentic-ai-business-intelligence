# Meridian on Azure

Use a dedicated resource group in public Azure. This path is independent of Docker Compose,
Cloudflare and local ports. Azure supplies the HTTPS hostname. One Consumption container app
runs Next.js and FastAPI together. Only Next.js receives ingress. PostgreSQL Flexible Server
uses a delegated subnet and private DNS. The backend and Alembic use libpq certificate and
hostname verification. A managed identity pulls images from the Basic registry.

## Before spending money

Check region availability, subscription quotas and pricing for B1ms PostgreSQL, 32 GiB storage,
ACR Basic, networking and Container Apps. The database and registry can cost money even at
zero app replicas. Databricks usage is separate. Set a budget alert and confirm the subscription.
Use current Azure CLI with Bicep, Docker Desktop in Linux mode, Node 22.14+ and PowerShell.
Use a subscription with Microsoft.App, Microsoft.Network, Microsoft.DBforPostgreSQL,
Microsoft.ManagedIdentity and Microsoft.ContainerRegistry registered. The operator needs resource
creation, role assignment, registry push and Entra application registration permissions.

From the repository root, use a dedicated PowerShell session. Run
`npm --prefix frontend run setup:production` only if the root `.env.production` is absent.
Set the four Databricks entries including a dedicated PAT. Keep the generated passwords and keys.
Keep this file private. The launcher uses secure ARM parameters and Container Apps secrets.
Avoid debug tracing, parameter exports and committing compiled parameter files.

```powershell
./azure/test.ps1
./azure/deploy.ps1 -Action Check
```

If local scripts are disabled, use `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File azure/test.ps1`
or the same prefix with `azure/deploy.ps1` and the indicated arguments, subject to your device policy.

## Provision and stage

```powershell
az login
az account list -o table
$sub = Read-Host 'Azure subscription ID'
az account set --subscription $sub
$options = @{Subscription=$sub; Group='meridian-rg'; Location='centralindia'}
./azure/deploy.ps1 @options -Action Infrastructure
```

Infrastructure creates billable resources and prints the hostname. In the same tenant, create
a single-tenant Microsoft Entra app registration with a **Web** redirect URI of
`https://<hostname>/.auth/login/aad/callback`. Enable ID tokens. In Enterprise applications
require assignment and assign approved users. Add these lines to the private root file with
real values, using the client secret **value** and user object IDs from this tenant.

```dotenv
ENTRA_CLIENT_ID=
ENTRA_SECRET=
ENTRA_USER_IDS=
```

Use comma-separated GUIDs for multiple users. Each approved visitor still needs an individual
Meridian account. The two existing account histories are separate. Do not share accounts.

```powershell
$tag = git rev-parse --short=12 HEAD
./azure/deploy.ps1 @options -Action Stage -Tag $tag
```

Stage builds and pushes both Linux images from the working tree. Use a clean reviewed commit
and a fresh tag each time. Stage sets internal ingress, taking any previous public release offline.
Check the Azure portal for successful provisioning, healthy revisions, Entra settings and correct
user assignments. Allow time for AcrPull propagation. Back up before updates. The init container
runs Alembic on replica startup. Keep migrations backward compatible and serialize deployments.
The initial configuration uses the database owner for migrations and runtime. Separate those
roles before using sensitive production data.

## Publish and verify

```powershell
./azure/deploy.ps1 @options -Action Publish -Tag $tag
```

Publish checks the staged images and authentication policy before enabling external HTTPS.
In a private browser verify anonymous requests to / and /api/session require Microsoft login.
Test denial for an unassigned user, then sign in as an approved user and check both Meridian
accounts separately. Verify a streaming query, saved history and sign-out. A live question
can incur charges. Check cold-start latency after scale-to-zero. The PC can then be switched off.

To withdraw access, switch ingress to internal in the Azure portal. This does not stop billing.
For rollback, stage and publish a compatible reviewed commit under a new tag. Database changes
persist. For permanent teardown export required data, verify the dedicated resource group
contents, delete that group and remove the Entra registration and unused PAT.
