param location string = resourceGroup().location
param tag string
param server string
param dbHost string
param clientId string
@minLength(1)
param approvedUsers array
@secure()
param credentials object
param publish bool = false

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' existing = {
  name: 'meridian-env'
}
resource pull 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'meridian-pull'
}
var db = [
  { name: 'POSTGRES_HOST', value: dbHost }
  { name: 'POSTGRES_DB', value: 'meridian' }
  { name: 'POSTGRES_USER', value: 'meridianowner' }
  { name: 'POSTGRES_PASSWORD', secretRef: 'postgres-password' }
  { name: 'PGSSLMODE', value: 'verify-full' }
  { name: 'PGSSLROOTCERT', value: '/etc/ssl/certs/ca-certificates.crt' }
]
var apiImage = '${server}/backend:${tag}'
var ready = { path: '/api/v1/health/ready', port: 8000, scheme: 'HTTP' }
resource app 'Microsoft.App/containerApps@2025-01-01' = {
  name: 'meridian'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${pull.id}': {} }
  }
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [{ server: server, identity: pull.id }]
      secrets: [for key in [
        'POSTGRES_PASSWORD'
        'API_KEY_USER_A'
        'API_KEY_USER_B'
        'BI_PASSWORD_USER_A'
        'BI_PASSWORD_USER_B'
        'DATABRICKS_TOKEN'
        'ENTRA_SECRET'
      ]: {
        name: replace(toLower(key), '_', '-')
        // Dynamic indexing of the secure object is not recognized by the linter.
        #disable-next-line use-secure-value-for-secure-inputs
        value: credentials[key]
      }]
      ingress: {
        external: publish
        allowInsecure: false
        targetPort: 3000
        transport: 'auto'
      }
    }
    template: {
      scale: { minReplicas: 0, maxReplicas: 1 }
      initContainers: [{
        name: 'migrate'
        image: apiImage
        command: ['python', '-m', 'alembic', 'upgrade', 'head']
        env: db
        resources: { cpu: json('0.5'), memory: '1Gi' }
      }]
      containers: [
        {
          name: 'backend'
          image: apiImage
          resources: { cpu: 1, memory: '2Gi' }
          env: concat(db, [
            { name: 'APP_ENV', value: 'production' }
            { name: 'APP_DEBUG', value: 'false' }
            { name: 'API_KEY_USER_A', secretRef: 'api-key-user-a' }
            { name: 'API_KEY_USER_B', secretRef: 'api-key-user-b' }
            { name: 'DATABRICKS_TOKEN', secretRef: 'databricks-token' }
            { name: 'DATABRICKS_SERVER_HOSTNAME', value: credentials.DATABRICKS_SERVER_HOSTNAME }
            { name: 'DATABRICKS_HTTP_PATH', value: credentials.DATABRICKS_HTTP_PATH }
            { name: 'LLM_DATABRICKS_ENDPOINT', value: credentials.LLM_DATABRICKS_ENDPOINT }
            { name: 'DATABRICKS_AUTH_TYPE', value: 'pat' }
            { name: 'LLM_DATABRICKS_AUTH', value: 'pat' }
          ])
          probes: [
            { type: 'Startup', httpGet: ready, timeoutSeconds: 8, periodSeconds: 10, failureThreshold: 24 }
            { type: 'Readiness', httpGet: ready, timeoutSeconds: 8, periodSeconds: 10 }
          ]
        }
        {
          name: 'frontend'
          image: '${server}/frontend:${tag}'
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'BI_PUBLIC_HOST', value: 'meridian.${environment.properties.defaultDomain}' }
            { name: 'BI_BACKEND_URL', value: 'http://127.0.0.1:8000' }
            { name: 'BI_API_KEY_USER_A', secretRef: 'api-key-user-a' }
            { name: 'BI_API_KEY_USER_B', secretRef: 'api-key-user-b' }
            { name: 'BI_PASSWORD_USER_A', secretRef: 'bi-password-user-a' }
            { name: 'BI_PASSWORD_USER_B', secretRef: 'bi-password-user-b' }
          ]
        }
      ]
    }
  }
}
resource auth 'Microsoft.App/containerApps/authConfigs@2025-01-01' = {
  parent: app
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: clientId
          clientSecretSettingName: 'entra-secret'
          openIdIssuer: uri(az.environment().authentication.loginEndpoint, '${tenant().tenantId}/v2.0')
        }
        validation: {
          defaultAuthorizationPolicy: {
            allowedPrincipals: { identities: approvedUsers }
          }
        }
      }
    }
  }
}
