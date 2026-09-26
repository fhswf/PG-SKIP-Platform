import { createLogoutUrl, decodeJwtPayload, getAuthentikBaseUrl } from '$lib/server/auth';
import { redirect } from '@sveltejs/kit';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async ({ url, cookies }) => {
	const idToken = cookies.get('skip_id_token');
	cookies.delete('skip_token', { path: '/' });
	cookies.delete('skip_user', { path: '/' });
	cookies.delete('skip_id_token', { path: '/' });
	cookies.delete('skip_oauth_state', { path: '/' });

	const publicBaseUrl = getAuthentikBaseUrl();

	if (idToken) {
		const payload = decodeJwtPayload(idToken);
		// Authentiks EndSessionView validiert, dass der Issuer im id_token_hint exakt dem
		// Issuer der aktuellen Host-Anfrage entspricht (http://auth.localhost:8080/application/o/skip-platform/).
		// Falls noch ein alter Token mit internem Cluster-Hostname vorliegt, würde Authentik mit 400 antworten.
		const isMatchingIssuer = payload.iss && !payload.iss.includes('authentik-server.authentik.svc');
		if (isMatchingIssuer) {
			const logoutUrl = createLogoutUrl(url.origin, idToken);
			throw redirect(302, logoutUrl);
		}
	}

	// Falls kein id_token vorliegt oder der Token einen veralteten internen Issuer hat:
	// Zurück zur SKIP-Loginseite leiten.
	throw redirect(302, '/login');
};

