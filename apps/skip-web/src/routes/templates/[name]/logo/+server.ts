import { env } from '$env/dynamic/private';
import { getApiAuthHeaders } from '$lib/server/auth';
import { error, type RequestHandler } from '@sveltejs/kit';

// skip-api ist im Browser nicht erreichbar; Logos laufen ueber diesen Proxy.
export const GET: RequestHandler = async ({ params, fetch, locals }) => {
	const headers = getApiAuthHeaders(locals);
	const res = await fetch(
		`${env.API_URL}/api/templates/${encodeURIComponent(params.name ?? '')}/logo`,
		{ headers }
	);

	if (!res.ok) {
		throw error(res.status, 'Logo nicht gefunden');
	}

	return new Response(res.body, {
		headers: {
			'content-type': res.headers.get('content-type') ?? 'application/octet-stream',
			'cache-control': res.headers.get('cache-control') ?? 'private, max-age=300'
		}
	});
};
