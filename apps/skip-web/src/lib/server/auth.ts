import { env } from '$env/dynamic/private';
import http from 'node:http';
import https from 'node:https';

export interface UserProfile {
	name: string;
	email: string;
	username: string;
	groups: string[];
}

export function getAuthentikBaseUrl(): string {
	const issuer = env.OIDC_ISSUER_URL || 'http://auth.apps.localhost:8080/application/o/skip-platform/';
	try {
		const u = new URL(issuer);
		return `${u.protocol}//${u.host}`;
	} catch {
		return 'http://auth.apps.localhost:8080';
	}
}

export function createAuthorizationUrl(origin: string, state: string): string {
	const baseUrl = getAuthentikBaseUrl();
	const clientId = env.OIDC_CLIENT_ID || 'kTR1jMV4yE1AauRard9rMBoD0yBs1yQN8TEczVjh';
	const redirectUri = env.OIDC_REDIRECT_URI || `${origin}/auth/callback`;

	const params = new URLSearchParams({
		response_type: 'code',
		client_id: clientId,
		redirect_uri: redirectUri,
		scope: 'openid profile email groups',
		state
	});

	return `${baseUrl}/application/o/authorize/?${params.toString()}`;
}

export function createLogoutUrl(origin: string, idToken?: string): string {
	const baseUrl = getAuthentikBaseUrl();
	const postLogoutRedirect = encodeURIComponent(`${origin}/login`);
	let url = `${baseUrl}/application/o/skip-platform/end-session/?post_logout_redirect_uri=${postLogoutRedirect}`;
	if (idToken) {
		url += `&id_token_hint=${encodeURIComponent(idToken)}`;
	}
	return url;
}

function postForm<T = any>(
	urlString: string,
	formData: Record<string, string>,
	hostHeader?: string
): Promise<T> {
	const url = new URL(urlString);
	const body = new URLSearchParams(formData).toString();
	const isHttps = url.protocol === 'https:';
	const client = isHttps ? https : http;

	return new Promise((resolve, reject) => {
		const headers: Record<string, string | number> = {
			'Content-Type': 'application/x-www-form-urlencoded',
			'Content-Length': Buffer.byteLength(body)
		};
		if (hostHeader) {
			headers['Host'] = hostHeader;
		}

		const req = client.request(
			{
				protocol: url.protocol,
				hostname: url.hostname,
				port: url.port ? Number(url.port) : isHttps ? 443 : 80,
				path: `${url.pathname}${url.search}`,
				method: 'POST',
				headers
			},
			(res) => {
				let data = '';
				res.setEncoding('utf8');
				res.on('data', (chunk) => {
					data += chunk;
				});
				res.on('end', () => {
					if (res.statusCode && res.statusCode >= 200 && res.statusCode < 300) {
						try {
							resolve(JSON.parse(data));
						} catch (e) {
							reject(new Error(`Failed to parse token response: ${data}`));
						}
					} else {
						reject(new Error(`Token exchange failed (${res.statusCode}): ${data}`));
					}
				});
			}
		);

		req.on('error', (err) => {
			reject(err);
		});

		req.write(body);
		req.end();
	});
}

export async function exchangeCode(
	code: string,
	origin: string
): Promise<{ access_token: string; id_token?: string; expires_in?: number }> {
	const clientId = env.OIDC_CLIENT_ID || 'kTR1jMV4yE1AauRard9rMBoD0yBs1yQN8TEczVjh';
	const clientSecret =
		env.OIDC_CLIENT_SECRET ||
		'K32Ch9QIxp6RKZ4cqgMnSUgT2axdO25iHGYT8INefiYHCN7F1a8sWSC0yQwvnYin845sxVDNIPhkVjNysbRY4FQ1omGiEv5kuWESQJmgzuleYTtYMzfGN5XK7t7P2wbs';
	const redirectUri = env.OIDC_REDIRECT_URI || `${origin}/auth/callback`;

	// Der Token-Endpunkt wird serverseitig aufgerufen: im Cluster ueber die
	// interne Service-URL (OIDC_TOKEN_URL aus platform-env), sonst ueber den Ingress.
	const tokenUrl = env.OIDC_TOKEN_URL || `${getAuthentikBaseUrl()}/application/o/token/`;

	// Wichtig: Beim Aufruf über die interne Cluster-URL muss der Host-Header der öffentlichen
	// Authentik-URL übergeben werden (z. B. auth.localhost:8080), damit Authentik den Token-Issuer
	// ("iss") auf die öffentliche URL setzt und die OIDC RP-Initiated Logout-Validierung
	// (EndSessionView) mit id_token_hint nicht fehlschlägt.
	const publicBaseUrl = getAuthentikBaseUrl();
	let hostHeader: string | undefined;
	try {
		const u = new URL(publicBaseUrl);
		hostHeader = u.host;
	} catch {
		hostHeader = undefined;
	}

	return await postForm(
		tokenUrl,
		{
			grant_type: 'authorization_code',
			code,
			client_id: clientId,
			client_secret: clientSecret,
			redirect_uri: redirectUri
		},
		hostHeader
	);
}

export function decodeJwtPayload(token: string): Record<string, any> {
	try {
		const parts = token.split('.');
		if (parts.length < 2) return {};
		const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
		const json = decodeURIComponent(
			atob(base64)
				.split('')
				.map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
				.join('')
		);
		return JSON.parse(json);
	} catch {
		return {};
	}
}

export function extractUserProfile(tokens: {
	id_token?: string;
	access_token: string;
}): UserProfile {
	const payload = decodeJwtPayload(tokens.id_token || tokens.access_token);

	const username =
		payload.preferred_username ||
		payload.username ||
		payload.name ||
		payload.email ||
		payload.sub ||
		'User';
	const name = payload.name || payload.preferred_username || username;
	const email = payload.email || `${username}@fh-swf.de`;
	let groups: string[] = [];

	if (Array.isArray(payload.groups)) {
		groups = payload.groups;
	} else if (typeof payload.groups === 'string') {
		groups = [payload.groups];
	}

	return { name, email, username, groups };
}

export function getApiAuthHeaders(locals: App.Locals): Record<string, string> {
	if (locals.token) {
		return { Authorization: `Bearer ${locals.token}` };
	}
	return { 'X-User': 'developer@skip.de' };
}
