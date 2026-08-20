import { redirect } from '@sveltejs/kit';
import type { RequestHandler } from './$types';

export const GET: RequestHandler = async ({ cookies }) => {
	cookies.delete('skip_token', { path: '/' });
	cookies.delete('skip_user', { path: '/' });
	cookies.delete('skip_oauth_state', { path: '/' });

	throw redirect(302, '/templates');
};
