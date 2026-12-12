"""Smart home, media, social, finance, geography and public no-key APIs."""

from riya.connectors.dsl import A, P, R, basic, bearer, cursor, header, link, noauth, offset, page, query

PROVIDERS = [
    P("home-assistant", "Home Assistant", "smart home", "{url}/api", bearer(help="Profile -> Long-lived access tokens"), test="/", res=[
        A("states", "GET", "/states", desc="All entity states"), A("state", "GET", "/states/{entity_id}"),
        A("set_state", "POST", "/states/{entity_id}", fields="state* attributes:obj"),
        A("services", "GET", "/services"), A("call_service", "POST", "/services/{domain}/{service}", fields="entity_id data:obj", desc="Turn things on/off, set temperatures..."),
        A("history", "GET", "/history/period/{timestamp}", filters="filter_entity_id"), A("logbook", "GET", "/logbook/{timestamp}"),
        A("config", "GET", "/config"), A("fire_event", "POST", "/events/{event_type}", fields="")]),
    P("philips-hue", "Philips Hue (bridge)", "smart home", "https://{bridge}/clip/v2", header("hue-application-key"), note="Local bridge; self-signed certificate.", test="/resource/light", res=[
        A("lights", "GET", "/resource/light", items="data"), A("light", "GET", "/resource/light/{id}", items="data"),
        A("set_light", "PUT", "/resource/light/{id}", fields="on:obj dimming:obj color:obj", desc="Switch/dim/colour a light"),
        A("scenes", "GET", "/resource/scene", items="data"), A("rooms", "GET", "/resource/room", items="data"), A("recall_scene", "PUT", "/resource/scene/{id}", fields="recall*:obj")]),
    P("homey", "Homey", "smart home", "https://{cloud_id}.connect.athom.com/api", bearer(), res=[A("devices", "GET", "/manager/devices/device"), A("flows", "GET", "/manager/flow/flow")]),
    P("smartthings", "SmartThings", "smart home", "https://api.smartthings.com/v1", bearer(), test="/devices", res=[
        A("devices", "GET", "/devices", items="items"), A("status", "GET", "/devices/{id}/status"), A("command", "POST", "/devices/{id}/commands", fields="commands*:list"), A("scenes", "GET", "/scenes", items="items")]),
    P("tuya", "Tuya (cloud)", "smart home", "https://openapi.tuyain.com/v1.0", header("access_token"), note="Needs signed requests; use request with computed headers.", res=[]),
    P("openhab", "openHAB", "smart home", "{url}/rest", bearer(optional=True), test="/items", res=[
        A("items", "GET", "/items"), A("item", "GET", "/items/{name}"), A("send_command", "POST", "/items/{name}", fields="")]),
    P("mqtt-bridge", "MQTT HTTP bridge", "smart home", "{url}", bearer(optional=True), note="For brokers that expose HTTP (EMQX). Use riya connect mqtt for raw MQTT.", res=[
        A("publish", "POST", "/api/v5/publish", fields="topic* payload* qos:int retain:bool")]),
    P("spotify", "Spotify", "media", "https://api.spotify.com/v1", bearer(help="OAuth token (user-read-playback-state, user-modify-playback-state)"), test="/me", res=[
        A("me", "GET", "/me"), A("search", "GET", "/search", filters="q* type* limit:int"), A("playback", "GET", "/me/player"), A("devices", "GET", "/me/player/devices"),
        A("play", "PUT", "/me/player/play", fields="uris:list context_uri"), A("pause", "PUT", "/me/player/pause"), A("next", "POST", "/me/player/next"),
        A("volume", "PUT", "/me/player/volume", filters="volume_percent:int*"), R("playlists", "/me/playlists", item="/playlists/{id}", items="items", ops="lgu", update="PUT", fields="name description public:bool")]),
    P("twitch", "Twitch", "media", "https://api.twitch.tv/helix", bearer(help="OAuth token; also needs Client-Id header via request"), res=[A("streams", "GET", "/streams", filters="user_login", items="data"), A("users", "GET", "/users", filters="login", items="data")]),
    P("vimeo", "Vimeo", "media", "https://api.vimeo.com", bearer(), test="/me", res=[A("videos", "GET", "/me/videos", items="data"), A("video", "GET", "/videos/{id}")]),
    P("x", "X (Twitter)", "social", "https://api.x.com/2", bearer(), test="/users/me", res=[
        A("me", "GET", "/users/me"), A("tweet", "POST", "/tweets", fields="text*"), A("delete_tweet", "DELETE", "/tweets/{id}", kind="destructive"),
        A("user_by_username", "GET", "/users/by/username/{username}"), A("timeline", "GET", "/users/{id}/tweets", items="data")]),
    P("linkedin", "LinkedIn", "social", "https://api.linkedin.com/v2", bearer(), test="/userinfo", res=[A("me", "GET", "/userinfo"), A("post", "POST", "/ugcPosts", fields="author* lifecycleState* specificContent*:obj visibility*:obj")]),
    P("reddit", "Reddit", "social", "https://oauth.reddit.com", bearer(), headers={"User-Agent": "RIYA/1.2"}, test="/api/v1/me", res=[
        A("me", "GET", "/api/v1/me"), A("subreddit", "GET", "/r/{subreddit}/hot", filters="limit:int", items="data.children"), A("submit", "POST", "/api/submit", fields="sr* kind* title* text url", form=True)]),
    P("instagram-business", "Instagram Business", "social", "https://graph.facebook.com/v21.0", bearer(), res=[A("media", "GET", "/{ig_id}/media", items="data"), A("publish", "POST", "/{ig_id}/media_publish", fields="creation_id*")]),
    P("facebook-pages", "Facebook Pages", "social", "https://graph.facebook.com/v21.0", bearer(), res=[A("posts", "GET", "/{page_id}/feed", items="data"), A("post", "POST", "/{page_id}/feed", fields="message*")]),
    P("threads", "Threads", "social", "https://graph.threads.net/v1.0", bearer(), res=[A("threads", "GET", "/me/threads", items="data"), A("create", "POST", "/me/threads", fields="media_type* text")]),
    P("strava", "Strava", "fitness", "https://www.strava.com/api/v3", bearer(), test="/athlete", res=[A("athlete", "GET", "/athlete"), A("activities", "GET", "/athlete/activities", paging=page("page", "per_page"))]),
    P("plaid", "Plaid", "finance", "https://production.plaid.com", noauth(), note="Keys travel in the JSON body (client_id, secret).", res=[
        A("accounts", "POST", "/accounts/get", fields="client_id* secret* access_token*", kind="write"), A("transactions", "POST", "/transactions/get", fields="client_id* secret* access_token* start_date* end_date*", kind="write")]),
    P("coingecko", "CoinGecko", "finance", "https://api.coingecko.com/api/v3", noauth(), test="/ping", verified=True, res=[
        A("price", "GET", "/simple/price", filters="ids* vs_currencies*"), A("markets", "GET", "/coins/markets", filters="vs_currency* per_page:int"), A("coin", "GET", "/coins/{id}")]),
    P("open-exchange", "Frankfurter FX rates", "finance", "https://api.frankfurter.app", noauth(), test="/latest", verified=True, res=[
        A("latest", "GET", "/latest", filters="from to"), A("historical", "GET", "/{date}", filters="from to"), A("currencies", "GET", "/currencies")]),
    P("open-meteo", "Open-Meteo weather", "weather", "https://api.open-meteo.com/v1", noauth(), test="/forecast?latitude=28.6&longitude=77.2&current_weather=true", verified=True, res=[
        A("forecast", "GET", "/forecast", filters="latitude:num* longitude:num* current_weather:bool hourly daily timezone")]),
    P("openweathermap", "OpenWeatherMap", "weather", "https://api.openweathermap.org/data/2.5", query("appid"), res=[A("weather", "GET", "/weather", filters="q lat:num lon:num units"), A("forecast", "GET", "/forecast", filters="q lat:num lon:num")]),
    P("wikipedia", "Wikipedia", "reference", "https://en.wikipedia.org/api/rest_v1", noauth(), headers={"User-Agent": "RIYA/1.2"}, test="/page/summary/Python_(programming_language)", verified=True, res=[
        A("summary", "GET", "/page/summary/{title}"), A("random", "GET", "/page/random/summary")]),
    P("hacker-news", "Hacker News", "reference", "https://hn.algolia.com/api/v1", noauth(), test="/search?query=python&hitsPerPage=1", verified=True, res=[
        A("search", "GET", "/search", filters="query* tags hitsPerPage:int", items="hits"), A("item", "GET", "/items/{id}"), A("front_page", "GET", "/search", filters="tags", items="hits")]),
    P("restcountries", "REST Countries", "reference", "https://restcountries.com/v3.1", noauth(), test="/name/india?fields=name", verified=True, res=[A("by_name", "GET", "/name/{name}"), A("all", "GET", "/all", filters="fields*")]),
    P("openlibrary", "Open Library", "reference", "https://openlibrary.org", noauth(), test="/search.json?q=dune&limit=1", verified=True, res=[A("search", "GET", "/search.json", filters="q* limit:int", items="docs"), A("isbn", "GET", "/isbn/{isbn}.json")]),
    P("pokeapi", "PokeAPI", "reference", "https://pokeapi.co/api/v2", noauth(), test="/pokemon/ditto", verified=True, res=[A("pokemon", "GET", "/pokemon/{name}"), A("list", "GET", "/pokemon", filters="limit:int offset:int", items="results")]),
    P("nasa", "NASA open APIs", "reference", "https://api.nasa.gov", query("api_key", help="api.nasa.gov (DEMO_KEY works, rate limited)"), res=[A("apod", "GET", "/planetary/apod", filters="date"), A("neo", "GET", "/neo/rest/v1/feed", filters="start_date end_date")]),
    P("ip-api", "ip-api geolocation", "reference", "http://ip-api.com/json", noauth(), test="/8.8.8.8", verified=True, res=[A("lookup", "GET", "/{ip}")]),
    P("jsonplaceholder", "JSONPlaceholder (fake REST sandbox)", "sandbox", "https://jsonplaceholder.typicode.com", noauth(), test="/posts/1", verified=True,
      note="A free fake API for testing: writes are accepted but not stored.", res=[
        R("posts", "/posts", item="/posts/{id}", update="PUT", fields="title* body* userId:int*"), R("comments", "/comments", item="/comments/{id}", update="PUT", fields="postId:int* name* email* body*"),
        R("todos", "/todos", item="/todos/{id}", update="PUT", fields="title* completed:bool userId:int*"), R("users", "/users", item="/users/{id}", update="PUT", fields="name* username* email*")]),
    P("httpbin", "httpbin", "sandbox", "https://httpbin.org", noauth(), test="/get", verified=True, res=[A("get", "GET", "/get", filters="q"), A("post", "POST", "/post", fields="")]),
    P("petstore", "Swagger Petstore (sandbox)", "sandbox", "https://petstore3.swagger.io/api/v3", noauth(), test="/pet/findByStatus?status=available", res=[
        R("pets", "/pet", item="/pet/{petId}", ops="gcud", update="PUT", fields="name* photoUrls*:list status", id_field="id"), A("find_by_status", "GET", "/pet/findByStatus", filters="status*"),
        A("inventory", "GET", "/store/inventory")]),
    P("github-gist", "GitHub Gists", "source control", "https://api.github.com", bearer(optional=True), headers={"Accept": "application/vnd.github+json"}, res=[
        R("gists", "/gists", item="/gists/{id}", fields="description public:bool files*:obj", update="PATCH", paging=link())]),
    P("bitly", "Bitly", "marketing", "https://api-ssl.bitly.com/v4", bearer(), test="/user", res=[A("shorten", "POST", "/shorten", fields="long_url* domain"), A("bitlinks", "GET", "/groups/{group}/bitlinks", items="links")]),
    P("surveymonkey", "SurveyMonkey", "forms", "https://api.surveymonkey.com/v3", bearer(), test="/users/me", res=[A("surveys", "GET", "/surveys", items="data"), A("responses", "GET", "/surveys/{id}/responses/bulk", items="data")]),
    P("webflow", "Webflow", "cms", "https://api.webflow.com/v2", bearer(), test="/sites", res=[
        A("sites", "GET", "/sites", items="sites"), A("collections", "GET", "/sites/{site}/collections", items="collections"),
        R("items", "/collections/{collection}/items", item="/collections/{collection}/items/{id}", items="items", update="PATCH", fields="fieldData*:obj isDraft:bool")]),
    P("contentful", "Contentful", "cms", "https://api.contentful.com", bearer(), res=[A("spaces", "GET", "/spaces", items="items"), A("entries", "GET", "/spaces/{space}/environments/{env}/entries", items="items")]),
    P("sanity", "Sanity", "cms", "https://{project}.api.sanity.io/v2021-06-07", bearer(), res=[A("query", "GET", "/data/query/{dataset}", filters="query*", items="result"), A("mutate", "POST", "/data/mutate/{dataset}", fields="mutations*:list")]),
    P("strapi", "Strapi", "cms", "{url}/api", bearer(), res=[A("entries", "GET", "/{collection}", items="data"), A("create", "POST", "/{collection}", fields="data*:obj")]),
    P("wordpress", "WordPress REST", "cms", "{url}/wp-json/wp/v2", basic("user:application_password"), test="/posts?per_page=1", res=[
        R("posts", "/posts", item="/posts/{id}", fields="title content status excerpt", update="POST", paging=page("page", "per_page")), R("pages", "/pages", item="/pages/{id}", fields="title content status", update="POST"),
        R("media", "/media", item="/media/{id}", ops="lgd"), A("users", "GET", "/users")]),
    P("ghost", "Ghost Admin", "cms", "{url}/ghost/api/admin", header("Authorization", "Ghost "), res=[A("posts", "GET", "/posts/", items="posts"), A("create_post", "POST", "/posts/", fields="posts*:list")]),
    P("1password-connect", "1Password Connect", "secrets", "{url}/v1", bearer(), res=[A("vaults", "GET", "/vaults"), A("items", "GET", "/vaults/{vault}/items")]),
    P("tailscale", "Tailscale", "network", "https://api.tailscale.com/api/v2", basic("api_key:"), res=[A("devices", "GET", "/tailnet/{tailnet}/devices", items="devices"), A("keys", "GET", "/tailnet/{tailnet}/keys", items="keys")]),
    P("pushover", "Pushover", "notify", "https://api.pushover.net/1", noauth(), res=[A("send", "POST", "/messages.json", fields="token* user* message* title", form=True)]),
    P("ntfy", "ntfy", "notify", "https://ntfy.sh", bearer(optional=True), res=[A("publish", "POST", "/{topic}", fields=""), A("poll", "GET", "/{topic}/json", filters="poll since")]),
    P("gotify", "Gotify", "notify", "{url}", header("X-Gotify-Key"), res=[A("send", "POST", "/message", fields="message* title priority:int")]),
]
