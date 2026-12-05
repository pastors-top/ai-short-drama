"""Account-login helper for isolated integration servers (never logs credentials)."""
import http.cookiejar
import json
import urllib.request


def managed_token(base_url, username, password):
    jar = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    request = urllib.request.Request(base_url + '/api/v1/auth/login',
        data=json.dumps({'username': username, 'password': password}).encode(),
        headers={'Content-Type': 'application/json', 'X-Studio-Login': '1'})
    with client.open(request, timeout=15) as response:
        session = json.load(response)
    request = urllib.request.Request(base_url + '/api/v1/auth/tokens',
        data=json.dumps({'name': 'Isolated regression', 'scope': 'WRITE', 'expiresInDays': 1}).encode(),
        headers={'Content-Type': 'application/json', 'X-CSRF-Token': session['csrfToken']})
    with client.open(request, timeout=15) as response:
        token = json.load(response)['secret']
    with client.open(urllib.request.Request(base_url + '/api/v1/auth/logout', data=b'',
            headers={'X-CSRF-Token': session['csrfToken']}), timeout=15):
        pass
    return token
