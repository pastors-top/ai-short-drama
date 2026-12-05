# Account authentication regression

Build the Java 21 API into an isolated directory, then set `PRODUCTION_TEST_JAR` to that jar and run:

```powershell
python tests/auth/integration.py
python tests/production/integration.py
python docs/api/test_openapi_contract.py
```

The HTTP suites create and stop their own PostgreSQL and API processes. They do not use existing accounts, worker credentials, or databases. `auth/integration.py` covers bootstrap with and without initial credentials, cookie flags, CSRF, worker isolation, rejected legacy tokens, account roles, concurrent last-admin protection, account disable/re-enable, password reset/change, token ownership/scopes/expiry/revocation, session expiry/logout and login throttling. Production tests create a personal WRITE token through an authenticated session via `tests/auth_client.py`.

Browser acceptance on 2026-11-12 also exercised login, reload/session restoration, account creation, member-only navigation, token creation and immediate revocation, password change/re-login, account disable, real XMLHttpRequest TXT upload with CSRF and no bearer header, and existing 720×1280 / 14.813-second MP4 preview. Temporary accounts, tokens and upload project were removed after checks; the original three projects were preserved. Browser extension autofill errors were traced to the password-manager extension, not application source.

Local bootstrap and HTTPS deployment instructions: [docs/local-auth.md](../../docs/local-auth.md).
