"""Cloud platforms, databases, infrastructure and identity."""

from riya.connectors.dsl import A, P, R, basic, bearer, cursor, header, link, noauth, offset, page, query

PROVIDERS = [
    P("aws", "AWS (via CLI)", "cloud", "https://aws.amazon.com", noauth(),
      note="AWS requests need SigV4 signing. Use the aws CLI through os.run, or install boto3. Spec listed for discovery.", res=[]),
    P("azure", "Microsoft Azure", "cloud", "https://management.azure.com", bearer(help="az account get-access-token"),
      test="/subscriptions?api-version=2022-12-01", res=[
        A("subscriptions", "GET", "/subscriptions", filters="api-version*", items="value"),
        A("resource_groups", "GET", "/subscriptions/{sub}/resourcegroups", filters="api-version*", items="value"),
        A("resources", "GET", "/subscriptions/{sub}/resources", filters="api-version*", items="value"),
      ]),
    P("gcp", "Google Cloud", "cloud", "https://cloudresourcemanager.googleapis.com/v1", bearer(help="gcloud auth print-access-token"), res=[
        A("projects", "GET", "/projects", items="projects"),
        A("project", "GET", "/projects/{project}"),
      ]),
    P("hetzner", "Hetzner Cloud", "cloud", "https://api.hetzner.cloud/v1", bearer(help="console.hetzner.cloud -> Security -> API tokens"), test="/servers", res=[
        R("servers", "/servers", item="/servers/{id}", items="servers", ops="lgcud", update="PUT", fields="name* server_type* image* location"),
        R("ssh_keys", "/ssh_keys", item="/ssh_keys/{id}", items="ssh_keys", fields="name* public_key*", update="PUT"),
        R("volumes", "/volumes", item="/volumes/{id}", items="volumes", ops="lgcd", fields="name* size:int* location"),
      ]),
    P("vultr", "Vultr", "cloud", "https://api.vultr.com/v2", bearer(help="my.vultr.com/settings/#settingsapi"), test="/account", res=[
        R("instances", "/instances", item="/instances/{id}", items="instances", fields="region* plan* os_id:int label", update="PATCH"),
        R("domains", "/domains", item="/domains/{domain}", items="domains", ops="lgcd", fields="domain*"),
      ]),
    P("linode", "Linode (Akamai)", "cloud", "https://api.linode.com/v4", bearer(help="cloud.linode.com/profile/tokens"), test="/profile", res=[
        R("instances", "/linode/instances", item="/linode/instances/{id}", items="data", update="PUT", fields="label region* type* image", paging=page("page", "page_size")),
        R("domains", "/domains", item="/domains/{id}", items="data", update="PUT", fields="domain* type*"),
      ]),
    P("ovhcloud", "OVHcloud", "cloud", "https://eu.api.ovh.com/1.0", header("X-Ovh-Application"), note="OVH needs signed requests; use request with signature headers.", res=[]),
    P("coolify", "Coolify", "hosting", "{url}/api/v1", bearer(help="Coolify -> Keys & Tokens"), test="/servers", res=[
        A("servers", "GET", "/servers"), A("applications", "GET", "/applications"), A("deploy", "GET", "/deploy", filters="uuid force"),
      ]),
    P("supabase", "Supabase", "database", "https://api.supabase.com/v1", bearer(help="supabase.com/dashboard/account/tokens"), test="/projects", res=[
        R("projects", "/projects", item="/projects/{ref}", ops="lgc", fields="name* organization_id* region* db_pass*"),
        A("project_api_keys", "GET", "/projects/{ref}/api-keys"),
        A("run_query", "POST", "/projects/{ref}/database/query", fields="query*", kind="write", desc="Run SQL on a project"),
        R("functions", "/projects/{ref}/functions", item="/projects/{ref}/functions/{slug}", ops="lgd"),
      ]),
    P("neon", "Neon", "database", "https://console.neon.tech/api/v2", bearer(help="console.neon.tech/app/settings/api-keys"), test="/projects", res=[
        R("projects", "/projects", item="/projects/{project_id}", items="projects", fields="project:obj*", update="PATCH"),
        R("branches", "/projects/{project_id}/branches", item="/projects/{project_id}/branches/{branch_id}", items="branches", fields="branch:obj", update="PATCH"),
      ]),
    P("planetscale", "PlanetScale", "database", "https://api.planetscale.com/v1", header("Authorization", "", help="service token id:token"), res=[
        A("organizations", "GET", "/organizations", items="data"), A("databases", "GET", "/organizations/{org}/databases", items="data"),
      ]),
    P("mongodb-atlas", "MongoDB Atlas", "database", "https://cloud.mongodb.com/api/atlas/v2", basic("public_key:private_key (Atlas API keys)"),
      headers={"Accept": "application/vnd.atlas.2023-01-01+json"}, test="/groups", res=[
        R("projects", "/groups", item="/groups/{groupId}", items="results", ops="lgcd", fields="name* orgId*"),
        R("clusters", "/groups/{groupId}/clusters", item="/groups/{groupId}/clusters/{clusterName}", items="results", update="PATCH", fields="name* providerSettings:obj"),
        R("db_users", "/groups/{groupId}/databaseUsers", item="/groups/{groupId}/databaseUsers/admin/{username}", items="results", fields="username* password* roles:list*", update="PATCH"),
        R("ip_access", "/groups/{groupId}/accessList", item="/groups/{groupId}/accessList/{entry}", items="results", ops="lcd", fields="ipAddress comment"),
      ]),
    P("redis-cloud", "Redis Cloud", "database", "https://api.redislabs.com/v1", header("x-api-secret-key"), res=[A("subscriptions", "GET", "/subscriptions", items="subscriptions")]),
    P("cockroachdb", "CockroachDB Cloud", "database", "https://cockroachlabs.cloud/api/v1", bearer(help="cockroachlabs.cloud -> API access"), res=[
        A("clusters", "GET", "/clusters", items="clusters"), A("cluster", "GET", "/clusters/{id}")]),
    P("clickhouse", "ClickHouse Cloud", "database", "https://api.clickhouse.cloud/v1", basic("key_id:key_secret"), res=[
        A("organizations", "GET", "/organizations", items="result"), A("services", "GET", "/organizations/{org}/services", items="result")]),
    P("pinecone", "Pinecone", "vector db", "https://api.pinecone.io", header("Api-Key"), headers={"X-Pinecone-API-Version": "2024-07"}, test="/indexes", res=[
        A("indexes", "GET", "/indexes", items="indexes"), A("describe_index", "GET", "/indexes/{name}"),
        A("create_index", "POST", "/indexes", fields="name* dimension:int* metric spec:obj*"), A("delete_index", "DELETE", "/indexes/{name}", kind="destructive")]),
    P("qdrant", "Qdrant", "vector db", "{url}", header("api-key"), test="/collections", res=[
        A("collections", "GET", "/collections", items="result.collections"), A("collection", "GET", "/collections/{name}"),
        A("create_collection", "PUT", "/collections/{name}", fields="vectors*:obj"), A("delete_collection", "DELETE", "/collections/{name}", kind="destructive")]),
    P("weaviate", "Weaviate", "vector db", "{url}/v1", bearer(), test="/schema", res=[A("schema", "GET", "/schema"), A("objects", "GET", "/objects", items="objects", filters="class limit:int")]),
    P("elasticsearch", "Elasticsearch", "search", "{url}", header("Authorization", "ApiKey "), test="/_cluster/health", res=[
        A("health", "GET", "/_cluster/health"), A("indices", "GET", "/_cat/indices", filters="format"), A("search", "POST", "/{index}/_search", fields="query:obj size:int", kind="write"),
        A("delete_index", "DELETE", "/{index}", kind="destructive")]),
    P("algolia", "Algolia", "search", "https://{application_id}-dsn.algolia.net/1", header("X-Algolia-API-Key"), headers={}, res=[
        A("indexes", "GET", "/indexes", items="items"), A("search", "POST", "/indexes/{index}/query", fields="query*", kind="write")]),
    P("auth0", "Auth0", "identity", "https://{domain}/api/v2", bearer(help="Management API token"), test="/users?per_page=1", res=[
        R("users", "/users", item="/users/{id}", fields="email* password connection*", paging=page("page", "per_page")),
        R("clients", "/clients", item="/clients/{client_id}", fields="name*"),
        R("roles", "/roles", item="/roles/{id}", fields="name* description")]),
    P("okta", "Okta", "identity", "{domain}/api/v1", header("Authorization", "SSWS "), test="/users?limit=1", res=[
        R("users", "/users", item="/users/{id}", ops="lgcu", update="POST", fields="profile:obj*"),
        R("groups", "/groups", item="/groups/{id}", fields="profile:obj*", update="PUT")]),
    P("clerk", "Clerk", "identity", "https://api.clerk.com/v1", bearer(help="Clerk dashboard -> API keys"), test="/users?limit=1", res=[
        R("users", "/users", item="/users/{id}", ops="lgcud", fields="email_address:list first_name last_name", update="PATCH"),
        R("organizations", "/organizations", item="/organizations/{id}", items="data", ops="lgd")]),
    P("workos", "WorkOS", "identity", "https://api.workos.com", bearer(), res=[A("organizations", "GET", "/organizations", items="data"), A("users", "GET", "/user_management/users", items="data")]),
    P("keycloak", "Keycloak", "identity", "{url}/admin/realms/{realm}", bearer(help="admin access token"), test="/users?max=1", res=[
        R("users", "/users", item="/users/{id}", update="PUT", fields="username* email firstName lastName enabled:bool"),
        R("clients", "/clients", item="/clients/{id}", update="PUT", fields="clientId*")]),
    P("doppler", "Doppler", "secrets", "https://api.doppler.com/v3", bearer(), test="/me", res=[
        A("projects", "GET", "/projects", items="projects"), A("secrets", "GET", "/configs/config/secrets", filters="project* config*"),
        A("set_secrets", "POST", "/configs/config/secrets", fields="project* config* secrets*:obj")]),
    P("infisical", "Infisical", "secrets", "https://app.infisical.com/api", bearer(), res=[
        A("secrets", "GET", "/v3/secrets/raw", filters="workspaceId* environment* secretPath", items="secrets"),
        A("create_secret", "POST", "/v3/secrets/raw/{name}", fields="workspaceId* environment* secretValue*")]),
    P("hashicorp-vault", "HashiCorp Vault", "secrets", "{url}/v1", header("X-Vault-Token"), test="/sys/health", res=[
        A("read", "GET", "/{path}", desc="Read a secret path"), A("write", "POST", "/{path}", fields="data*:obj"), A("list", "GET", "/{path}", filters="list", desc="List keys")]),
    P("kubernetes", "Kubernetes API", "containers", "{url}", bearer(help="kubectl create token"), test="/version", res=[
        A("namespaces", "GET", "/api/v1/namespaces", items="items"), A("pods", "GET", "/api/v1/namespaces/{namespace}/pods", items="items"),
        A("deployments", "GET", "/apis/apps/v1/namespaces/{namespace}/deployments", items="items"),
        A("scale", "PATCH", "/apis/apps/v1/namespaces/{namespace}/deployments/{name}/scale", fields="spec*:obj"),
        A("delete_pod", "DELETE", "/api/v1/namespaces/{namespace}/pods/{name}", kind="destructive")]),
    P("portainer", "Portainer", "containers", "{url}/api", header("X-API-Key"), test="/endpoints", res=[A("endpoints", "GET", "/endpoints"), A("containers", "GET", "/endpoints/{id}/docker/containers/json")]),
    P("rancher", "Rancher", "containers", "{url}/v3", bearer(), test="/clusters", res=[A("clusters", "GET", "/clusters", items="data"), A("projects", "GET", "/projects", items="data")]),
    P("godaddy", "GoDaddy", "domains", "https://api.godaddy.com/v1", header("Authorization", "sso-key ", help="developer.godaddy.com/keys (key:secret)"), test="/domains", res=[
        A("domains", "GET", "/domains"), A("records", "GET", "/domains/{domain}/records"), A("set_records", "PUT", "/domains/{domain}/records/{type}/{name}", fields="records*:list")]),
    P("dns-over-https", "Cloudflare DNS (public)", "domains", "https://cloudflare-dns.com", noauth(), headers={"Accept": "application/dns-json"}, test="/dns-query?name=example.com&type=A", verified=True, res=[
        A("lookup", "GET", "/dns-query", filters="name* type", desc="DNS lookup over HTTPS")]),
]
