// Resource-group scoped resources. Identity ordering for the container app follows the precreated-identity pattern:
// user-assigned identity -> registry -> AcrPull -> container app (registry auth uses that identity).
param location string
param tags object
param resourceToken string
param principalId string
param principalType string
param fabricCapacityAdmin string
param fabricCapacitySku string
@secure()
param mcpApiKey string
param gptModelName string
param gptModelVersion string
param gptCapacity int
param decisionCapacity int
@description('Optional CIDR ranges allowed to reach the MCP server (empty = open to the internet, API key only).')
param allowedIpRanges array = []
@description('Image deployed by `azd deploy` (SERVICE_MCP_IMAGE_NAME); keeps the running image on re-provision.')
param mcpImageName string = ''

var azureAiUserRoleId = '53ca6127-db72-4b80-b1b0-d745d6d5456d' // Foundry User
var acrPullRoleId = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var accountName = 'ai-awclaude-${resourceToken}'
var projectName = 'aw-claude'
// Deployment names must not contain the reserved word "microsoft".
var decisionDeployment = 'decision-router'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-awclaude-${resourceToken}'
  location: location
  tags: tags
  properties: { retentionInDays: 30, sku: { name: 'PerGB2018' } }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-awclaude-${resourceToken}'
  location: location
  tags: tags
  kind: 'web'
  properties: { Application_Type: 'web', WorkspaceResourceId: logs.id }
}

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: accountName
  location: location
  tags: tags
  sku: { name: 'S0' }
  kind: 'AIServices'
  identity: { type: 'SystemAssigned' }
  properties: {
    allowProjectManagement: true
    customSubDomainName: accountName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true
  }
}

resource gptDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: gptModelName
  sku: { name: 'GlobalStandard', capacity: gptCapacity }
  properties: { model: { format: 'OpenAI', name: gptModelName, version: gptModelVersion } }
}

resource decision 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: decisionDeployment
  sku: { name: 'GlobalStandard', capacity: decisionCapacity }
  properties: { model: { format: 'Microsoft', name: 'Microsoft-Decision-1.1', version: '1' } }
  dependsOn: [gptDeployment]
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: account
  name: projectName
  location: location
  identity: { type: 'SystemAssigned' }
  properties: { displayName: 'Adventure Works for Claude', description: 'Adventure Works MCP orchestrator' }
  dependsOn: [decision]
}

resource appInsightsConnection 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = {
  parent: project
  name: 'appinsights'
  properties: {
    category: 'AppInsights'
    target: appInsights.id
    authType: 'ApiKey'
    isSharedToAll: true
    credentials: { key: appInsights.properties.ConnectionString }
    metadata: { ApiType: 'Azure', ResourceId: appInsights.id }
  }
}

// Foundry User (formerly Azure AI User) on the account covers the projects (agents) and the decision endpoint.
resource developerAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(account.id, principalId, azureAiUserRoleId)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiUserRoleId)
    principalId: principalId
    principalType: principalType
  }
}

resource fabricCapacity 'Microsoft.Fabric/capacities@2023-11-01' = {
  name: 'fcawclaude${resourceToken}'
  location: location
  tags: tags
  sku: { name: fabricCapacitySku, tier: 'Fabric' }
  properties: { administration: { members: [fabricCapacityAdmin] } }
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-awclaude-${resourceToken}'
  location: location
  tags: tags
}

resource identityAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(account.id, identity.id, azureAiUserRoleId)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiUserRoleId)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'crawclaude${resourceToken}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false, publicNetworkAccess: 'Enabled' }
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, acrPullRoleId)
  scope: registry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRoleId)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-awclaude-${resourceToken}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-aw-mcp-${resourceToken}'
  location: location
  tags: union(tags, { 'azd-service-name': 'mcp' })
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  dependsOn: [acrPull]
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        ipSecurityRestrictions: [for (cidr, i) in allowedIpRanges: {
          name: 'allow-${i}'
          action: 'Allow'
          ipAddressRange: cidr
        }]
      }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
      secrets: [
        { name: 'mcp-api-key', value: mcpApiKey }
        { name: 'appinsights-connection-string', value: appInsights.properties.ConnectionString }
      ]
    }
    template: {
      containers: [{
        name: 'mcp'
        // Public bootstrap image on first provision; `azd deploy mcp` replaces it with the app image from the registry.
        image: empty(mcpImageName) ? 'mcr.microsoft.com/k8se/quickstart:latest' : mcpImageName
        resources: { cpu: json('1.0'), memory: '2Gi' }
        env: [
          { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
          { name: 'FOUNDRY_PROJECT_ENDPOINT', value: 'https://${accountName}.services.ai.azure.com/api/projects/${projectName}' }
          { name: 'FOUNDRY_ACCOUNT_ENDPOINT', value: 'https://${accountName}.services.ai.azure.com' }
          { name: 'DECISION_DEPLOYMENT', value: decisionDeployment }
          { name: 'MCP_API_KEY', secretRef: 'mcp-api-key' }
          { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection-string' }
        ]
      }]
      // Exactly one replica: jobs are kept in memory and polled by job id.
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

output accountName string = account.name
output accountEndpoint string = 'https://${accountName}.services.ai.azure.com'
output projectId string = project.id
output projectPrincipalId string = project.identity.principalId
output projectEndpoint string = 'https://${accountName}.services.ai.azure.com/api/projects/${projectName}'
output decisionDeployment string = decisionDeployment
output fabricCapacityName string = fabricCapacity.name
output fabricCapacityId string = fabricCapacity.id
output registryEndpoint string = registry.properties.loginServer
output identityClientId string = identity.properties.clientId
output mcpUrl string = 'https://${app.properties.configuration.ingress.fqdn}/mcp'
