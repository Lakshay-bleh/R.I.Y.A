"""Payments, commerce, messaging and email."""

from riya.connectors.dsl import A, P, R, basic, bearer, cursor, header, link, noauth, offset, page, query

STRIPE_PAGING = cursor("starting_after", "data.-1.id", "limit", 25)

PROVIDERS = [
    P("stripe", "Stripe", "payments", "https://api.stripe.com/v1", bearer(help="dashboard.stripe.com/apikeys (use a restricted key)"), test="/balance", rps=20, res=[
        R("customers", "/customers", item="/customers/{id}", items="data", update="POST", fields="email name description phone", paging=STRIPE_PAGING),
        R("charges", "/charges", item="/charges/{id}", items="data", ops="lgc", fields="amount:int* currency* customer source description"),
        R("payment_intents", "/payment_intents", item="/payment_intents/{id}", items="data", ops="lgcu", update="POST", fields="amount:int* currency* customer description"),
        R("invoices", "/invoices", item="/invoices/{id}", items="data", ops="lgcd", fields="customer*"),
        R("products", "/products", item="/products/{id}", items="data", update="POST", fields="name* description active:bool"),
        R("prices", "/prices", item="/prices/{id}", items="data", ops="lgcu", update="POST", fields="product* unit_amount:int* currency*"),
        R("subscriptions", "/subscriptions", item="/subscriptions/{id}", items="data", ops="lgcud", update="POST", fields="customer* items:list*"),
        R("refunds", "/refunds", item="/refunds/{id}", items="data", ops="lgc", fields="charge payment_intent amount:int"),
        A("balance", "GET", "/balance"),
      ]),
    P("razorpay", "Razorpay", "payments", "https://api.razorpay.com/v1", basic("key_id:key_secret from dashboard.razorpay.com/app/keys"), test="/payments?count=1", res=[
        R("payments", "/payments", item="/payments/{id}", items="items", ops="lg", paging=offset("skip", "count", 25)),
        R("orders", "/orders", item="/orders/{id}", items="items", ops="lgc", fields="amount:int* currency* receipt", paging=offset("skip", "count", 25)),
        R("customers", "/customers", item="/customers/{id}", items="items", update="PUT", ops="lgcu", fields="name email contact"),
        R("invoices", "/invoices", item="/invoices/{id}", items="items", ops="lgc", fields="type* customer:obj line_items:list"),
        A("refund", "POST", "/payments/{id}/refund", fields="amount:int"),
        R("subscriptions", "/subscriptions", item="/subscriptions/{id}", items="items", ops="lgc", fields="plan_id* total_count:int*"),
      ]),
    P("paypal", "PayPal", "payments", "https://api-m.paypal.com", bearer(help="OAuth access token from developer.paypal.com"), res=[
        A("orders_create", "POST", "/v2/checkout/orders", fields="intent* purchase_units*:list"), A("order", "GET", "/v2/checkout/orders/{id}"),
        A("invoices", "GET", "/v2/invoicing/invoices", items="items"), A("transactions", "GET", "/v1/reporting/transactions", filters="start_date* end_date*", items="transaction_details")]),
    P("braintree", "Braintree", "payments", "https://payments.braintree-api.com/graphql", basic("public:private key"), headers={"Braintree-Version": "2019-01-01"}, note="GraphQL.", res=[]),
    P("paddle", "Paddle", "payments", "https://api.paddle.com", bearer(), test="/event-types", res=[
        R("customers", "/customers", item="/customers/{id}", items="data", ops="lgcu", fields="email* name"), R("products", "/products", item="/products/{id}", items="data", ops="lgcu", fields="name* tax_category*"),
        A("transactions", "GET", "/transactions", items="data"), A("subscriptions", "GET", "/subscriptions", items="data")]),
    P("lemonsqueezy", "Lemon Squeezy", "payments", "https://api.lemonsqueezy.com/v1", bearer(), headers={"Accept": "application/vnd.api+json"}, test="/users/me", res=[
        A("stores", "GET", "/stores", items="data"), A("products", "GET", "/products", items="data"), A("orders", "GET", "/orders", items="data"), A("subscriptions", "GET", "/subscriptions", items="data")]),
    P("chargebee", "Chargebee", "payments", "https://{site}.chargebee.com/api/v2", basic("api_key: (key then colon)"), res=[
        A("customers", "GET", "/customers", items="list"), A("subscriptions", "GET", "/subscriptions", items="list"), A("invoices", "GET", "/invoices", items="list")]),
    P("cashfree", "Cashfree", "payments", "https://api.cashfree.com/pg", header("x-client-secret"), headers={"x-api-version": "2023-08-01"}, res=[
        A("create_order", "POST", "/orders", fields="order_amount:num* order_currency* customer_details*:obj"), A("order", "GET", "/orders/{order_id}")]),
    P("adyen", "Adyen", "payments", "https://management-live.adyen.com/v3", header("X-API-Key"), test="/merchants", res=[A("merchants", "GET", "/merchants", items="data"), A("webhooks", "GET", "/merchants/{merchant}/webhooks", items="data")]),
    P("xero", "Xero", "accounting", "https://api.xero.com/api.xro/2.0", bearer(help="OAuth token + Xero-tenant-id header"), res=[
        A("invoices", "GET", "/Invoices", items="Invoices"), A("contacts", "GET", "/Contacts", items="Contacts"), A("accounts", "GET", "/Accounts", items="Accounts")]),
    P("quickbooks", "QuickBooks", "accounting", "https://quickbooks.api.intuit.com/v3/company/{realm}", bearer(), res=[
        A("query", "GET", "/query", filters="query*"), A("company_info", "GET", "/companyinfo/{realm}")]),
    P("shopify", "Shopify", "commerce", "https://{shop}.myshopify.com/admin/api/2024-10", header("X-Shopify-Access-Token"), test="/shop.json", res=[
        R("products", "/products.json", item="/products/{id}.json", items="products", update="PUT", fields="title* body_html vendor product_type"),
        R("orders", "/orders.json", item="/orders/{id}.json", items="orders", ops="lgu", update="PUT", fields="note tags", filters="status"),
        R("customers", "/customers.json", item="/customers/{id}.json", items="customers", update="PUT", fields="email first_name last_name"),
        A("shop", "GET", "/shop.json"), A("inventory_levels", "GET", "/inventory_levels.json", items="inventory_levels", filters="location_ids")]),
    P("woocommerce", "WooCommerce", "commerce", "{url}/wp-json/wc/v3", basic("consumer_key:consumer_secret"), test="/system_status", res=[
        R("products", "/products", item="/products/{id}", update="PUT", fields="name type regular_price description", paging=page("page", "per_page")),
        R("orders", "/orders", item="/orders/{id}", update="PUT", fields="status customer_note", paging=page("page", "per_page")),
        R("customers", "/customers", item="/customers/{id}", update="PUT", fields="email first_name last_name")]),
    P("bigcommerce", "BigCommerce", "commerce", "https://api.bigcommerce.com/stores/{store_hash}/v3", header("X-Auth-Token"), res=[
        R("products", "/catalog/products", item="/catalog/products/{id}", items="data", update="PUT", fields="name* type* price:num* weight:num*")]),
    P("slack", "Slack", "chat", "https://slack.com/api", bearer(help="api.slack.com/apps -> OAuth & Permissions (bot token xoxb-)"), test="/auth.test", res=[
        A("auth_test", "POST", "/auth.test", kind="write", desc="Check the token"),
        A("channels", "GET", "/conversations.list", filters="types limit:int", items="channels"),
        A("history", "GET", "/conversations.history", filters="channel* limit:int", items="messages"),
        A("post_message", "POST", "/chat.postMessage", fields="channel* text* thread_ts"),
        A("update_message", "POST", "/chat.update", fields="channel* ts* text*"),
        A("delete_message", "POST", "/chat.delete", fields="channel* ts*", kind="destructive"),
        A("users", "GET", "/users.list", items="members"),
        A("add_reaction", "POST", "/reactions.add", fields="channel* timestamp* name*"),
        A("upload_text", "POST", "/files.upload", fields="channels content* filename"),
      ]),
    P("discord", "Discord", "chat", "https://discord.com/api/v10", bearer("Bot ", help="discord.com/developers -> Bot token"), test="/users/@me", res=[
        A("guilds", "GET", "/users/@me/guilds"), A("channels", "GET", "/guilds/{guild_id}/channels"),
        A("messages", "GET", "/channels/{channel_id}/messages", filters="limit:int"),
        A("send_message", "POST", "/channels/{channel_id}/messages", fields="content*"),
        A("delete_message", "DELETE", "/channels/{channel_id}/messages/{message_id}", kind="destructive")]),
    P("telegram", "Telegram Bot", "chat", "https://api.telegram.org/bot{token}", noauth(), test="/getMe", note="Set token=<bot token>.", res=[
        A("me", "GET", "/getMe"), A("updates", "GET", "/getUpdates", filters="offset:int limit:int", items="result"),
        A("send_message", "POST", "/sendMessage", fields="chat_id* text* parse_mode"), A("send_photo", "POST", "/sendPhoto", fields="chat_id* photo* caption"),
        A("delete_message", "POST", "/deleteMessage", fields="chat_id* message_id:int*", kind="destructive")]),
    P("whatsapp-cloud", "WhatsApp Cloud API", "chat", "https://graph.facebook.com/v21.0", bearer(help="developers.facebook.com -> WhatsApp -> API setup"), res=[
        A("send_message", "POST", "/{phone_number_id}/messages", fields="messaging_product* to* type* text:obj template:obj"),
        A("templates", "GET", "/{waba_id}/message_templates", items="data"), A("phone_numbers", "GET", "/{waba_id}/phone_numbers", items="data")]),
    P("twilio", "Twilio", "chat", "https://api.twilio.com/2010-04-01/Accounts/{account_sid}", basic("account_sid:auth_token"), res=[
        R("messages", "/Messages.json", item="/Messages/{sid}.json", items="messages", ops="lgcd", fields="To* From* Body MediaUrl", filters="To From"),
        R("calls", "/Calls.json", item="/Calls/{sid}.json", items="calls", ops="lgc", fields="To* From* Url*"),
        A("numbers", "GET", "/IncomingPhoneNumbers.json", items="incoming_phone_numbers")]),
    P("vonage", "Vonage", "chat", "https://rest.nexmo.com", query("api_key"), note="Pass api_secret in the body.", res=[A("sms", "POST", "/sms/json", fields="from* to* text* api_secret*")]),
    P("matrix", "Matrix", "chat", "{homeserver}/_matrix/client/v3", bearer(), test="/account/whoami", res=[
        A("rooms", "GET", "/joined_rooms"), A("send", "PUT", "/rooms/{room_id}/send/m.room.message/{txn_id}", fields="msgtype* body*")]),
    P("mastodon", "Mastodon", "social", "{instance}/api/v1", bearer(), test="/accounts/verify_credentials", res=[
        A("timeline", "GET", "/timelines/home"), A("post", "POST", "/statuses", fields="status* visibility"), A("delete_post", "DELETE", "/statuses/{id}", kind="destructive")]),
    P("sendgrid", "SendGrid", "email", "https://api.sendgrid.com/v3", bearer(help="app.sendgrid.com/settings/api_keys"), test="/user/profile", res=[
        A("send", "POST", "/mail/send", fields="personalizations*:list from*:obj subject* content*:list"),
        R("templates", "/templates", item="/templates/{id}", items="templates", ops="lgcd", fields="name*", filters="generations"),
        A("stats", "GET", "/stats", filters="start_date*"), A("suppressions", "GET", "/suppression/bounces")]),
    P("mailgun", "Mailgun", "email", "https://api.mailgun.net/v3", basic("api:YOUR_KEY"), res=[
        A("send", "POST", "/{domain}/messages", fields="from* to* subject* text html", form=True), A("domains", "GET", "/domains", items="items"),
        A("events", "GET", "/{domain}/events", items="items")]),
    P("postmark", "Postmark", "email", "https://api.postmarkapp.com", header("X-Postmark-Server-Token"), res=[
        A("send", "POST", "/email", fields="From* To* Subject* TextBody HtmlBody"), A("bounces", "GET", "/bounces", filters="count:int* offset:int*", items="Bounces")]),
    P("resend", "Resend", "email", "https://api.resend.com", bearer(), test="/domains", res=[
        A("send", "POST", "/emails", fields="from* to*:list subject* html text"), A("domains", "GET", "/domains", items="data"), A("email", "GET", "/emails/{id}")]),
    P("brevo", "Brevo", "email", "https://api.brevo.com/v3", header("api-key"), test="/account", res=[
        R("contacts", "/contacts", item="/contacts/{identifier}", items="contacts", fields="email* attributes:obj listIds:list", update="PUT", paging=offset("offset", "limit", 50)),
        A("send_email", "POST", "/smtp/email", fields="sender*:obj to*:list subject* htmlContent*")]),
    P("mailchimp", "Mailchimp", "email", "https://{dc}.api.mailchimp.com/3.0", basic("anystring:API_KEY"), test="/ping", res=[
        R("lists", "/lists", item="/lists/{id}", items="lists", ops="lgcud", update="PATCH", fields="name* contact:obj* permission_reminder*"),
        R("members", "/lists/{list_id}/members", item="/lists/{list_id}/members/{hash}", items="members", ops="lgcud", update="PATCH", fields="email_address* status*"),
        R("campaigns", "/campaigns", item="/campaigns/{id}", items="campaigns", ops="lgcd", fields="type* recipients:obj settings:obj")]),
    P("zoho-mail", "Zoho Mail", "email", "https://mail.zoho.{dc}/api", header("Authorization", "Zoho-oauthtoken "), res=[
        A("accounts", "GET", "/accounts", items="data"), A("send", "POST", "/accounts/{account_id}/messages", fields="fromAddress* toAddress* subject* content*"),
        A("messages", "GET", "/accounts/{account_id}/messages/view", items="data")]),
    P("gmail", "Gmail", "email", "https://gmail.googleapis.com/gmail/v1/users/me", bearer(help="OAuth access token (scope gmail.modify)"), test="/profile", res=[
        A("profile", "GET", "/profile"), A("labels", "GET", "/labels", items="labels"),
        R("messages", "/messages", item="/messages/{id}", items="messages", ops="lgd", filters="q maxResults:int labelIds"),
        A("send", "POST", "/messages/send", fields="raw*"), A("trash", "POST", "/messages/{id}/trash", desc="Move to trash"),
        R("drafts", "/drafts", item="/drafts/{id}", items="drafts", ops="lgcd", fields="message*:obj")]),
]
