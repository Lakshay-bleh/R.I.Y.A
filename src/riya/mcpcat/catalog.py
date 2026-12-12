"""Built-in registry of well-known MCP servers.

Each entry says how to start the server on this machine (npx, uvx or docker),
which keys it needs, and which arguments to ask for. Remote servers use
streamable HTTP. Package names are those published by each project; a few are
community servers (marked in the note).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EnvVar:
    name: str
    help: str = ""
    required: bool = True
    secret: bool = True


@dataclass(frozen=True)
class ArgSpec:
    name: str
    help: str = ""
    default: str = ""


@dataclass(frozen=True)
class McpEntry:
    id: str
    title: str
    description: str
    category: str
    transport: str = "stdio"  # stdio | http
    npx: tuple = ()  # arguments after `npx -y`
    uvx: tuple = ()  # arguments after `uvx`
    docker: tuple = ()  # arguments after `docker run -i --rm`
    url: str = ""  # http transport; may hold {arg} placeholders
    env: tuple = ()
    args: tuple = ()
    auth_header: str = "Authorization"
    auth_prefix: str = "Bearer "
    note: str = ""

    def runners(self) -> list[str]:
        return [r for r in ("npx", "uvx", "docker") if getattr(self, r)]


def S(id, title, description, category, **kw) -> McpEntry:
    return McpEntry(id, title, description, category, **kw)


def E(name, help="", required=True, secret=True) -> EnvVar:
    return EnvVar(name, help, required, secret)


def Arg(name, help="", default="") -> ArgSpec:
    return ArgSpec(name, help, default)


NPM = "@modelcontextprotocol/"

CATALOG: list[McpEntry] = [
    # -- core / local ----------------------------------------------------------------
    S("filesystem", "Filesystem", "Read, write and search files in folders you allow.", "files",
      npx=(NPM + "server-filesystem", "{path}"), args=(Arg("path", "Folder to allow", "."),)),
    S("git", "Git", "Inspect and operate on a local git repository.", "dev", uvx=("mcp-server-git", "--repository", "{path}"),
      args=(Arg("path", "Repository folder", "."),)),
    S("fetch", "Fetch", "Fetch web pages and turn them into Markdown.", "web", uvx=("mcp-server-fetch",)),
    S("memory", "Memory (knowledge graph)", "A persistent knowledge-graph memory.", "ai", npx=(NPM + "server-memory",)),
    S("sequential-thinking", "Sequential thinking", "Structured step-by-step reasoning scratchpad.", "ai",
      npx=(NPM + "server-sequential-thinking",)),
    S("time", "Time", "Current time and timezone conversion.", "utility", uvx=("mcp-server-time",)),
    S("everything", "Everything (test server)", "Reference server that exercises every MCP feature.", "utility",
      npx=(NPM + "server-everything",)),
    S("desktop-commander", "Desktop Commander", "Terminal commands and file editing.", "files",
      npx=("@wonderwhy-er/desktop-commander",), note="Community server; powerful, review its permissions."),
    S("obsidian", "Obsidian", "Read and write notes in an Obsidian vault (Local REST API plugin).", "notes",
      uvx=("mcp-obsidian",), env=(E("OBSIDIAN_API_KEY", "Obsidian Local REST API plugin key"),), note="Community server."),
    S("deepwiki", "DeepWiki", "Ask questions about any public GitHub repository (no key).", "dev", transport="http", url="https://mcp.deepwiki.com/mcp"),
    S("context7", "Context7 docs", "Up-to-date library documentation for coding.", "dev", npx=("@upstash/context7-mcp",)),
    # -- browsers / web ---------------------------------------------------------------
    S("playwright", "Playwright browser", "Drive a real browser: navigate, click, read pages.", "web", npx=("@playwright/mcp@latest",)),
    S("puppeteer", "Puppeteer browser", "Headless Chrome automation.", "web", npx=(NPM + "server-puppeteer",)),
    S("brave-search", "Brave Search", "Web and local search.", "search", npx=(NPM + "server-brave-search",),
      env=(E("BRAVE_API_KEY", "brave.com/search/api"),)),
    S("duckduckgo", "DuckDuckGo Search", "Web search with no API key.", "search", uvx=("duckduckgo-mcp-server",), note="Community server."),
    S("exa", "Exa search", "Neural web search.", "search", npx=("exa-mcp-server",), env=(E("EXA_API_KEY", "dashboard.exa.ai"),)),
    S("tavily", "Tavily search", "Search built for agents.", "search", npx=("tavily-mcp",), env=(E("TAVILY_API_KEY", "app.tavily.com"),)),
    S("firecrawl", "Firecrawl", "Scrape and crawl sites.", "web", npx=("firecrawl-mcp",), env=(E("FIRECRAWL_API_KEY", "firecrawl.dev"),)),
    S("apify", "Apify actors", "Run scrapers and automations from the Apify store.", "web", npx=("@apify/actors-mcp-server",), env=(E("APIFY_TOKEN", "console.apify.com/settings/integrations"),)),
    S("youtube-transcript", "YouTube transcripts", "Get transcripts of YouTube videos.", "media", npx=("@kimtaeyoon83/mcp-server-youtube-transcript",), note="Community server."),
    # -- databases ----------------------------------------------------------------------
    S("sqlite", "SQLite", "Query a local SQLite database.", "database", uvx=("mcp-server-sqlite", "--db-path", "{db}"), args=(Arg("db", "Path to the .db file"),)),
    S("postgres", "PostgreSQL", "Read-only SQL access to Postgres.", "database", npx=(NPM + "server-postgres", "{connection}"),
      args=(Arg("connection", "postgresql://user:pass@host/db"),), note="Connection string is passed as an argument."),
    S("mysql", "MySQL", "Query a MySQL database.", "database", npx=("@benborla29/mcp-server-mysql",),
      env=(E("MYSQL_HOST", "", True, False), E("MYSQL_USER", "", True, False), E("MYSQL_PASS", "password"), E("MYSQL_DB", "", True, False)), note="Community server."),
    S("mongodb", "MongoDB", "Query and manage MongoDB.", "database", npx=("mongodb-mcp-server",), env=(E("MDB_MCP_CONNECTION_STRING", "mongodb:// connection string"),)),
    S("redis", "Redis", "Read and write Redis keys.", "database", npx=(NPM + "server-redis", "{url}"), args=(Arg("url", "redis://localhost:6379", "redis://localhost:6379"),)),
    S("neon", "Neon Postgres", "Manage Neon projects and branches.", "database", npx=("@neondatabase/mcp-server-neon", "start", "{key}"), args=(Arg("key", "Neon API key"),)),
    S("supabase", "Supabase", "Projects, tables, SQL and edge functions.", "database", npx=("@supabase/mcp-server-supabase@latest",),
      env=(E("SUPABASE_ACCESS_TOKEN", "supabase.com/dashboard/account/tokens"),)),
    S("airtable", "Airtable", "Bases, tables and records.", "database", npx=("airtable-mcp-server",), env=(E("AIRTABLE_API_KEY", "airtable.com/create/tokens"),)),
    # -- source control / dev -----------------------------------------------------------
    S("github", "GitHub", "Repos, issues, pull requests, code search.", "dev", npx=(NPM + "server-github",),
      env=(E("GITHUB_PERSONAL_ACCESS_TOKEN", "github.com/settings/tokens"),)),
    S("github-remote", "GitHub (official remote)", "GitHub's hosted MCP server.", "dev", transport="http", url="https://api.githubcopilot.com/mcp/",
      env=(E("GITHUB_PERSONAL_ACCESS_TOKEN", "github.com/settings/tokens"),)),
    S("gitlab", "GitLab", "Projects, issues and merge requests.", "dev", npx=(NPM + "server-gitlab",), env=(E("GITLAB_PERSONAL_ACCESS_TOKEN", "gitlab -> access tokens"), E("GITLAB_API_URL", "default https://gitlab.com/api/v4", False, False))),
    S("sentry", "Sentry", "Look into errors and releases.", "dev", transport="http", url="https://mcp.sentry.dev/mcp", env=(E("SENTRY_AUTH_TOKEN", "sentry.io/settings/account/api/auth-tokens"),)),
    S("sonarqube", "SonarQube", "Code quality and issues.", "dev", npx=("sonarqube-mcp-server",), env=(E("SONARQUBE_TOKEN"), E("SONARQUBE_URL", "", True, False))),
    S("postman", "Postman", "Collections and API tests.", "dev", npx=("@postman/postman-mcp-server",), env=(E("POSTMAN_API_KEY"),)),
    S("grafana", "Grafana", "Dashboards, alerts and datasources.", "dev", uvx=("mcp-grafana",), env=(E("GRAFANA_URL", "", True, False), E("GRAFANA_API_KEY", "service account token"))),
    S("pagerduty", "PagerDuty", "Incidents, services and on-call.", "dev", uvx=("pagerduty-mcp",), env=(E("PAGERDUTY_USER_API_KEY"),), note="Community server."),
    S("terraform", "Terraform", "Registry lookups and workspace management.", "dev", docker=("hashicorp/terraform-mcp-server",)),
    # -- cloud / infra ----------------------------------------------------------------------
    S("aws", "AWS API", "Call any AWS API through the CLI.", "cloud", uvx=("awslabs.aws-api-mcp-server@latest",), env=(E("AWS_REGION", "e.g. ap-south-1", False, False), E("AWS_PROFILE", "profile from ~/.aws", False, False))),
    S("azure", "Microsoft Azure", "Azure resources via the Azure MCP server.", "cloud", npx=("@azure/mcp@latest", "server", "start")),
    S("gcloud", "Google Cloud (gcloud)", "Run gcloud commands.", "cloud", npx=("@google-cloud/gcloud-mcp",)),
    S("kubernetes", "Kubernetes", "kubectl-style cluster management.", "cloud", npx=("mcp-server-kubernetes",)),
    S("docker", "Docker", "Containers, images and volumes.", "cloud", uvx=("mcp-server-docker",), note="Community server."),
    S("cloudflare", "Cloudflare", "Workers, DNS, KV, R2 and more.", "cloud", transport="http", url="https://bindings.mcp.cloudflare.com/mcp",
      env=(E("CLOUDFLARE_API_TOKEN", "dash.cloudflare.com/profile/api-tokens"),)),
    S("vercel", "Vercel", "Projects, deployments and logs.", "cloud", transport="http", url="https://mcp.vercel.com", env=(E("VERCEL_TOKEN", "vercel.com/account/tokens"),)),
    S("netlify", "Netlify", "Sites, deploys and env vars.", "cloud", npx=("@netlify/mcp",), env=(E("NETLIFY_PERSONAL_ACCESS_TOKEN"),)),
    S("firebase", "Firebase", "Firebase projects, Firestore and Auth.", "cloud", npx=("firebase-tools@latest", "mcp")),
    # -- communication ----------------------------------------------------------------------------
    S("slack", "Slack", "Channels, messages and users.", "chat", npx=(NPM + "server-slack",), env=(E("SLACK_BOT_TOKEN", "xoxb- bot token"), E("SLACK_TEAM_ID", "T0123...", True, False))),
    S("discord", "Discord", "Send and read Discord messages.", "chat", npx=("mcp-discord",), env=(E("DISCORD_TOKEN", "bot token"),), note="Community server."),
    S("telegram", "Telegram", "Telegram messages via your account.", "chat", uvx=("mcp-telegram",), env=(E("TELEGRAM_API_ID", "", True, False), E("TELEGRAM_API_HASH")), note="Community server; needs a one-time login."),
    S("gmail", "Gmail", "Read and send mail.", "email", npx=("@gongrzhe/server-gmail-autoauth-mcp",), note="Community server; first run opens a Google sign-in."),
    S("twilio", "Twilio", "SMS, voice and more.", "chat", npx=("@twilio-alpha/mcp",), args=(Arg("credentials", "ACCOUNT_SID/API_KEY:API_SECRET"),), note="Credentials passed as an argument."),
    # -- productivity ---------------------------------------------------------------------------------
    S("gdrive", "Google Drive", "Search and read Drive files.", "docs", npx=(NPM + "server-gdrive",), note="Needs Google OAuth credentials on first run."),
    S("google-calendar", "Google Calendar", "Events and availability.", "calendar", npx=("@cocal/google-calendar-mcp",), note="Community server; Google OAuth on first run."),
    S("google-sheets", "Google Sheets", "Read and edit spreadsheets.", "docs", uvx=("mcp-google-sheets@latest",), env=(E("SERVICE_ACCOUNT_PATH", "service-account JSON path", True, False),), note="Community server."),
    S("notion", "Notion", "Pages, databases and blocks.", "docs", npx=("@notionhq/notion-mcp-server",), env=(E("NOTION_TOKEN", "notion.so/my-integrations"),)),
    S("linear", "Linear", "Issues and projects.", "project", transport="http", url="https://mcp.linear.app/mcp", env=(E("LINEAR_API_KEY", "linear.app/settings/api"),)),
    S("atlassian", "Jira + Confluence", "Issues, pages and search.", "project", uvx=("mcp-atlassian",),
      env=(E("JIRA_URL", "https://you.atlassian.net", True, False), E("JIRA_USERNAME", "", True, False), E("JIRA_API_TOKEN"),
           E("CONFLUENCE_URL", "https://you.atlassian.net/wiki", False, False), E("CONFLUENCE_USERNAME", "", False, False), E("CONFLUENCE_API_TOKEN", "", False))),
    S("trello", "Trello", "Boards, lists and cards.", "project", npx=("@delorenj/mcp-server-trello",), env=(E("TRELLO_API_KEY"), E("TRELLO_TOKEN")), note="Community server."),
    S("todoist", "Todoist", "Tasks and projects.", "project", npx=("@doist/todoist-ai",), env=(E("TODOIST_API_KEY"),)),
    S("asana", "Asana", "Tasks and projects.", "project", transport="http", url="https://mcp.asana.com/mcp", env=(E("ASANA_TOKEN", "app.asana.com/0/my-apps"),)),
    S("figma", "Figma", "Read designs and components.", "design", npx=("figma-developer-mcp", "--stdio"), env=(E("FIGMA_API_KEY", "figma.com -> Settings -> Security"),), note="Community server."),
    S("hubspot", "HubSpot", "CRM contacts, companies and deals.", "crm", npx=("@hubspot/mcp-server",), env=(E("PRIVATE_APP_ACCESS_TOKEN"),)),
    S("shopify", "Shopify dev", "Shopify docs and API schemas.", "commerce", npx=("@shopify/dev-mcp@latest",)),
    S("stripe", "Stripe", "Customers, payments, invoices.", "payments", npx=("@stripe/mcp", "--tools=all", "--api-key={env.STRIPE_SECRET_KEY}"),
      env=(E("STRIPE_SECRET_KEY", "use a restricted key"),)),
    # -- home / media / automation -----------------------------------------------------------------------
    S("home-assistant", "Home Assistant", "Control your smart home (HA's built-in MCP server).", "smart home", transport="http", url="{url}/api/mcp",
      args=(Arg("url", "Home Assistant URL, e.g. http://homeassistant.local:8123"),), env=(E("HA_TOKEN", "long-lived access token"),)),
    S("spotify", "Spotify", "Playback and playlists.", "media", uvx=("spotify-mcp",), env=(E("SPOTIFY_CLIENT_ID", "", True, False), E("SPOTIFY_CLIENT_SECRET")), note="Community server."),
    S("zapier", "Zapier", "Thousands of app actions through Zapier.", "automation", transport="http", url="https://mcp.zapier.com/api/mcp/mcp", env=(E("ZAPIER_MCP_KEY", "mcp.zapier.com"),)),
    S("n8n", "n8n", "Workflows and nodes.", "automation", npx=("n8n-mcp",), env=(E("N8N_API_URL", "", True, False), E("N8N_API_KEY"))),
    S("escanor", "Escanor", "Hundreds of connected services, vault and approvals.", "automation", transport="http", url="https://mcp.escanor.in/",
      env=(E("ESCANOR_API_KEY", "your Escanor MCP key"),)),
]

BY_ID = {entry.id: entry for entry in CATALOG}


def search(text: str = "") -> list[McpEntry]:
    needle = text.lower().strip()

    if not needle:
        return list(CATALOG)

    return [e for e in CATALOG if needle in f"{e.id} {e.title} {e.description} {e.category}".lower()]


def get(name: str) -> McpEntry | None:
    return BY_ID.get(name)
