import { API_URL } from '$env/static/private';
import { getApiAuthHeaders } from '$lib/server/auth';
import type { PageServerLoad, Actions } from './$types';
import { fail, redirect } from '@sveltejs/kit';

export const load: PageServerLoad = async ({ fetch, params, locals }) => {
	const headers = getApiAuthHeaders(locals);

	const [templatesRes, schemaRes, nsRes] = await Promise.all([
		fetch(`${API_URL}/api/templates`, { headers }),
		fetch(`${API_URL}/api/templates/${params.id}/schema`, { headers }),
		fetch(`${API_URL}/api/namespaces`, { headers })
	]);

	if (!templatesRes.ok || !schemaRes.ok) {
		throw new Error(`Template '${params.id}' not found`);
	}

	const templates = await templatesRes.json();
	const card = templates.find((item: { name: string }) => item.name === params.id);
	if (!card) throw new Error(`Template '${params.id}' not found`);
	const definition = await schemaRes.json();
	const template = { ...card, formSchema: definition.schema, formHints: definition.formHints };

	let allowedNamespaces: string[] = ['team-data'];
	if (nsRes.ok) {
		const nsData = await nsRes.json();
		allowedNamespaces = nsData.namespaces || ['team-data'];
	}

	return { template, allowedNamespaces };
};

export const actions: Actions = {
	deploy: async ({ fetch, request, params, locals }) => {
		const headers = getApiAuthHeaders(locals);
		const form = await request.formData();
		const name = String(form.get('release_name') ?? '');
		const namespace = String(form.get('namespace') ?? '');
		const values = Object.fromEntries(
			[...form.entries()]
				.filter(([key]) => !['release_name', 'namespace'].includes(key))
				.map(([key, value]) => [key, String(value)])
		);
		const response = await fetch(`${API_URL}/api/apps`, {
			method: 'POST',
			headers: { ...headers, 'Content-Type': 'application/json' },
			body: JSON.stringify({ template: params.id, name, namespace, values })
		});
		if (!response.ok) {
			const body = await response.json().catch(() => ({}));
			return fail(response.status, { error: body.detail ?? `Deployment failed (${response.status})` });
		}
		redirect(303, `/deployments?success=${encodeURIComponent(name)}`);
	}
};
