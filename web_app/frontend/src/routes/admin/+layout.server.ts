import { redirect } from '@sveltejs/kit';
import type { LayoutServerLoad } from './$types';
import { isVerifiedOrgOwner } from '../../hooks.server';

export const load: LayoutServerLoad = ({ locals }) => {
	if (!locals.session || !locals.user) {
		return redirect(303, '/login');
	}
	if (!isVerifiedOrgOwner(locals.user)) {
		return redirect(303, '/unauthorized');
	}
	return {
		owner: {
			name: locals.user.name,
			email: locals.user.email
		}
	};
};
