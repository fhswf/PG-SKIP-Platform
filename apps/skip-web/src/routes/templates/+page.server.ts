import { apiFetch } from '$lib/server/api';
import type { PageServerLoad } from './$types';
import type { AppTemplate } from '$lib/types/catalog';
import { error, redirect } from '@sveltejs/kit';

export const load: PageServerLoad = async ({ fetch, cookies, locals }) => {
	const res = await apiFetch(fetch, locals, '/catalog/templates');

	if (res.status === 401) {
		cookies.delete('skip_token', { path: '/' });
		cookies.delete('skip_user', { path: '/' });
		throw redirect(303, '/login');
	}

	if (!res.ok) {
		throw error(res.status, `Templates konnten nicht geladen werden (${res.status})`);
	}

	const templates: AppTemplate[] = await res.json();

	return { templates };
};
