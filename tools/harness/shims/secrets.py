# Harness-only secrets. The real token never enters the runtime: the proxy in
# device.mjs swaps this placeholder for `gh auth token` on the way out.
WIFI_SSID = "harness"
WIFI_PASSWORD = "harness"
REGION = "eu"
TIMEZONE = 2
GITHUB_TOKEN = "harness"
