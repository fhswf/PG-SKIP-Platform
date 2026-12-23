import { env } from '$env/dynamic/private';
import { getApiAuthHeaders } from '$lib/server/auth';
import type { PageServerLoad } from './$types';
import type { TemplateSummary } from '$lib/types/templates';
import { error, redirect } from '@sveltejs/kit';

export const load: PageServerLoad = async ({ fetch, cookies, locals }) => {
	const headers = getApiAuthHeaders(locals);

	const res = await fetch(`${env.API_URL}/api/templates`, {
		headers
	});

	if (res.status === 401) {
		cookies.delete('skip_token', { path: '/' });
		cookies.delete('skip_user', { path: '/' });
		throw redirect(303, '/login');
	}

	if (!res.ok) {
		throw error(res.status, `Templates konnten nicht geladen werden (${res.status})`);
	}

	const templates: TemplateSummary[] = await res.json();

	return { templates };
};
