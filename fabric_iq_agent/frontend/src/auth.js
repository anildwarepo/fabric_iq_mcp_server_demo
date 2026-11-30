import { InteractionRequiredAuthError, PublicClientApplication } from "@azure/msal-browser";

export async function initializeAuth() {
  const ids = {};
  for (const key of ["VITE_TENANT_ID", "VITE_SPA_CLIENT_ID", "VITE_API_CLIENT_ID"]) {
    const id = import.meta.env[key]?.trim();
    if (!/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(id ?? "")) {
      throw new Error(`Set ${key} to its Entra GUID in .env.local, then restart Vite or rebuild.`);
    }
    ids[key] = id;
  }
  const redirectUri = `${window.location.origin}/`;
  const scopes = [`api://${ids.VITE_API_CLIENT_ID}/${import.meta.env.VITE_API_SCOPE_NAME ?? "access_as_user"}`];
  const client = new PublicClientApplication({
    auth: {
      clientId: ids.VITE_SPA_CLIENT_ID,
      authority: `https://login.microsoftonline.com/${ids.VITE_TENANT_ID}`,
      redirectUri,
      postLogoutRedirectUri: redirectUri,
    },
    cache: { cacheLocation: "sessionStorage" },
  });
  await client.initialize();
  const result = await client.handleRedirectPromise();
  if (result?.account) client.setActiveAccount(result.account);
  const account = client.getActiveAccount();
  return {
    account,
    signIn: () => client.loginRedirect({ scopes }),
    signOut: () => client.logoutRedirect({ account }),
    async accessToken() {
      try {
        return (await client.acquireTokenSilent({ scopes, account })).accessToken;
      } catch (error) {
        if (!(error instanceof InteractionRequiredAuthError)) throw error;
        await client.acquireTokenRedirect({ scopes, account });
        return null;
      }
    },
  };
}
