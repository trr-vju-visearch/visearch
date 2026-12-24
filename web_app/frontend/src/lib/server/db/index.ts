import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync, type SQLInputValue } from 'node:sqlite';
import { drizzle } from 'drizzle-orm/sqlite-proxy';
import { DATABASE_URL } from '$app/env/private';
import * as schema from './schema.js';

if (!DATABASE_URL) throw new Error('DATABASE_URL is not set');

const resolvedDbPath = path.resolve(DATABASE_URL);
fs.mkdirSync(path.dirname(resolvedDbPath), { recursive: true });

export const sqliteClient = new DatabaseSync(resolvedDbPath);

// Configure WAL concurrency and ensure BetterAuth tables exist on initial boot
sqliteClient.exec(`
	PRAGMA journal_mode = WAL;
	PRAGMA busy_timeout = 5000;
	PRAGMA foreign_keys = ON;

	CREATE TABLE IF NOT EXISTS "user" (
		"id" TEXT PRIMARY KEY NOT NULL,
		"name" TEXT NOT NULL,
		"email" TEXT NOT NULL UNIQUE,
		"email_verified" INTEGER NOT NULL DEFAULT 0,
		"image" TEXT,
		"org_role" TEXT,
		"github_org" TEXT,
		"created_at" INTEGER NOT NULL,
		"updated_at" INTEGER NOT NULL
	);

	CREATE TABLE IF NOT EXISTS "session" (
		"id" TEXT PRIMARY KEY NOT NULL,
		"expires_at" INTEGER NOT NULL,
		"token" TEXT NOT NULL UNIQUE,
		"created_at" INTEGER NOT NULL,
		"updated_at" INTEGER NOT NULL,
		"ip_address" TEXT,
		"user_agent" TEXT,
		"user_id" TEXT NOT NULL REFERENCES "user"("id") ON DELETE CASCADE
	);

	CREATE INDEX IF NOT EXISTS "idx_session_token" ON "session"("token");
	CREATE INDEX IF NOT EXISTS "idx_session_user_id" ON "session"("user_id");

	CREATE TABLE IF NOT EXISTS "account" (
		"id" TEXT PRIMARY KEY NOT NULL,
		"account_id" TEXT NOT NULL,
		"provider_id" TEXT NOT NULL,
		"user_id" TEXT NOT NULL REFERENCES "user"("id") ON DELETE CASCADE,
		"access_token" TEXT,
		"refresh_token" TEXT,
		"id_token" TEXT,
		"access_token_expires_at" INTEGER,
		"refresh_token_expires_at" INTEGER,
		"scope" TEXT,
		"password" TEXT,
		"created_at" INTEGER NOT NULL,
		"updated_at" INTEGER NOT NULL
	);

	CREATE TABLE IF NOT EXISTS "verification" (
		"id" TEXT PRIMARY KEY NOT NULL,
		"identifier" TEXT NOT NULL,
		"value" TEXT NOT NULL,
		"expires_at" INTEGER NOT NULL,
		"created_at" INTEGER,
		"updated_at" INTEGER
	);
`);

export const db = drizzle(
	async (sql, params, method) => {
		const stmt = sqliteClient.prepare(sql);
		const bound = (params ?? []).map((p) => {
			if (typeof p === 'boolean') return p ? 1 : 0;
			if (p instanceof Date) return p.getTime();
			return (p ?? null) as SQLInputValue;
		});
		if (method === 'run') {
			stmt.run(...bound);
			return { rows: [] };
		}
		stmt.setReturnArrays(true);
		if (method === 'get') {
			const row = stmt.get(...bound);
			return { rows: row as unknown as unknown[] };
		}
		const rows = stmt.all(...bound);
		return { rows: rows as unknown as unknown[] };
	},
	{ schema }
);
