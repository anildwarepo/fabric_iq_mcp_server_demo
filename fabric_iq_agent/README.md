# Fabric IQ web agent

A React frontend and FastAPI backend for asking questions about Power BI reports
and semantic models through Fabric IQ MCP. The backend runs a Microsoft Agent
Framework agent against an Azure model deployment directly; no saved Foundry agent
or Foundry MCP connection is required.

## Prerequisites

- Windows with PowerShell 7 (`pwsh`) for the combined launcher.
- Python 3.12 for the backend. Ensure `python --version` reports the intended
  interpreter before creating the virtual environment.
- Node.js and npm for the frontend. Vite 7 requires Node.js 20.19+ on the 20.x
  line, or 22.12+ on later lines; Node.js 22.12+ is recommended.
- Azure CLI (`az`) for local model authentication.
- A Microsoft Entra tenant where you can configure two app registrations and
  arrange the required delegated permission consent.
- An Azure model deployment supporting **Chat Completions**, streaming, and
  function calling. The backend uses `OpenAIChatClient` with `/openai/v1/`.
- A user with access to the Fabric reports/semantic models you want to query,
  and network access to the public Fabric IQ MCP endpoint.

The commands below assume the repository is checked out at
`C:\repos\fabric_data_agent_mcp_server`. Adjust that path for your checkout.

## 1. Configure Microsoft Entra applications

Use two registrations in the **same tenant**. Find each registration under
**Microsoft Entra ID > App registrations** in the Azure portal. Application IDs
below mean **Application (client) ID**, not Object ID.

### Backend API registration

1. Create a single-tenant app registration for the backend.
2. Under **Expose an API**, set the Application ID URI to `api://<API_CLIENT_ID>`
   and add a delegated scope named `access_as_user`.
3. In the app manifest, set `api.requestedAccessTokenVersion` to `2`.
4. Under **API permissions > Add a permission > Power BI Service > Delegated
   permissions**, add `Item.Read.All` and `Item.Execute.All`.
5. Arrange consent for those downstream permissions before testing the
   on-behalf-of (OBO) exchange. An administrator can grant consent according to
   your tenant policy.
6. Under **Certificates & secrets**, create a client secret. Copy its **value**,
   not its secret ID, for `API_CLIENT_SECRET`. Keep it only on the backend.

### Frontend SPA registration

1. Create a separate single-tenant app registration in the same tenant.
2. Under **Authentication > Add a platform > Single-page application**, register
   the redirect URI `http://localhost:5173/`.
3. Under **API permissions > Add a permission > My APIs**, select the backend API
   and its delegated `access_as_user` scope.
4. Ensure the test user can consent or that consent has already been granted.

The SPA does not need a client secret. Record the tenant ID, backend client ID,
and SPA client ID for the environment settings below.

## 2. Configure model access

Grant the identity used by the backend permission to invoke the model, for example
**Cognitive Services OpenAI User** on the Azure OpenAI resource. For local
development, sign in with Azure CLI:

```powershell
az login --tenant "<tenant-id>"
```

The backend uses `DefaultAzureCredential` for model access, which can use this
Azure CLI login. If other supported credentials are configured in your environment,
they can take precedence; make sure the selected identity has model access.

This identity is **not** used to access Fabric. Fabric calls always use the
browser user's delegated Power BI token obtained through OBO.

## 3. Configure environment settings

From the app directory, copy the templates once. Do not overwrite existing local
settings if they are already configured.

```powershell
Set-Location C:\repos\fabric_data_agent_mcp_server\fabric_iq_agent
Copy-Item .env.example .env
Copy-Item .\frontend\.env.example .\frontend\.env.local
```

### Backend: `.env`

Edit [`.env`](.env) using [`.env.example`](.env.example) as the template:

```dotenv
TENANT_ID=<directory-tenant-id>
SPA_CLIENT_ID=<frontend-application-client-id>
API_CLIENT_ID=<backend-application-client-id>
API_CLIENT_SECRET=<backend-client-secret-value>
AZURE_OPENAI_ENDPOINT=https://<your-resource>.services.ai.azure.com
AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=<your-model-deployment-name>
```

| Setting | Required | Value |
| --- | --- | --- |
| `TENANT_ID` | Yes | Directory (tenant) ID shared by both registrations; a GUID. |
| `SPA_CLIENT_ID` | Yes | Frontend registration's Application (client) ID; the API accepts only this calling SPA. |
| `API_CLIENT_ID` | Yes | Backend registration's Application (client) ID; used for token validation and OBO. |
| `API_CLIENT_SECRET` | Yes | Backend client secret **value** used for OBO. |
| `AZURE_OPENAI_ENDPOINT` | Yes | Your model resource root endpoint, without a project path, agent path, or `/openai/v1/` suffix. |
| `AZURE_OPENAI_CHAT_DEPLOYMENT_NAME` | Yes | Actual deployment name in your Azure resource, not necessarily the model catalog name. |
| `API_SCOPE_NAME` | No | Backend delegated scope name; defaults to `access_as_user`. |

The model resource/deployment in the template are examples, not resources created
by this app. Replace them with your own accessible deployment. The backend loads
this file automatically; existing process environment variables take precedence.
Restart the backend after changing its settings.

### Frontend: `frontend\.env.local`

Edit [`frontend/.env.local`](frontend/.env.local) using
[`frontend/.env.example`](frontend/.env.example) as the template:

```dotenv
VITE_TENANT_ID=<same-tenant-id-as-backend>
VITE_SPA_CLIENT_ID=<same-SPA_CLIENT_ID-as-backend>
VITE_API_CLIENT_ID=<same-API_CLIENT_ID-as-backend>
```

| Setting | Required | Value |
| --- | --- | --- |
| `VITE_TENANT_ID` | Yes | Same GUID as backend `TENANT_ID`. |
| `VITE_SPA_CLIENT_ID` | Yes | Same GUID as backend `SPA_CLIENT_ID`. |
| `VITE_API_CLIENT_ID` | Yes | Same GUID as backend `API_CLIENT_ID`. |
| `VITE_API_SCOPE_NAME` | No | Same scope name as backend `API_SCOPE_NAME`; defaults to `access_as_user`. |

For example, if an existing registration exposes `read` instead of `access_as_user`,
add `API_SCOPE_NAME=read` to the backend settings and `VITE_API_SCOPE_NAME=read`
to the frontend settings. This changes only the SPA-to-API scope, not the
downstream Power BI permissions.

All `VITE_` values are public browser configuration. **Never add client secrets
or tokens to them.** Local environment files are ignored by Git. Restart Vite
after editing frontend settings; rebuild for changes to a production bundle.

## 4. Install and run

### Option A: Start both services with the launcher

Run from the **repository root**, after completing configuration and Azure login:

```powershell
Set-Location C:\repos\fabric_data_agent_mcp_server
pwsh -File .\run-all.ps1 -Install
```

The launcher creates `fabric_iq_agent\.venv` if missing, installs the backend
requirements, restores frontend dependencies, and starts both services.
On subsequent runs, omit `-Install` to reuse installed dependencies:

```powershell
pwsh -File .\run-all.ps1
```

It also installs backend dependencies when creating a new virtual environment,
and frontend dependencies when Vite is missing. Press **Ctrl+C** in the launcher
terminal to stop both servers.

To check HTTP startup and then stop both servers automatically:

```powershell
pwsh -File .\run-all.ps1 -SmokeTest
```

The smoke test checks the backend OpenAPI route and frontend page only. It does
not validate sign-in, permission consent, model inference, or Fabric queries.

### Option B: Run the backend and frontend separately

**Terminal 1 - backend:**

```powershell
Set-Location C:\repos\fabric_data_agent_mcp_server\fabric_iq_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Create the virtual environment and install requirements on first setup; subsequent
runs need only the Uvicorn command. No virtual environment activation is required.
For backend development, optionally append `--reload`.

**Terminal 2 - frontend:**

```powershell
Set-Location C:\repos\fabric_data_agent_mcp_server\fabric_iq_agent\frontend
npm ci
npm run dev
```

Run `npm ci` on first setup and after dependency lockfile changes. The frontend's
[`.npmrc`](frontend/.npmrc) uses the approved CFS-protected npm feed
`https://packagefeedproxy.microsoft.io/npm/`; do not switch to a public registry
to work around package availability. On Microsoft-managed devices, pip also
needs the approved package feed; use your machine's configured pip settings.

Press **Ctrl+C** in each terminal to stop its service.

### Local URLs

| Component | URL | Purpose |
| --- | --- | --- |
| Frontend | `http://localhost:5173/` | Open this URL to sign in and chat. |
| Backend API docs | `http://127.0.0.1:8000/docs` | FastAPI's generated API documentation. |
| Backend OpenAPI | `http://127.0.0.1:8000/openapi.json` | Unauthenticated startup/schema check. |
| Chat API | `POST /api/chat` | Authenticated streaming endpoint. |

Vite proxies `/api` to `http://127.0.0.1:8000`, so no separate frontend API URL
setting is needed. Keep both default ports unless you also update the
[Vite proxy configuration](frontend/vite.config.js), launcher as applicable, and
SPA redirect URI. Use `localhost:5173` in the browser to match the registered URI.
The backend has no dedicated health endpoint; a 404 at its root is expected.

## 5. Verify the app

1. Open `http://localhost:5173/` and sign in with a user who can access the target
   Fabric content.
2. Ask a discovery question, such as `Find Power BI reports with "Sales" in the name.`
3. Ask a query against a report or semantic model you can open in Fabric. Replace
   sample names in the FAQ prompts with your own workspace/model names.
4. Expand the tool cards to inspect the arguments and raw Fabric IQ responses,
   and compare the answer with the source report.

Follow-up questions in the same chat include earlier questions and answers
(not tool payloads) for context. The backend starts a fresh agent/MCP session per
request and re-runs tools for current data. Chats appear under **Recent** and are
stored only in the browser tab's session storage for that account; signing out
clears them.

### Identity boundary and RLS verification

The browser sends a token **for the FastAPI backend**. The API validates the
signed token and uses MSAL OBO to obtain a **Power BI** user token. Only the
request's Fabric IQ MCP HTTP client receives that token. The model gets tool
schemas and tool results, not the user's token. A failed OBO exchange stops the
request; it never retries as the developer.

To verify row-level security, use a workspace **Viewer** with a known RLS role,
ask for a count on a specific semantic model, and compare with Power BI as that
same user. Repeat with a differently restricted Viewer. Discovery alone does
not test RLS.

### Offline checks

Backend, from the app directory:

```powershell
Set-Location C:\repos\fabric_data_agent_mcp_server\fabric_iq_agent
.\.venv\Scripts\python.exe -m unittest backend.test_auth backend.test_agent
```

Frontend:

```powershell
Set-Location C:\repos\fabric_data_agent_mcp_server\fabric_iq_agent\frontend
npm test
npm run build
```

These checks do not replace a browser test with an actual tenant, consenting user,
accessible model deployment, and Fabric report.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Frontend asks you to set a `VITE_` ID | All three required IDs must be GUIDs in `frontend\.env.local`. Restart Vite after editing. |
| Redirect URI mismatch during sign-in | Register `http://localhost:5173/` under the SPA platform and open that exact origin. |
| Port 8000 or 5173 is already in use | Stop the known conflicting service or deliberately reconfigure the ports and proxy. The launcher and Vite do not silently select another port. |
| `503 Backend authentication is not configured` | Check the three backend GUIDs and a nonempty backend client secret, then restart the backend. |
| `401` or `403` before streaming | Check tenant/client ID alignment, v2 access tokens, delegated scope name, and consent. The API accepts only tokens requested by the configured SPA. |
| `fabric_consent_required` | Grant the backend delegated Power BI `Item.Read.All` and `Item.Execute.All` consent, then sign in again. Granting only the SPA-to-API scope is not enough. |
| Power BI delegated token exchange fails | Check backend secret value/expiry and downstream delegated permissions. |
| Error after streaming starts | Use the displayed reference to find the backend log entry. Check model endpoint/deployment name, model identity permissions, and the user's access to the Fabric item. |
| Package install fails on a managed device | Check approved feed connectivity and package availability; do not bypass the feed policy with another registry. |

This sample targets the public Fabric IQ MCP endpoint. Tenant private-link setups
need the [documented private-link endpoint](https://learn.microsoft.com/en-us/fabric/iq/connectors/fabric-iq-mcp)
and appropriate network access; the endpoint is currently fixed in
[`backend/agent.py`](backend/agent.py), not configurable through `.env`.

## Hosting notes

Build the frontend with `npm run build`; its output is in `frontend\dist`.
Vite's development proxy is not included in that build. Serve the frontend and
API under one HTTPS origin, route `/api` to FastAPI without buffering streaming
responses, and register the hosted SPA redirect URI including its trailing `/`.
Rebuild with the correct frontend environment values for the target tenant.
Keep the backend client secret in a secret store and configure an appropriate
`DefaultAzureCredential` identity for model access.

The chat response is NDJSON with `tool_call`, `tool_result`, `delta`, `done`,
and `error` events. Tool arguments and results are truncated at 20,000 characters
each for display.
