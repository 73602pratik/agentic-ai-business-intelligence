using './app.bicep'
var release = json(readEnvironmentVariable('MERIDIAN_RELEASE'))
param credentials = json(readEnvironmentVariable('MERIDIAN_CREDENTIALS'))
param tag = release.tag
param server = release.server
param dbHost = release.dbHost
param clientId = release.clientId
param approvedUsers = release.users
param publish = release.publish
