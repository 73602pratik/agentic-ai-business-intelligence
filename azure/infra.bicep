param location string = resourceGroup().location
@secure()
param dbPassword string
var suffix = uniqueString(resourceGroup().id)

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'meridian${suffix}'
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}
resource pull 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'meridian-pull'
  location: location
}
var role = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
resource grant 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, pull.id, role)
  properties: {
    principalId: pull.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: role
  }
}

resource network 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: 'meridian-net'
  location: location
  properties: {
    addressSpace: { addressPrefixes: ['10.42.0.0/16'] }
    subnets: [for subnet in [
      { name: 'apps', cidr: '10.42.0.0/23', service: 'Microsoft.App/environments' }
      { name: 'db', cidr: '10.42.2.0/27', service: 'Microsoft.DBforPostgreSQL/flexibleServers' }
    ]: {
      name: subnet.name
      properties: {
        addressPrefix: subnet.cidr
        delegations: [{ name: 'service', properties: { serviceName: subnet.service } }]
      }
    }]
  }
}
resource zone 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: 'meridian.private.postgres.database.azure.com'
  location: 'global'
}
resource link 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: zone
  name: 'meridian-link'
  location: 'global'
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: network.id }
  }
}
resource db 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'meridian-${suffix}'
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'meridianowner'
    administratorLoginPassword: dbPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7 }
    network: {
      delegatedSubnetResourceId: '${network.id}/subnets/db'
      privateDnsZoneArmResourceId: zone.id
      publicNetworkAccess: 'Disabled'
    }
  }
  dependsOn: [link]
}
resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: db
  name: 'meridian'
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}
resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'meridian-env'
  location: location
  properties: {
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
    vnetConfiguration: {
      infrastructureSubnetId: '${network.id}/subnets/apps'
      internal: false
    }
  }
}
output registryName string = registry.name
output server string = registry.properties.loginServer
output dbHost string = db.properties.fullyQualifiedDomainName
output hostname string = 'meridian.${environment.properties.defaultDomain}'
