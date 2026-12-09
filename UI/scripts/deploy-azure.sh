#!/usr/bin/env bash
# Deploy the public build (UI/out) to the Azure Static Web App.
# Run `npm run build:public` first; needs `az login`. The deployment key is
# fetched at run time and never written to disk.
set -euo pipefail
cd "$(dirname "$0")/.."
APP="${SWA_APP:-pit-delays}" GROUP="${SWA_GROUP:-rg-toolchain}"
[ -f out/data/explore_slices.json ] && grep -q '"public":true' out/data/meta.json \
  || { echo "out/ is not a public build; run npm run build:public" >&2; exit 1; }
[ ! -e out/data/flights_binary.json ] || { echo "out/ contains per-flight data; refusing to deploy" >&2; exit 1; }
TOKEN="$(PYTHONWARNINGS=ignore az staticwebapp secrets list -n "$APP" -g "$GROUP" --query properties.apiKey -o tsv 2>/dev/null)"
npx --yes @azure/static-web-apps-cli@2 deploy out --deployment-token "$TOKEN" --env production
echo "Live at https://$(PYTHONWARNINGS=ignore az staticwebapp show -n "$APP" -g "$GROUP" --query defaultHostname -o tsv 2>/dev/null)"
