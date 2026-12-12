"""Productivity, project management, CRM, support and Google/Microsoft suites."""

from riya.connectors.dsl import A, P, R, basic, bearer, cursor, header, link, noauth, offset, page, query

NOTION = {"Notion-Version": "2022-06-28"}
ATL = basic("email:api_token from id.atlassian.com/manage-profile/security/api-tokens")

PROVIDERS = [
    P("notion", "Notion", "docs", "https://api.notion.com/v1", bearer(help="notion.so/my-integrations (internal integration secret)"), headers=NOTION, test="/users/me", res=[
        A("search", "POST", "/search", fields="query filter:obj", kind="write", items="results", desc="Search pages and databases"),
        R("pages", "/pages", item="/pages/{id}", ops="gcu", update="PATCH", fields="parent*:obj properties*:obj children:list"),
        R("databases", "/databases", item="/databases/{id}", ops="gcu", update="PATCH", fields="parent*:obj title:list properties*:obj"),
        A("query_database", "POST", "/databases/{id}/query", fields="filter:obj sorts:list page_size:int", kind="write", items="results"),
        A("blocks", "GET", "/blocks/{id}/children", items="results"), A("append_blocks", "PATCH", "/blocks/{id}/children", fields="children*:list"),
        A("users", "GET", "/users", items="results")]),
    P("airtable", "Airtable", "docs", "https://api.airtable.com/v0", bearer(help="airtable.com/create/tokens"), test="/meta/bases", res=[
        A("bases", "GET", "/meta/bases", items="bases"),
        R("records", "/{base}/{table}", item="/{base}/{table}/{id}", items="records", update="PATCH", fields="fields*:obj", filters="maxRecords:int view filterByFormula", paging=cursor("offset", "offset", "pageSize", 50))]),
    P("google-drive", "Google Drive", "docs", "https://www.googleapis.com/drive/v3", bearer(help="OAuth token (scope drive) or use gcloud auth print-access-token"), test="/about?fields=user", res=[
        R("files", "/files", item="/files/{id}", items="files", ops="lgcud", update="PATCH", fields="name mimeType parents:list", filters="q pageSize:int fields", paging=cursor("pageToken", "nextPageToken", "pageSize", 50)),
        A("about", "GET", "/about", filters="fields*"), A("export", "GET", "/files/{id}/export", filters="mimeType*")]),
    P("google-sheets", "Google Sheets", "docs", "https://sheets.googleapis.com/v4/spreadsheets", bearer(help="OAuth token (scope spreadsheets)"), res=[
        A("get", "GET", "/{id}", desc="Spreadsheet metadata"), A("values", "GET", "/{id}/values/{range}", desc="Read a range"),
        A("update_values", "PUT", "/{id}/values/{range}", fields="values*:list", filters="valueInputOption*"),
        A("append_values", "POST", "/{id}/values/{range}:append", fields="values*:list", filters="valueInputOption*"),
        A("create", "POST", "", fields="properties:obj")]),
    P("google-calendar", "Google Calendar", "calendar", "https://www.googleapis.com/calendar/v3", bearer(help="OAuth token (scope calendar)"), test="/users/me/calendarList", res=[
        A("calendars", "GET", "/users/me/calendarList", items="items"),
        R("events", "/calendars/{calendar}/events", item="/calendars/{calendar}/events/{id}", items="items", update="PATCH", fields="summary* start*:obj end*:obj description location attendees:list", filters="timeMin timeMax maxResults:int q singleEvents")]),
    P("google-docs", "Google Docs", "docs", "https://docs.googleapis.com/v1/documents", bearer(), res=[
        A("get", "GET", "/{id}"), A("create", "POST", "", fields="title"), A("edit", "POST", "/{id}:batchUpdate", fields="requests*:list")]),
    P("google-tasks", "Google Tasks", "tasks", "https://tasks.googleapis.com/tasks/v1", bearer(), test="/users/@me/lists", res=[
        A("lists", "GET", "/users/@me/lists", items="items"),
        R("tasks", "/lists/{list}/tasks", item="/lists/{list}/tasks/{id}", items="items", update="PATCH", fields="title* notes due status")]),
    P("youtube", "YouTube Data", "media", "https://www.googleapis.com/youtube/v3", query("key", help="console.cloud.google.com -> API key"), res=[
        A("search", "GET", "/search", filters="q* part* maxResults:int type", items="items"), A("videos", "GET", "/videos", filters="id* part*", items="items"),
        A("channels", "GET", "/channels", filters="part* forHandle id", items="items"), A("playlist_items", "GET", "/playlistItems", filters="playlistId* part*", items="items")]),
    P("microsoft-graph", "Microsoft Graph (365)", "suite", "https://graph.microsoft.com/v1.0", bearer(help="Azure app token or Graph Explorer"), test="/me", res=[
        A("me", "GET", "/me"), A("mail", "GET", "/me/messages", filters="$top:int $filter", items="value"),
        A("send_mail", "POST", "/me/sendMail", fields="message*:obj"), A("events", "GET", "/me/events", items="value"),
        A("drive_items", "GET", "/me/drive/root/children", items="value"), A("teams", "GET", "/me/joinedTeams", items="value")]),
    P("jira", "Jira", "project", "https://{site}.atlassian.net/rest/api/3", ATL, test="/myself", res=[
        A("search", "GET", "/search/jql", filters="jql* maxResults:int fields", items="issues", desc="Search issues with JQL"),
        R("issues", "/issue", item="/issue/{key}", ops="gcud", update="PUT", fields="fields*:obj"),
        A("transitions", "GET", "/issue/{key}/transitions", items="transitions"), A("transition", "POST", "/issue/{key}/transitions", fields="transition*:obj"),
        R("comments", "/issue/{key}/comment", item="/issue/{key}/comment/{id}", items="comments", ops="lcud", update="PUT", fields="body*:obj"),
        R("projects", "/project", item="/project/{key}", ops="lg"), A("users", "GET", "/users/search", filters="query")]),
    P("confluence", "Confluence", "docs", "https://{site}.atlassian.net/wiki/api/v2", ATL, test="/spaces?limit=1", res=[
        R("pages", "/pages", item="/pages/{id}", items="results", ops="lgcud", update="PUT", fields="spaceId* title* body*:obj status", filters="space-id title"),
        A("spaces", "GET", "/spaces", items="results")]),
    P("linear", "Linear", "project", "https://api.linear.app/graphql", header("Authorization", "", help="linear.app/settings/api"), note="GraphQL: use linear.request with {query}.", res=[
        A("query", "POST", "", fields="query*", kind="write", desc="Run a GraphQL query (read) or mutation")]),
    P("trello", "Trello", "project", "https://api.trello.com/1", query("key", help="trello.com/app-key; add token as a query via request"), test="/members/me", res=[
        R("boards", "/members/me/boards", item="/boards/{id}", fields="name* desc", ops="lg"), R("lists", "/boards/{board}/lists", item="/lists/{id}", update="PUT", fields="name*", ops="lcu"),
        R("cards", "/lists/{list}/cards", item="/cards/{id}", update="PUT", fields="name* desc due", create_path="/cards"),
        A("add_comment", "POST", "/cards/{id}/actions/comments", fields="text*")]),
    P("asana", "Asana", "project", "https://app.asana.com/api/1.0", bearer(help="app.asana.com/0/my-apps"), test="/users/me", res=[
        R("projects", "/projects", item="/projects/{gid}", items="data", fields="data*:obj", update="PUT", filters="workspace"),
        R("tasks", "/tasks", item="/tasks/{gid}", items="data", fields="data*:obj", update="PUT", filters="project assignee workspace"),
        A("workspaces", "GET", "/workspaces", items="data")]),
    P("clickup", "ClickUp", "project", "https://api.clickup.com/api/v2", header("Authorization"), test="/user", res=[
        A("teams", "GET", "/team", items="teams"), A("spaces", "GET", "/team/{team_id}/space", items="spaces"),
        R("tasks", "/list/{list_id}/task", item="/task/{id}", items="tasks", update="PUT", fields="name* description status priority:int"),
        A("lists", "GET", "/folder/{folder_id}/list", items="lists")]),
    P("monday", "monday.com", "project", "https://api.monday.com/v2", header("Authorization"), note="GraphQL.", res=[A("query", "POST", "", fields="query*", kind="write")]),
    P("todoist", "Todoist", "tasks", "https://api.todoist.com/rest/v2", bearer(), test="/projects", res=[
        R("tasks", "/tasks", item="/tasks/{id}", update="POST", fields="content* description due_string priority:int project_id"),
        R("projects", "/projects", item="/projects/{id}", update="POST", fields="name*"), A("close_task", "POST", "/tasks/{id}/close")]),
    P("basecamp", "Basecamp", "project", "https://3.basecampapi.com/{account_id}", bearer(), headers={"User-Agent": "RIYA"}, res=[
        A("projects", "GET", "/projects.json"), A("todos", "GET", "/buckets/{project}/todolists/{list}/todos.json")]),
    P("shortcut", "Shortcut", "project", "https://api.app.shortcut.com/api/v3", header("Shortcut-Token"), test="/member", res=[
        A("search_stories", "POST", "/stories/search", fields="query*", kind="write"), R("stories", "/stories", item="/stories/{id}", ops="gcud", update="PUT", fields="name* story_type project_id:int description")]),
    P("youtrack", "YouTrack", "project", "{url}/api", bearer(), test="/users/me", res=[
        A("issues", "GET", "/issues", filters="query fields $top:int"), A("create_issue", "POST", "/issues", fields="project*:obj summary* description")]),
    P("miro", "Miro", "docs", "https://api.miro.com/v2", bearer(), test="/boards", res=[
        R("boards", "/boards", item="/boards/{id}", items="data", update="PATCH", fields="name description"),
        A("items", "GET", "/boards/{board_id}/items", items="data"), A("sticky", "POST", "/boards/{board_id}/sticky_notes", fields="data*:obj position:obj")]),
    P("figma", "Figma", "design", "https://api.figma.com/v1", header("X-Figma-Token"), test="/me", res=[
        A("file", "GET", "/files/{key}"), A("file_comments", "GET", "/files/{key}/comments", items="comments"),
        A("post_comment", "POST", "/files/{key}/comments", fields="message*"), A("project_files", "GET", "/projects/{id}/files", items="files"), A("team_projects", "GET", "/teams/{id}/projects", items="projects")]),
    P("typeform", "Typeform", "forms", "https://api.typeform.com", bearer(), test="/me", res=[
        R("forms", "/forms", item="/forms/{id}", items="items", ops="lgcud", update="PUT", fields="title*"), A("responses", "GET", "/forms/{id}/responses", items="items")]),
    P("calendly", "Calendly", "calendar", "https://api.calendly.com", bearer(), test="/users/me", res=[
        A("me", "GET", "/users/me"), A("event_types", "GET", "/event_types", filters="user*", items="collection"), A("scheduled_events", "GET", "/scheduled_events", filters="user*", items="collection")]),
    P("zoom", "Zoom", "meetings", "https://api.zoom.us/v2", bearer(), test="/users/me", res=[
        R("meetings", "/users/me/meetings", item="/meetings/{id}", items="meetings", ops="lgcud", update="PATCH", fields="topic* type:int start_time duration:int"), A("recordings", "GET", "/users/me/recordings", items="meetings")]),
    P("hubspot", "HubSpot", "crm", "https://api.hubapi.com", bearer(help="Private app token"), test="/crm/v3/objects/contacts?limit=1", res=[
        R("contacts", "/crm/v3/objects/contacts", item="/crm/v3/objects/contacts/{id}", items="results", fields="properties*:obj", filters="limit:int", paging=cursor("after", "paging.next.after", "limit", 50)),
        R("companies", "/crm/v3/objects/companies", item="/crm/v3/objects/companies/{id}", items="results", fields="properties*:obj", paging=cursor("after", "paging.next.after", "limit", 50)),
        R("deals", "/crm/v3/objects/deals", item="/crm/v3/objects/deals/{id}", items="results", fields="properties*:obj", paging=cursor("after", "paging.next.after", "limit", 50)),
        R("tickets", "/crm/v3/objects/tickets", item="/crm/v3/objects/tickets/{id}", items="results", fields="properties*:obj"),
        A("search_contacts", "POST", "/crm/v3/objects/contacts/search", fields="query filterGroups:list limit:int", kind="write", items="results")]),
    P("salesforce", "Salesforce", "crm", "{instance_url}/services/data/v61.0", bearer(), test="/limits", res=[
        A("query", "GET", "/query", filters="q*", items="records", desc="Run SOQL"),
        R("accounts", "/sobjects/Account", item="/sobjects/Account/{id}", ops="gcud", fields="Name* Industry Phone"), R("contacts", "/sobjects/Contact", item="/sobjects/Contact/{id}", ops="gcud", fields="LastName* FirstName Email"),
        R("leads", "/sobjects/Lead", item="/sobjects/Lead/{id}", ops="gcud", fields="LastName* Company* Email"), R("opportunities", "/sobjects/Opportunity", item="/sobjects/Opportunity/{id}", ops="gcud", fields="Name* StageName* CloseDate*")]),
    P("pipedrive", "Pipedrive", "crm", "https://api.pipedrive.com/v1", query("api_token", help="Settings -> Personal preferences -> API"), test="/users/me", res=[
        R("deals", "/deals", item="/deals/{id}", items="data", update="PUT", fields="title* value:num currency person_id:int org_id:int", paging=offset("start", "limit", 50)),
        R("persons", "/persons", item="/persons/{id}", items="data", update="PUT", fields="name* email phone"), R("organizations", "/organizations", item="/organizations/{id}", items="data", update="PUT", fields="name*"),
        R("activities", "/activities", item="/activities/{id}", items="data", update="PUT", fields="subject* type")]),
    P("zoho-crm", "Zoho CRM", "crm", "https://www.zohoapis.{dc}/crm/v6", header("Authorization", "Zoho-oauthtoken "), res=[
        R("leads", "/Leads", item="/Leads/{id}", items="data", ops="lgcud", update="PUT", fields="data*:list"), R("contacts", "/Contacts", item="/Contacts/{id}", items="data", ops="lgcud", update="PUT", fields="data*:list"),
        R("deals", "/Deals", item="/Deals/{id}", items="data", ops="lgcud", update="PUT", fields="data*:list")]),
    P("attio", "Attio", "crm", "https://api.attio.com/v2", bearer(), test="/objects", res=[A("objects", "GET", "/objects", items="data"), A("records", "POST", "/objects/{object}/records/query", fields="filter:obj limit:int", kind="write", items="data")]),
    P("zendesk", "Zendesk", "support", "https://{subdomain}.zendesk.com/api/v2", basic("email/token:api_token"), test="/users/me.json", res=[
        R("tickets", "/tickets.json", item="/tickets/{id}.json", items="tickets", update="PUT", fields="ticket*:obj"), R("users", "/users.json", item="/users/{id}.json", items="users", update="PUT", fields="user*:obj"),
        A("search", "GET", "/search.json", filters="query*", items="results")]),
    P("freshdesk", "Freshdesk", "support", "https://{domain}.freshdesk.com/api/v2", basic("api_key:X"), test="/tickets?per_page=1", res=[
        R("tickets", "/tickets", item="/tickets/{id}", update="PUT", fields="subject* description* email* priority:int* status:int*", paging=page("page", "per_page")),
        R("contacts", "/contacts", item="/contacts/{id}", update="PUT", fields="name* email")]),
    P("intercom", "Intercom", "support", "https://api.intercom.io", bearer(), headers={"Intercom-Version": "2.11"}, test="/me", res=[
        R("contacts", "/contacts", item="/contacts/{id}", items="data", update="PUT", fields="email name role"), R("conversations", "/conversations", item="/conversations/{id}", items="conversations", ops="lg"),
        A("reply", "POST", "/conversations/{id}/reply", fields="message_type* type* body* admin_id*")]),
    P("help-scout", "Help Scout", "support", "https://api.helpscout.net/v2", bearer(), res=[A("conversations", "GET", "/conversations"), A("mailboxes", "GET", "/mailboxes")]),
    P("pagerduty", "PagerDuty", "oncall", "https://api.pagerduty.com", header("Authorization", "Token token=", help="User API token"), headers={"Accept": "application/vnd.pagerduty+json;version=2"}, test="/users/me", res=[
        R("incidents", "/incidents", item="/incidents/{id}", items="incidents", ops="lgcu", update="PUT", fields="incident*:obj", paging=offset("offset", "limit", 25)),
        A("services", "GET", "/services", items="services"), A("oncalls", "GET", "/oncalls", items="oncalls"), A("schedules", "GET", "/schedules", items="schedules")]),
    P("opsgenie", "Opsgenie", "oncall", "https://api.opsgenie.com/v2", header("Authorization", "GenieKey "), res=[
        R("alerts", "/alerts", item="/alerts/{id}", items="data", ops="lgcd", fields="message* description priority"), A("close_alert", "POST", "/alerts/{id}/close")]),
    P("wrike", "Wrike", "project", "https://www.wrike.com/api/v4", bearer(), test="/account", res=[R("tasks", "/tasks", item="/tasks/{id}", items="data", update="PUT", fields="title* description status")]),
    P("smartsheet", "Smartsheet", "project", "https://api.smartsheet.com/2.0", bearer(), test="/sheets", res=[A("sheets", "GET", "/sheets", items="data"), A("sheet", "GET", "/sheets/{id}")]),
    P("harvest", "Harvest", "time", "https://api.harvestapp.com/v2", bearer(), headers={"User-Agent": "RIYA"}, test="/users/me", res=[
        R("time_entries", "/time_entries", item="/time_entries/{id}", items="time_entries", fields="project_id:int* task_id:int* spent_date* hours:num notes", update="PATCH"), A("projects", "GET", "/projects", items="projects")]),
]
