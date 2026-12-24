import type { Session, User } from 'better-auth';

export interface ViSearchUser extends User {
	orgRole?: string | null;
	githubOrg?: string | null;
}

declare global {
	namespace App {
		interface Locals {
			user?: ViSearchUser;
			session?: Session;
		}
	}
}

export {};
