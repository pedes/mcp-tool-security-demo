#!/usr/bin/env python3
"""Create the private .local/ folder for the local demo stack. Never prints secrets.

Generates the Keycloak realm import with two synthetic users, the demo environment file
and the backend credentials. Existing backend credentials are reused so the CloudHub app
does not need new properties every time.
"""
import argparse
import json
import os
import secrets
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.local'
USERS = {'support.reader': ['reader'], 'support.supervisor': ['supervisor']}
DEFAULT_BACKEND = ''  # set with --backend-url, or in .local/demo.env after scripts/deploy_backend.sh


def private_write(path, content, overwrite=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if overwrite else os.O_EXCL)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(content)


def read_env(path):
    if not path.exists():
        return {}
    return dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line and not line.startswith('#'))


def build_realm(mcp_resource, redirect_uris, passwords):
    template = (ROOT / 'identity/realm-template.json').read_text().replace('__MCP_RESOURCE__', mcp_resource)
    realm = json.loads(template)
    realm['clients'][0]['redirectUris'] = redirect_uris
    realm['users'] = [
        {'username': name, 'enabled': True, 'emailVerified': True,
         'firstName': name.split('.')[1].capitalize(), 'lastName': 'Demo', 'email': f'{name}@example.invalid',
         'realmRoles': roles,
         'credentials': [{'type': 'password', 'value': passwords[name], 'temporary': False}]}
        for name, roles in USERS.items()
    ]
    return realm


def main():
    p = argparse.ArgumentParser(description=__doc__)
    # The bridge's transcoding router is set to "/" (scripts/anypoint.py apply), so the MCP endpoint is the API base
    # path itself: the same URL as the protected resource metadata "resource" and the token audience.
    p.add_argument('--mcp-resource', default='http://localhost:8081/mcp', help='Exact MCP endpoint; becomes the token audience')
    p.add_argument('--backend-url', default=None, help='Defaults to the BACKEND_URL already in .local/demo.env')
    p.add_argument('--redirect-uri', action='append', default=None,
                   help='Allowed OAuth redirect URI; repeat for the agent callback')
    p.add_argument('--refresh-realm', action='store_true', help='Rewrite realm.json, keeping user passwords and secrets')
    a = p.parse_args()

    r = urlparse(a.mcp_resource)
    loopback = r.hostname in ('localhost', '127.0.0.1')
    if r.query or r.fragment or not r.netloc or not (r.scheme == 'https' or (r.scheme == 'http' and loopback)):
        p.error('MCP resource must be an exact HTTPS URL, or HTTP on loopback, without query or fragment')
    redirects = a.redirect_uri or ['http://127.0.0.1:8765/callback']

    LOCAL.mkdir(exist_ok=True)
    LOCAL.chmod(0o700)
    env_path, users_path, realm_path = LOCAL / 'demo.env', LOCAL / 'users.json', LOCAL / 'realm.json'
    if realm_path.exists() and not a.refresh_realm:
        p.error('.local/realm.json exists. Use --refresh-realm to rewrite it while keeping secrets.')

    env = read_env(env_path)
    backend = {}
    if (LOCAL / 'backend.json').exists():
        backend = json.loads((LOCAL / 'backend.json').read_text())
    shared = env.get('BACKEND_SHARED_SECRET') or backend.get('backend.sharedSecret') or secrets.token_urlsafe(48)
    reset = env.get('DEMO_RESET_SECRET') or backend.get('demo.resetSecret') or secrets.token_urlsafe(48)
    passwords = json.loads(users_path.read_text()) if users_path.exists() else {}
    for name in USERS:
        passwords.setdefault(name, secrets.token_urlsafe(18))

    env.update({
        'GATEWAY_VERSION': env.get('GATEWAY_VERSION', '1.15.0'),
        'KEYCLOAK_ADMIN_USERNAME': env.get('KEYCLOAK_ADMIN_USERNAME', 'kc-operator'),
        'KEYCLOAK_ADMIN_PASSWORD': env.get('KEYCLOAK_ADMIN_PASSWORD') or secrets.token_urlsafe(24),
        'ISSUER': 'http://localhost:8180/realms/mcp-security-demo',
        'JWKS_URL': 'http://keycloak:8080/realms/mcp-security-demo/protocol/openid-connect/certs',
        'MCP_RESOURCE': a.mcp_resource,
        'BACKEND_URL': (a.backend_url or env.get('BACKEND_URL') or DEFAULT_BACKEND).rstrip('/'),
        'BACKEND_SHARED_SECRET': shared,
        'DEMO_RESET_SECRET': reset,
    })
    private_write(env_path, ''.join(f'{k}={v}\n' for k, v in env.items()), overwrite=True)
    private_write(users_path, json.dumps(passwords, indent=2) + '\n', overwrite=True)
    private_write(realm_path, json.dumps(build_realm(a.mcp_resource, redirects, passwords), indent=2) + '\n', overwrite=True)
    (LOCAL / 'gateway').mkdir(exist_ok=True)
    (LOCAL / 'tokens').mkdir(exist_ok=True)
    print('Wrote .local/demo.env, .local/users.json and .local/realm.json. No secrets printed.')
    print('User passwords are in .local/users.json. Backend secrets must match the CloudHub app properties.')


if __name__ == '__main__':
    main()
