import os
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

if __package__:
    from . import auth
else:
    import auth


class FabricTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = jwt.algorithms.RSAAlgorithm.to_jwk(cls.key.public_key(), as_dict=True)
        cls.jwks = {"keys": [{**jwk, "kid": "test-key", "use": "sig", "alg": "RS256"}]}

    def setUp(self):
        self.tenant, self.api, self.spa = (str(uuid4()) for _ in range(3))
        config = {"TENANT_ID": self.tenant, "API_CLIENT_ID": self.api,
                  "SPA_CLIENT_ID": self.spa, "API_CLIENT_SECRET": "test-secret",
                  "API_SCOPE_NAME": "access_as_user"}
        self.enter(patch.dict(os.environ, config))
        self.authority = f"https://login.microsoftonline.com/{self.tenant}"
        now = int(time.time())
        self.claims = dict(ver="2.0", tid=self.tenant, aud=self.api, iss=self.authority + "/v2.0",
                           nbf=now-60, exp=now+300, oid=str(uuid4()), azp=self.spa,
                           scp="other access_as_user")
        self.enter(patch.object(jwt.PyJWKClient, "fetch_data", return_value=self.jwks))
        self.client_factory = self.enter(patch.object(auth.msal, "ConfidentialClientApplication"))
        self.exchange = self.client_factory.return_value.acquire_token_on_behalf_of
        self.exchange.return_value = {"access_token": "downstream-token"}
        self.addCleanup(auth._client.cache_clear)
        self.addCleanup(auth._keys.cache_clear)
        app = FastAPI()
        self.received = []

        @app.get("/")
        def route(token: str = Depends(auth.fabric_token)):
            self.received.append(token)
            return {"ok": True}

        self.http = TestClient(app)
        self.addCleanup(self.http.close)

    def enter(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def sign(self, **changes):
        return jwt.encode({**self.claims, **changes}, self.key, algorithm="RS256",
                          headers={"kid": "test-key"})

    def request(self, token):
        return self.http.get("/", headers={"Authorization": f"Bearer {token}"})

    def test_exchanges_only_the_callers_assertion_for_both_power_bi_scopes(self):
        for oid in (str(uuid4()), str(uuid4())):
            assertion = self.sign(oid=oid)
            self.exchange.return_value = {"access_token": oid}
            response = self.request(assertion)
            self.assertEqual(response.json(), {"ok": True})
            self.assertEqual(self.received[-1], oid)
            self.exchange.assert_called_with(user_assertion=assertion, scopes=[
                "https://analysis.windows.net/powerbi/api/Item.Read.All",
                "https://analysis.windows.net/powerbi/api/Item.Execute.All",
            ])
        self.client_factory.assert_called_once_with(self.api, authority=self.authority,
                                                   client_credential="test-secret", timeout=10)

    def test_rejects_invalid_tokens_before_exchange(self):
        for change in ({"ver": "1.0"}, {"tid": str(uuid4())}, {"iss": self.authority},
                       {"aud": self.spa}, {"exp": 1}, {"nbf": int(time.time())+600},
                       {"oid": ""}, {"oid": None}):
            with self.subTest(change=change):
                self.assertEqual(self.request(self.sign(**change)).status_code, 401)
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        invalid = jwt.encode(self.claims, other_key, algorithm="RS256", headers={"kid": "test-key"})
        for response in (self.request(invalid), self.request("malformed"), self.http.get("/"),
                         self.http.get("/", headers={"Authorization": "Basic abc"})):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.client_factory.assert_not_called()

    def test_rejects_wrong_client_and_non_delegated_permissions(self):
        for change in ({"azp": None}, {"azp": self.api}, {"scp": None, "roles": ["access_as_user"]},
                       {"scp": "not_access_as_user"}, {"idtyp": "app"}):
            with self.subTest(change=change):
                self.assertEqual(self.request(self.sign(**change)).status_code, 403)
        self.client_factory.assert_not_called()

    def test_sanitizes_exchange_errors_and_identifies_missing_consent(self):
        assertion = self.sign()
        for result in ({"error": "invalid_grant", "error_codes": [65001]},
                       {"error": "invalid_grant", "suberror": "consent_required"},
                       {"error": "invalid_client"}):
            self.exchange.return_value = {**result, "error_description": assertion}
            response = self.request(assertion)
            self.assertEqual(response.status_code, 403)
            self.assertNotIn(assertion, response.text)
            if result["error"] == "invalid_grant":
                self.assertEqual(response.json()["detail"]["code"], "fabric_consent_required")
                self.assertIn("Item.Execute.All", response.text)
        self.exchange.side_effect = RuntimeError("test-secret " + assertion)
        response = self.request(assertion)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(assertion, response.text)
        self.assertNotIn("test-secret", response.text)

    def test_missing_secret_fails_closed(self):
        del os.environ["API_CLIENT_SECRET"]
        self.assertEqual(self.request(self.sign()).status_code, 503)
        self.client_factory.assert_not_called()

    def test_existing_registration_scope_replaces_default(self):
        with patch.dict(os.environ, API_SCOPE_NAME="read"):
            self.assertEqual(self.request(self.sign(scp="access_as_user")).status_code, 403)
            self.assertEqual(self.request(self.sign(scp="read")).status_code, 200)


if __name__ == "__main__":
    unittest.main()
