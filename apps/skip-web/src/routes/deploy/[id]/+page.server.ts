import { API_URL } from '$env/static/private';
import type { PageServerLoad, Actions } from '../$types';
import { fail, redirect } from '@sveltejs/kit';

export const load: PageServerLoad = async ({ fetch, params }) => {
	const res = await fetch(`${API_URL}/api/templates/${params.id}`);

	if (!res.ok) {
		throw new Error(`Template '${params.id}' not found`);
	}

	const template = await res.json();

	return { template };
};

export const actions: Actions = {
	deploy: async ({ fetch, request, params }) => {
		const form = await request.formData();

		const release_name = form.get('release_name') as string;
		const namespace = form.get('namespace') as string;

		// Collect all template field values from the form
		const values: Record<string, string> = {};
		for (const [key, value] of form.entries()) {
			if (key !== 'release_name' && key !== 'namespace') {
				values[key] = value as string;
			}
		}

		const res = await fetch(`${API_URL}/api/deployments`, {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({
				template_id: params.id,
				release_name,
				namespace,
				values
			})
		});

		if (!res.ok) {
			const error = await res.json();
			return fail(res.status, { error: error.detail ?? 'Deploy failed' });
		}

		redirect(303, `/deployments`);
	}
};
