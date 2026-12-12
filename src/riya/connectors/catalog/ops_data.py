"""Observability, analytics, feature flags, errors, uptime, search and AI APIs."""

from riya.connectors.dsl import A, P, R, basic, bearer, cursor, header, link, noauth, offset, page, query

PROVIDERS = [
    P("sentry", "Sentry", "errors", "https://sentry.io/api/0", bearer(help="sentry.io/settings/account/api/auth-tokens"), test="/organizations/", res=[
        A("organizations", "GET", "/organizations/"), A("projects", "GET", "/organizations/{org}/projects/", paging=link()),
        A("issues", "GET", "/projects/{org}/{project}/issues/", filters="query statsPeriod", paging=link()),
        R("issue", "/issues/{id}/", item="/issues/{id}/", ops="gud", update="PUT", fields="status assignedTo"),
        A("issue_events", "GET", "/issues/{id}/events/"), A("releases", "GET", "/organizations/{org}/releases/", paging=link())]),
    P("datadog", "Datadog", "observability", "https://api.datadoghq.com/api", header("DD-API-KEY"), test="/v1/validate", res=[
        A("monitors", "GET", "/v1/monitor"), R("monitor", "/v1/monitor", item="/v1/monitor/{id}", ops="gcud", update="PUT", fields="name* type* query* message"),
        A("events", "GET", "/v1/events", filters="start:int* end:int*", items="events"), A("metrics_query", "GET", "/v1/query", filters="from:int* to:int* query*"),
        A("dashboards", "GET", "/v1/dashboard", items="dashboards"), A("downtimes", "GET", "/v1/downtime")]),
    P("grafana", "Grafana", "observability", "{url}/api", bearer(help="Service account token"), test="/org", res=[
        A("search", "GET", "/search", filters="query type"), A("dashboard", "GET", "/dashboards/uid/{uid}"), A("datasources", "GET", "/datasources"),
        A("alert_rules", "GET", "/v1/provisioning/alert-rules"), A("annotations", "GET", "/annotations"), A("post_annotation", "POST", "/annotations", fields="text* tags:list dashboardUID")]),
    P("prometheus", "Prometheus", "observability", "{url}/api/v1", noauth(), test="/status/buildinfo", res=[
        A("query", "GET", "/query", filters="query*", desc="Instant query"), A("query_range", "GET", "/query_range", filters="query* start* end* step*"),
        A("targets", "GET", "/targets"), A("alerts", "GET", "/alerts"), A("rules", "GET", "/rules")]),
    P("loki", "Grafana Loki", "observability", "{url}/loki/api/v1", bearer(optional=True), res=[
        A("query_range", "GET", "/query_range", filters="query* start end limit:int"), A("labels", "GET", "/labels")]),
    P("new-relic", "New Relic", "observability", "https://api.newrelic.com/v2", header("Api-Key"), test="/applications.json", res=[
        A("applications", "GET", "/applications.json", items="applications"), A("alerts_policies", "GET", "/alerts_policies.json", items="policies")]),
    P("honeycomb", "Honeycomb", "observability", "https://api.honeycomb.io/1", header("X-Honeycomb-Team"), test="/auth", res=[A("datasets", "GET", "/datasets"), A("markers", "GET", "/markers/{dataset}")]),
    P("dynatrace", "Dynatrace", "observability", "{url}/api/v2", header("Authorization", "Api-Token "), test="/entityTypes", res=[A("problems", "GET", "/problems", items="problems"), A("entities", "GET", "/entities", filters="entitySelector*", items="entities")]),
    P("splunk", "Splunk", "observability", "{url}:8089/services", bearer(), headers={}, test="/server/info?output_mode=json", res=[
        A("search", "POST", "/search/jobs", fields="search* output_mode", form=True, kind="write"), A("indexes", "GET", "/data/indexes", filters="output_mode")]),
    P("axiom", "Axiom", "observability", "https://api.axiom.co/v2", bearer(), test="/datasets", res=[A("datasets", "GET", "/datasets"), A("query", "POST", "/datasets/_apl", fields="apl*", filters="format", kind="write")]),
    P("better-stack", "Better Stack", "uptime", "https://uptime.betterstack.com/api/v2", bearer(), test="/monitors", res=[
        R("monitors", "/monitors", item="/monitors/{id}", items="data", update="PATCH", fields="url* monitor_type* pronounceable_name check_frequency:int"), A("incidents", "GET", "/incidents", items="data")]),
    P("uptimerobot", "UptimeRobot", "uptime", "https://api.uptimerobot.com/v2", noauth(), note="POST-based API; pass api_key in the body.", test="", res=[
        A("monitors", "POST", "/getMonitors", fields="api_key* format", kind="write", items="monitors"),
        A("new_monitor", "POST", "/newMonitor", fields="api_key* friendly_name* url* type:int*"), A("delete_monitor", "POST", "/deleteMonitor", fields="api_key* id*", kind="destructive")]),
    P("statuspage", "Statuspage", "uptime", "https://api.statuspage.io/v1", header("Authorization", "OAuth "), res=[
        A("pages", "GET", "/pages"), A("components", "GET", "/pages/{page_id}/components"),
        R("incidents", "/pages/{page_id}/incidents", item="/pages/{page_id}/incidents/{id}", update="PATCH", fields="incident*:obj")]),
    P("bugsnag", "Bugsnag", "errors", "https://api.bugsnag.com", header("Authorization", "token "), headers={"X-Version": "2"}, test="/user/organizations", res=[
        A("organizations", "GET", "/user/organizations"), A("projects", "GET", "/organizations/{org}/projects"), A("errors", "GET", "/projects/{project}/errors")]),
    P("rollbar", "Rollbar", "errors", "https://api.rollbar.com/api/1", header("X-Rollbar-Access-Token"), res=[A("items", "GET", "/items", items="result.items"), A("projects", "GET", "/projects", items="result")]),
    P("posthog", "PostHog", "analytics", "https://us.posthog.com/api", bearer(), test="/projects/", res=[
        A("projects", "GET", "/projects/", items="results"), A("events", "GET", "/projects/{project}/events/", items="results"), A("persons", "GET", "/projects/{project}/persons/", items="results"),
        A("feature_flags", "GET", "/projects/{project}/feature_flags/", items="results")]),
    P("mixpanel", "Mixpanel", "analytics", "https://mixpanel.com/api", basic("service_account_user:secret"), res=[A("segmentation", "GET", "/query/segmentation", filters="project_id* event* from_date* to_date*")]),
    P("amplitude", "Amplitude", "analytics", "https://amplitude.com/api/2", basic("api_key:secret_key"), res=[A("events_list", "GET", "/events/list"), A("export", "GET", "/export", filters="start* end*")]),
    P("segment", "Segment", "analytics", "https://api.segmentapis.com", bearer(), res=[A("sources", "GET", "/sources", items="data.sources"), A("destinations", "GET", "/destinations", items="data.destinations")]),
    P("google-analytics", "Google Analytics 4", "analytics", "https://analyticsdata.googleapis.com/v1beta", bearer(help="OAuth token (analytics.readonly)"), res=[
        A("run_report", "POST", "/properties/{property}:runReport", fields="dimensions:list metrics*:list dateRanges*:list", kind="write")]),
    P("launchdarkly", "LaunchDarkly", "flags", "https://app.launchdarkly.com/api/v2", header("Authorization"), test="/projects", res=[
        A("projects", "GET", "/projects", items="items"), A("flags", "GET", "/flags/{project}", items="items"), A("flag", "GET", "/flags/{project}/{key}"),
        A("toggle", "PATCH", "/flags/{project}/{key}", fields="patch*:list", desc="Apply a JSON-patch to a flag (turn on/off)")]),
    P("flagsmith", "Flagsmith", "flags", "https://api.flagsmith.com/api/v1", header("Authorization", "Api-Key "), res=[A("flags", "GET", "/flags/"), A("projects", "GET", "/projects/")]),
    P("unleash", "Unleash", "flags", "{url}/api/admin", header("Authorization"), res=[A("projects", "GET", "/projects", items="projects"), A("features", "GET", "/projects/{project}/features", items="features")]),
    P("openai", "OpenAI", "ai", "https://api.openai.com/v1", bearer(), test="/models", res=[
        A("models", "GET", "/models", items="data"), A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write"), A("embeddings", "POST", "/embeddings", fields="model* input*", kind="write")]),
    P("anthropic", "Anthropic", "ai", "https://api.anthropic.com/v1", header("x-api-key"), headers={"anthropic-version": "2023-06-01"}, test="/models", res=[
        A("models", "GET", "/models", items="data"), A("messages", "POST", "/messages", fields="model* max_tokens:int* messages*:list", kind="write")]),
    P("groq", "Groq", "ai", "https://api.groq.com/openai/v1", bearer(), test="/models", res=[A("models", "GET", "/models", items="data"), A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write")]),
    P("openrouter", "OpenRouter", "ai", "https://openrouter.ai/api/v1", bearer(), test="/models", res=[A("models", "GET", "/models", items="data"), A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write")]),
    P("mistral", "Mistral", "ai", "https://api.mistral.ai/v1", bearer(), test="/models", res=[A("models", "GET", "/models", items="data"), A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write")]),
    P("google-gemini", "Google Gemini", "ai", "https://generativelanguage.googleapis.com/v1beta", header("x-goog-api-key"), test="/models", res=[
        A("models", "GET", "/models", items="models"), A("generate", "POST", "/models/{model}:generateContent", fields="contents*:list", kind="write")]),
    P("xai", "xAI", "ai", "https://api.x.ai/v1", bearer(), res=[A("models", "GET", "/models", items="data"), A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write")]),
    P("deepseek", "DeepSeek", "ai", "https://api.deepseek.com", bearer(), res=[A("models", "GET", "/models", items="data"), A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write")]),
    P("perplexity", "Perplexity", "ai", "https://api.perplexity.ai", bearer(), res=[A("chat", "POST", "/chat/completions", fields="model* messages*:list", kind="write")]),
    P("ollama", "Ollama (local)", "ai", "http://localhost:11434", noauth(), test="/api/tags", res=[
        A("models", "GET", "/api/tags", items="models"), A("running", "GET", "/api/ps", items="models"), A("pull", "POST", "/api/pull", fields="name* stream:bool"),
        A("delete_model", "DELETE", "/api/delete", fields="name*", kind="destructive")]),
    P("langfuse", "Langfuse", "ai", "{url}/api/public", basic("public_key:secret_key"), test="/projects", res=[A("traces", "GET", "/traces", items="data"), A("observations", "GET", "/observations", items="data")]),
    P("tavily", "Tavily", "search", "https://api.tavily.com", bearer(), res=[A("search", "POST", "/search", fields="query* max_results:int", kind="write", items="results")]),
    P("brave-search", "Brave Search", "search", "https://api.search.brave.com/res/v1", header("X-Subscription-Token"), res=[A("web", "GET", "/web/search", filters="q* count:int", items="web.results")]),
    P("exa", "Exa", "search", "https://api.exa.ai", header("x-api-key"), res=[A("search", "POST", "/search", fields="query* numResults:int", kind="write", items="results")]),
    P("firecrawl", "Firecrawl", "search", "https://api.firecrawl.dev/v1", bearer(), res=[A("scrape", "POST", "/scrape", fields="url*", kind="write"), A("crawl", "POST", "/crawl", fields="url* limit:int")]),
    P("apify", "Apify", "scraping", "https://api.apify.com/v2", bearer(), test="/users/me", res=[A("actors", "GET", "/acts", items="data.items"), A("run_actor", "POST", "/acts/{actor}/runs", fields="")]),
    P("browserless", "Browserless", "scraping", "{url}", query("token"), res=[A("content", "POST", "/content", fields="url*", kind="write")]),
]
