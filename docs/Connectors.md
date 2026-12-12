# Connectors

This file is generated (`python -m riya.connectors.docs`). Do not edit it by hand.

- **69 MCP servers** in the catalogue (`riya connect mcp catalog`)
- **213 provider specs**, 208 with tools, **1138 operations** (`riya connect providers`)
- Any OpenAPI 3 document becomes a provider with `riya connect openapi <url-or-file>`
- Your own specs: JSON or YAML files in `~/.riya/providers/` (same shape as `riya.connectors.spec`)

Every provider operation is a tool named `<connection>.<operation>`; reads run, writes ask first, are previewed (old -> new), recorded in `riya changes` and can be undone where the service allows. Specs come from each service's public API documentation. The ones marked *verified* were exercised against the live API; the rest are covered by mocked tests, so treat an unverified endpoint as likely-right rather than proven.

## Provider specs


### Accounting

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `quickbooks` | QuickBooks | bearer | 2 | realm |
| `xero` | Xero | bearer | 3 |  |

### Ai

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `anthropic` | Anthropic | header | 2 |  |
| `deepseek` | DeepSeek | bearer | 2 |  |
| `google-gemini` | Google Gemini | header | 2 |  |
| `groq` | Groq | bearer | 2 |  |
| `hugging-face` | Hugging Face | bearer | 4 |  |
| `langfuse` | Langfuse | basic | 2 | url |
| `mistral` | Mistral | bearer | 2 |  |
| `ollama` | Ollama (local) | none | 4 |  |
| `openai` | OpenAI | bearer | 3 |  |
| `openrouter` | OpenRouter | bearer | 2 |  |
| `perplexity` | Perplexity | bearer | 1 |  |
| `replicate` | Replicate | bearer | 3 |  |
| `xai` | xAI | bearer | 2 |  |

### Analytics

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `amplitude` | Amplitude | basic | 2 |  |
| `google-analytics` | Google Analytics 4 | bearer | 1 |  |
| `mixpanel` | Mixpanel | basic | 1 |  |
| `posthog` | PostHog | bearer | 4 |  |
| `segment` | Segment | bearer | 2 |  |

### Calendar

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `calendly` | Calendly | bearer | 3 |  |
| `google-calendar` | Google Calendar | bearer | 6 |  |

### Chat

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `discord` | Discord | bearer | 5 |  |
| `matrix` | Matrix | bearer | 2 | homeserver |
| `slack` | Slack | bearer | 9 |  |
| `telegram` | Telegram Bot | none | 5 | token |
| `twilio` | Twilio | basic | 8 | account_sid |
| `vonage` | Vonage | query | 1 |  |
| `whatsapp-cloud` | WhatsApp Cloud API | bearer | 3 |  |

### Ci

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `buildkite` | Buildkite | bearer | 8 |  |
| `circleci` | CircleCI | header | 7 |  |
| `jenkins` | Jenkins | basic | 4 | url |

### Cloud

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `aws` | AWS (via CLI) *AWS requests need SigV4 signing* | none | 0 |  |
| `azure` | Microsoft Azure | bearer | 3 |  |
| `cloudflare` | Cloudflare | bearer | 16 |  |
| `digitalocean` | DigitalOcean | bearer | 18 |  |
| `gcp` | Google Cloud | bearer | 2 |  |
| `hetzner` | Hetzner Cloud | bearer | 14 |  |
| `linode` | Linode (Akamai) | bearer | 10 |  |
| `ovhcloud` | OVHcloud *OVH needs signed requests; use request with signature headers* | header | 0 |  |
| `vultr` | Vultr | bearer | 9 |  |

### Cms

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `contentful` | Contentful | bearer | 2 |  |
| `ghost` | Ghost Admin | header | 2 | url |
| `sanity` | Sanity | bearer | 2 | project |
| `strapi` | Strapi | bearer | 2 | url |
| `webflow` | Webflow | bearer | 7 |  |
| `wordpress` | WordPress REST | basic | 14 | url |

### Commerce

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `bigcommerce` | BigCommerce | header | 5 | store_hash |
| `shopify` | Shopify | header | 15 | shop |
| `woocommerce` | WooCommerce | basic | 15 | url |

### Containers

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `kubernetes` | Kubernetes API | bearer | 5 | url |
| `portainer` | Portainer | header | 2 | url |
| `rancher` | Rancher | bearer | 2 | url |

### Crm

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `attio` | Attio | bearer | 2 |  |
| `hubspot` | HubSpot | bearer | 21 |  |
| `pipedrive` | Pipedrive | query | 20 |  |
| `salesforce` | Salesforce | bearer | 17 | instance_url |
| `zoho-crm` | Zoho CRM | header | 15 | dc |

### Database

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `clickhouse` | ClickHouse Cloud | basic | 2 |  |
| `cockroachdb` | CockroachDB Cloud | bearer | 2 |  |
| `mongodb-atlas` | MongoDB Atlas | basic | 17 |  |
| `neon` | Neon | bearer | 10 |  |
| `planetscale` | PlanetScale | header | 2 |  |
| `redis-cloud` | Redis Cloud | header | 1 |  |
| `supabase` | Supabase | bearer | 8 |  |

### Design

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `figma` | Figma | header | 5 |  |

### Dev Tools

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `postman` | Postman | header | 2 |  |

### Docs

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `airtable` | Airtable | bearer | 6 |  |
| `confluence` | Confluence | basic | 6 | site |
| `google-docs` | Google Docs | bearer | 3 |  |
| `google-drive` | Google Drive | bearer | 7 |  |
| `google-sheets` | Google Sheets | bearer | 5 |  |
| `miro` | Miro | bearer | 7 |  |
| `notion` | Notion | bearer | 11 |  |

### Domains

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `dns-over-https` | Cloudflare DNS (public) (verified) | none | 1 |  |
| `godaddy` | GoDaddy | header | 3 |  |

### Email

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `brevo` | Brevo | header | 6 |  |
| `gmail` | Gmail | bearer | 11 |  |
| `mailchimp` | Mailchimp | basic | 14 | dc |
| `mailgun` | Mailgun | basic | 3 |  |
| `postmark` | Postmark | header | 2 |  |
| `resend` | Resend | bearer | 3 |  |
| `sendgrid` | SendGrid | bearer | 7 |  |
| `zoho-mail` | Zoho Mail | header | 3 | dc |

### Errors

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `bugsnag` | Bugsnag | header | 3 |  |
| `rollbar` | Rollbar | header | 2 |  |
| `sentry` | Sentry | bearer | 8 |  |

### Finance

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `coingecko` | CoinGecko (verified) | none | 3 |  |
| `open-exchange` | Frankfurter FX rates (verified) | none | 3 |  |
| `plaid` | Plaid | none | 2 |  |

### Fitness

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `strava` | Strava | bearer | 2 |  |

### Flags

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `flagsmith` | Flagsmith | header | 2 |  |
| `launchdarkly` | LaunchDarkly | header | 4 |  |
| `unleash` | Unleash | header | 2 | url |

### Forms

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `surveymonkey` | SurveyMonkey | bearer | 2 |  |
| `typeform` | Typeform | bearer | 6 |  |

### Hosting

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `coolify` | Coolify | bearer | 3 | url |
| `fly-io` | Fly.io | bearer | 9 |  |
| `heroku` | Heroku | bearer | 16 |  |
| `netlify` | Netlify | bearer | 13 |  |
| `railway` | Railway *GraphQL API: use railway* | bearer | 0 |  |
| `render` | Render | bearer | 10 |  |
| `vercel` | Vercel | bearer | 16 |  |

### Identity

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `auth0` | Auth0 | bearer | 15 | domain |
| `clerk` | Clerk | bearer | 8 |  |
| `keycloak` | Keycloak | bearer | 10 | realm, url |
| `okta` | Okta | header | 9 | domain |
| `workos` | WorkOS | bearer | 2 |  |

### Infrastructure

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `pulumi` | Pulumi | bearer | 2 |  |
| `terraform` | Terraform Cloud | bearer | 4 |  |

### Marketing

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `bitly` | Bitly | bearer | 2 |  |

### Media

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `spotify` | Spotify | bearer | 11 |  |
| `twitch` | Twitch | bearer | 2 |  |
| `vimeo` | Vimeo | bearer | 2 |  |
| `youtube` | YouTube Data | query | 4 |  |

### Meetings

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `zoom` | Zoom | bearer | 6 |  |

### Network

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `tailscale` | Tailscale | basic | 2 |  |

### Notify

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `gotify` | Gotify | header | 1 | url |
| `ntfy` | ntfy | bearer | 2 |  |
| `pushover` | Pushover | none | 1 |  |

### Observability

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `axiom` | Axiom | bearer | 2 |  |
| `datadog` | Datadog | header | 9 |  |
| `dynatrace` | Dynatrace | header | 2 | url |
| `grafana` | Grafana | bearer | 6 | url |
| `honeycomb` | Honeycomb | header | 2 |  |
| `loki` | Grafana Loki | bearer | 2 | url |
| `new-relic` | New Relic | header | 2 |  |
| `prometheus` | Prometheus | none | 5 | url |
| `splunk` | Splunk | bearer | 2 | url |

### Oncall

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `opsgenie` | Opsgenie | header | 5 |  |
| `pagerduty` | PagerDuty | header | 7 |  |

### Payments

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `adyen` | Adyen | header | 2 |  |
| `braintree` | Braintree *GraphQL* | basic | 0 |  |
| `cashfree` | Cashfree | header | 2 |  |
| `chargebee` | Chargebee | basic | 3 | site |
| `lemonsqueezy` | Lemon Squeezy | bearer | 4 |  |
| `paddle` | Paddle | bearer | 10 |  |
| `paypal` | PayPal | bearer | 4 |  |
| `razorpay` | Razorpay | basic | 16 |  |
| `stripe` | Stripe | bearer | 34 |  |

### Project

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `asana` | Asana | bearer | 11 |  |
| `basecamp` | Basecamp | bearer | 2 | account_id |
| `clickup` | ClickUp | header | 8 |  |
| `jira` | Jira | basic | 14 | site |
| `linear` | Linear | header | 1 |  |
| `monday` | monday.com | header | 1 |  |
| `shortcut` | Shortcut | header | 5 |  |
| `smartsheet` | Smartsheet | bearer | 2 |  |
| `trello` | Trello | query | 11 |  |
| `wrike` | Wrike | bearer | 5 |  |
| `youtrack` | YouTrack | bearer | 2 | url |

### Quality

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `sonarcloud` | SonarCloud | bearer | 3 |  |

### Reference

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `hacker-news` | Hacker News (verified) | none | 3 |  |
| `ip-api` | ip-api geolocation (verified) | none | 1 |  |
| `nasa` | NASA open APIs | query | 2 |  |
| `openlibrary` | Open Library (verified) | none | 2 |  |
| `pokeapi` | PokeAPI (verified) | none | 2 |  |
| `restcountries` | REST Countries (verified) | none | 2 |  |
| `wikipedia` | Wikipedia (verified) | none | 2 |  |

### Registry

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `crates` | crates.io | none | 2 |  |
| `docker-hub` | Docker Hub | bearer | 2 |  |
| `npm` | npm registry (verified) | none | 2 |  |
| `pypi` | PyPI (verified) | none | 1 |  |

### Sandbox

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `httpbin` | httpbin (verified) | none | 2 |  |
| `jsonplaceholder` | JSONPlaceholder (fake REST sandbox) (verified) | none | 20 |  |
| `petstore` | Swagger Petstore (sandbox) | none | 6 |  |

### Scraping

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `apify` | Apify | bearer | 2 |  |
| `browserless` | Browserless | query | 1 | url |

### Search

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `algolia` | Algolia | header | 2 | application_id |
| `brave-search` | Brave Search | header | 1 |  |
| `elasticsearch` | Elasticsearch | header | 4 | url |
| `exa` | Exa | header | 1 |  |
| `firecrawl` | Firecrawl | bearer | 2 |  |
| `tavily` | Tavily | bearer | 1 |  |

### Secrets

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `1password-connect` | 1Password Connect | bearer | 2 | url |
| `doppler` | Doppler | bearer | 3 |  |
| `hashicorp-vault` | HashiCorp Vault | header | 3 | url |
| `infisical` | Infisical | bearer | 2 |  |

### Security

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `snyk` | Snyk | header | 2 |  |

### Smart Home

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `home-assistant` | Home Assistant | bearer | 9 | url |
| `homey` | Homey | bearer | 2 | cloud_id |
| `mqtt-bridge` | MQTT HTTP bridge | bearer | 1 | url |
| `openhab` | openHAB | bearer | 3 | url |
| `philips-hue` | Philips Hue (bridge) | header | 6 | bridge |
| `smartthings` | SmartThings | bearer | 4 |  |
| `tuya` | Tuya (cloud) *Needs signed requests; use request with computed headers* | header | 0 |  |

### Social

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `facebook-pages` | Facebook Pages | bearer | 2 |  |
| `instagram-business` | Instagram Business | bearer | 2 |  |
| `linkedin` | LinkedIn | bearer | 2 |  |
| `mastodon` | Mastodon | bearer | 3 | instance |
| `reddit` | Reddit | bearer | 3 |  |
| `threads` | Threads | bearer | 2 |  |
| `x` | X (Twitter) | bearer | 5 |  |

### Source Control

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `bitbucket` | Bitbucket | basic | 15 |  |
| `github` | GitHub (verified) | bearer | 40 |  |
| `github-gist` | GitHub Gists | bearer | 5 |  |
| `gitlab` | GitLab | header | 23 | host |

### Suite

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `microsoft-graph` | Microsoft Graph (365) | bearer | 6 |  |

### Support

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `freshdesk` | Freshdesk | basic | 10 | domain |
| `help-scout` | Help Scout | bearer | 2 |  |
| `intercom` | Intercom | bearer | 8 |  |
| `zendesk` | Zendesk | basic | 11 | subdomain |

### Tasks

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `google-tasks` | Google Tasks | bearer | 6 |  |
| `todoist` | Todoist | bearer | 11 |  |

### Time

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `harvest` | Harvest | bearer | 6 |  |

### Uptime

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `better-stack` | Better Stack | bearer | 6 |  |
| `statuspage` | Statuspage | header | 7 |  |
| `uptimerobot` | UptimeRobot | none | 3 |  |

### Vector Db

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `pinecone` | Pinecone | header | 4 |  |
| `qdrant` | Qdrant | header | 4 | url |
| `weaviate` | Weaviate | bearer | 2 | url |

### Weather

| Id | Name | Auth | Tools | Needs |
| --- | --- | --- | --- | --- |
| `open-meteo` | Open-Meteo weather (verified) | none | 1 |  |
| `openweathermap` | OpenWeatherMap | query | 2 |  |

## MCP server catalogue

| Id | Server | Runs via | Keys |
| --- | --- | --- | --- |
| `memory` | Memory (knowledge graph) - A persistent knowledge-graph memory. | npx |  |
| `sequential-thinking` | Sequential thinking - Structured step-by-step reasoning scratchpad. | npx |  |
| `escanor` | Escanor - Hundreds of connected services, vault and approvals. | remote (HTTP) | ESCANOR_API_KEY |
| `n8n` | n8n - Workflows and nodes. | npx | N8N_API_URL, N8N_API_KEY |
| `zapier` | Zapier - Thousands of app actions through Zapier. | remote (HTTP) | ZAPIER_MCP_KEY |
| `google-calendar` | Google Calendar - Events and availability. | npx |  |
| `discord` | Discord - Send and read Discord messages. | npx | DISCORD_TOKEN |
| `slack` | Slack - Channels, messages and users. | npx | SLACK_BOT_TOKEN, SLACK_TEAM_ID |
| `telegram` | Telegram - Telegram messages via your account. | uvx | TELEGRAM_API_ID, TELEGRAM_API_HASH |
| `twilio` | Twilio - SMS, voice and more. | npx |  |
| `aws` | AWS API - Call any AWS API through the CLI. | uvx |  |
| `azure` | Microsoft Azure - Azure resources via the Azure MCP server. | npx |  |
| `cloudflare` | Cloudflare - Workers, DNS, KV, R2 and more. | remote (HTTP) | CLOUDFLARE_API_TOKEN |
| `docker` | Docker - Containers, images and volumes. | uvx |  |
| `firebase` | Firebase - Firebase projects, Firestore and Auth. | npx |  |
| `gcloud` | Google Cloud (gcloud) - Run gcloud commands. | npx |  |
| `kubernetes` | Kubernetes - kubectl-style cluster management. | npx |  |
| `netlify` | Netlify - Sites, deploys and env vars. | npx | NETLIFY_PERSONAL_ACCESS_TOKEN |
| `vercel` | Vercel - Projects, deployments and logs. | remote (HTTP) | VERCEL_TOKEN |
| `shopify` | Shopify dev - Shopify docs and API schemas. | npx |  |
| `hubspot` | HubSpot - CRM contacts, companies and deals. | npx | PRIVATE_APP_ACCESS_TOKEN |
| `airtable` | Airtable - Bases, tables and records. | npx | AIRTABLE_API_KEY |
| `mongodb` | MongoDB - Query and manage MongoDB. | npx | MDB_MCP_CONNECTION_STRING |
| `mysql` | MySQL - Query a MySQL database. | npx | MYSQL_HOST, MYSQL_USER, MYSQL_PASS, MYSQL_DB |
| `neon` | Neon Postgres - Manage Neon projects and branches. | npx |  |
| `postgres` | PostgreSQL - Read-only SQL access to Postgres. | npx |  |
| `redis` | Redis - Read and write Redis keys. | npx |  |
| `sqlite` | SQLite - Query a local SQLite database. | uvx |  |
| `supabase` | Supabase - Projects, tables, SQL and edge functions. | npx | SUPABASE_ACCESS_TOKEN |
| `figma` | Figma - Read designs and components. | npx | FIGMA_API_KEY |
| `context7` | Context7 docs - Up-to-date library documentation for coding. | npx |  |
| `deepwiki` | DeepWiki - Ask questions about any public GitHub repository (no key). | remote (HTTP) |  |
| `git` | Git - Inspect and operate on a local git repository. | uvx |  |
| `github` | GitHub - Repos, issues, pull requests, code search. | npx | GITHUB_PERSONAL_ACCESS_TOKEN |
| `github-remote` | GitHub (official remote) - GitHub's hosted MCP server. | remote (HTTP) | GITHUB_PERSONAL_ACCESS_TOKEN |
| `gitlab` | GitLab - Projects, issues and merge requests. | npx | GITLAB_PERSONAL_ACCESS_TOKEN |
| `grafana` | Grafana - Dashboards, alerts and datasources. | uvx | GRAFANA_URL, GRAFANA_API_KEY |
| `pagerduty` | PagerDuty - Incidents, services and on-call. | uvx | PAGERDUTY_USER_API_KEY |
| `postman` | Postman - Collections and API tests. | npx | POSTMAN_API_KEY |
| `sentry` | Sentry - Look into errors and releases. | remote (HTTP) | SENTRY_AUTH_TOKEN |
| `sonarqube` | SonarQube - Code quality and issues. | npx | SONARQUBE_TOKEN, SONARQUBE_URL |
| `terraform` | Terraform - Registry lookups and workspace management. | docker |  |
| `gdrive` | Google Drive - Search and read Drive files. | npx |  |
| `google-sheets` | Google Sheets - Read and edit spreadsheets. | uvx | SERVICE_ACCOUNT_PATH |
| `notion` | Notion - Pages, databases and blocks. | npx | NOTION_TOKEN |
| `gmail` | Gmail - Read and send mail. | npx |  |
| `desktop-commander` | Desktop Commander - Terminal commands and file editing. | npx |  |
| `filesystem` | Filesystem - Read, write and search files in folders you allow. | npx |  |
| `spotify` | Spotify - Playback and playlists. | uvx | SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET |
| `youtube-transcript` | YouTube transcripts - Get transcripts of YouTube videos. | npx |  |
| `obsidian` | Obsidian - Read and write notes in an Obsidian vault (Local REST API plugin). | uvx | OBSIDIAN_API_KEY |
| `stripe` | Stripe - Customers, payments, invoices. | npx | STRIPE_SECRET_KEY |
| `asana` | Asana - Tasks and projects. | remote (HTTP) | ASANA_TOKEN |
| `atlassian` | Jira + Confluence - Issues, pages and search. | uvx | JIRA_URL, JIRA_USERNAME, JIRA_API_TOKEN |
| `linear` | Linear - Issues and projects. | remote (HTTP) | LINEAR_API_KEY |
| `todoist` | Todoist - Tasks and projects. | npx | TODOIST_API_KEY |
| `trello` | Trello - Boards, lists and cards. | npx | TRELLO_API_KEY, TRELLO_TOKEN |
| `brave-search` | Brave Search - Web and local search. | npx | BRAVE_API_KEY |
| `duckduckgo` | DuckDuckGo Search - Web search with no API key. | uvx |  |
| `exa` | Exa search - Neural web search. | npx | EXA_API_KEY |
| `tavily` | Tavily search - Search built for agents. | npx | TAVILY_API_KEY |
| `home-assistant` | Home Assistant - Control your smart home (HA's built-in MCP server). | remote (HTTP) | HA_TOKEN |
| `everything` | Everything (test server) - Reference server that exercises every MCP feature. | npx |  |
| `time` | Time - Current time and timezone conversion. | uvx |  |
| `apify` | Apify actors - Run scrapers and automations from the Apify store. | npx | APIFY_TOKEN |
| `fetch` | Fetch - Fetch web pages and turn them into Markdown. | uvx |  |
| `firecrawl` | Firecrawl - Scrape and crawl sites. | npx | FIRECRAWL_API_KEY |
| `playwright` | Playwright browser - Drive a real browser: navigate, click, read pages. | npx |  |
| `puppeteer` | Puppeteer browser - Headless Chrome automation. | npx |  |
