import { getCurrentAuthEndpointContext } from '@better-auth/core/context';
import type { BetterAuthOptions } from 'better-auth';

/** Persist server-owned role fields only after this OAuth request verified ownership. */
export function createGithubOwnerPersistence(orgName: string) {
	const verifiedEmails = new WeakMap<object, string>();
	type UserBeforeHook = NonNullable<
		NonNullable<NonNullable<BetterAuthOptions['databaseHooks']>['user']>['update']
	>['before'];

	const before: UserBeforeHook = (user, context) => {
		const verified =
			context && user.email && verifiedEmails.get(context) === user.email.toLowerCase();
		return Promise.resolve(
			verified ? { data: { ...user, orgRole: 'owner', githubOrg: orgName } } : undefined
		);
	};

	return {
		markVerifiedOwner(email: string) {
			verifiedEmails.set(getCurrentAuthEndpointContext(), email.toLowerCase());
		},
		databaseHooks: {
			user: { create: { before }, update: { before } }
		} satisfies BetterAuthOptions['databaseHooks']
	};
}
