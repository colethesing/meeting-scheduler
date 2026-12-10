# Deployment notes (raw material for CSCI450_Deployment_Guide.docx)

Live URL: https://meeting-scheduler-1e57d3.azurewebsites.net (health: /healthz)

| Resource | Name | Region | Tier |
|---|---|---|---|
| Resource group | rg-meeting-scheduler | northcentralus (metadata only) | — |
| PostgreSQL Flexible Server | pg-meeting-1e57d3b (db `scheduler`) | canadacentral | Burstable B1ms, PG 16, 32 GB |
| App Service plan | plan-meeting-scheduler | canadacentral | Linux B1 |
| Web app | meeting-scheduler-1e57d3 | canadacentral | Python 3.11 |

## Steps

```powershell
az login
az provider register -n Microsoft.DBforPostgreSQL --wait
az policy assignment list --query "[?displayName=='Allowed resource deployment regions'].parameters"

az group create -n rg-meeting-scheduler -l northcentralus

az postgres flexible-server create -g rg-meeting-scheduler -n pg-meeting-1e57d3b -l canadacentral `
  --admin-user scheduleradmin --admin-password <generated, not recorded> `
  --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 16 --public-access 0.0.0.0 --yes
az postgres flexible-server db create -g rg-meeting-scheduler -s pg-meeting-1e57d3b -n scheduler

az appservice plan create -g rg-meeting-scheduler -n plan-meeting-scheduler -l canadacentral --is-linux --sku B1
az webapp create -g rg-meeting-scheduler -p plan-meeting-scheduler -n meeting-scheduler-1e57d3 --runtime "PYTHON:3.11"
az webapp config set -g rg-meeting-scheduler -n meeting-scheduler-1e57d3 --startup-file "gunicorn --bind=0.0.0.0 --timeout 600 app:app"
az webapp update -g rg-meeting-scheduler -n meeting-scheduler-1e57d3 --https-only true
az webapp config appsettings set -g rg-meeting-scheduler -n meeting-scheduler-1e57d3 --settings `
  DB_HOST=pg-meeting-1e57d3b.postgres.database.azure.com DB_NAME=scheduler DB_USER=scheduleradmin `
  DB_PASSWORD=<secret> DB_PORT=5432 DB_SSLMODE=require LOG_LEVEL=INFO SECRET_KEY=<random> SCM_DO_BUILD_DURING_DEPLOYMENT=true
az webapp log config -g rg-meeting-scheduler -n meeting-scheduler-1e57d3 --docker-container-logging filesystem --application-logging filesystem

git archive -o deploy.zip HEAD
az webapp deploy -g rg-meeting-scheduler -n meeting-scheduler-1e57d3 --src-path deploy.zip --type zip
curl https://meeting-scheduler-1e57d3.azurewebsites.net/healthz   # {"database":"postgres","status":"ok"}
```

View logs: `az webapp log tail -g rg-meeting-scheduler -n meeting-scheduler-1e57d3` or Portal → Log stream.

## Problems hit (troubleshooting record)

1. **`--database-name` rejected** by `flexible-server create` in the current CLI (now only for elastic clusters). Fix: create the database separately with `flexible-server db create`.
2. **RegionalAllocationFailed** in northcentralus: no B1ms capacity. Tried other regions.
3. **"The location is restricted from performing this operation"** in southcentralus, eastus2, eastus: the student subscription limits PostgreSQL to certain regions. canadacentral worked.
4. **Name conflict in canadacentral**: the failed northcentralus attempt left a reserved server name. Fix: use a new name (`...b`).
5. **`az webapp config set --https-only` not recognized**: set HTTPS-only with `az webapp update --https-only true` instead.
6. First startup took ~156 s (pip build + container start); normal for a first deploy.
