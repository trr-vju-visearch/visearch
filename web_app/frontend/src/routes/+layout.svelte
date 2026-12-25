<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import './layout.css';
	import favicon from '#lib/assets/favicon.svg';
	import type { LayoutProps } from './$types';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { themeState } from '#lib/theme/theme.svelte.js';
	import { Button } from '#lib/components/ui/button';
	import { Badge } from '#lib/components/ui/badge';
	import * as ToggleGroup from '#lib/components/ui/toggle-group';
	import { Toaster } from '#lib/components/ui/sonner';
	import { cn } from '#lib/utils';
	import SearchIcon from '@lucide/svelte/icons/search';
	import GitBranchIcon from '@lucide/svelte/icons/git-branch';
	import LayoutDashboardIcon from '@lucide/svelte/icons/layout-dashboard';
	import LogOutIcon from '@lucide/svelte/icons/log-out';
	import LogInIcon from '@lucide/svelte/icons/log-in';
	import SunIcon from '@lucide/svelte/icons/sun';
	import MoonIcon from '@lucide/svelte/icons/moon';
	import MenuIcon from '@lucide/svelte/icons/menu';
	import XIcon from '@lucide/svelte/icons/x';

	let { data, children }: LayoutProps = $props();

	// Hydrate synchronously for SSR and initial client render
	// svelte-ignore state_referenced_locally
	localeState.hydrateFromServer(data.initialLocale);
	// svelte-ignore state_referenced_locally
	themeState.hydrateFromServer(data.initialTheme);

	let pathname = $derived(page.url.pathname);
	let t = $derived(localeState.t);
	let mobileMenuOpen = $state(false);

	// Close mobile navigation drawer whenever the active route changes
	$effect(() => {
		void pathname;
		mobileMenuOpen = false;
	});

	onMount(() => {
		localeState.init();
		themeState.init();
	});
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
</svelte:head>

<div class="flex min-h-dvh flex-col bg-background text-foreground">
	<header class="sticky top-0 z-30 border-b bg-background/95 backdrop-blur-xs">
		<div class="mx-auto flex h-14 max-w-7xl items-center justify-between gap-2 px-3.5 sm:gap-3 sm:px-6">
			<div class="flex min-w-0 items-center gap-5">
				<a href="/" class="flex shrink-0 items-center gap-2 text-sm font-semibold tracking-tight sm:gap-2.5">
					<span
						class="flex size-7 items-center justify-center rounded-md border bg-foreground text-xs font-semibold text-background"
					>
						Vi
					</span>
					<span>ViSearch</span>
				</a>

				<nav class="hidden items-center gap-1 md:flex" aria-label={t.nav.mainAria}>
					<a
						href="/"
						class={cn(
							'inline-flex h-8 items-center gap-2 rounded-md px-3 text-sm transition-colors',
							pathname === '/'
								? 'bg-secondary font-medium text-foreground'
								: 'text-muted-foreground hover:text-foreground'
						)}
					>
						<SearchIcon class="size-4" />
						<span>{t.nav.search}</span>
					</a>
					<a
						href="/query-tree"
						class={cn(
							'inline-flex h-8 items-center gap-2 rounded-md px-3 text-sm transition-colors',
							pathname.startsWith('/query-tree')
								? 'bg-secondary font-medium text-foreground'
								: 'text-muted-foreground hover:text-foreground'
						)}
					>
						<GitBranchIcon class="size-4" />
						<span>{t.nav.queryTree}</span>
					</a>
					{#if data.isOwner}
						<a
							href="/admin"
							class={cn(
								'inline-flex h-8 items-center gap-2 rounded-md px-3 text-sm transition-colors',
								pathname.startsWith('/admin')
									? 'bg-secondary font-medium text-foreground'
									: 'text-muted-foreground hover:text-foreground'
							)}
						>
							<LayoutDashboardIcon class="size-4" />
							<span>{t.nav.admin}</span>
						</a>
					{/if}
				</nav>
			</div>

			<div class="flex shrink-0 items-center gap-1.5 sm:gap-2">
				<!-- Display Language Switcher (EN / VI) -->
				<ToggleGroup.Root
					type="single"
					value={localeState.current}
					onValueChange={(val) => {
						if (val === 'en' || val === 'vi') {
							localeState.set(val);
						}
					}}
					variant="outline"
					size="sm"
					aria-label={t.nav.languageLabel}
				>
					<ToggleGroup.Item value="en" class="px-2 font-mono text-xs">EN</ToggleGroup.Item>
					<ToggleGroup.Item value="vi" class="px-2 font-mono text-xs">VI</ToggleGroup.Item>
				</ToggleGroup.Root>

				<!-- Light / Dark Theme Toggle -->
				<Button
					type="button"
					variant="outline"
					size="icon-sm"
					onclick={() => themeState.toggle()}
					aria-label={themeState.isDark ? t.nav.switchToLight : t.nav.switchToDark}
					title={themeState.isDark ? t.nav.switchToLight : t.nav.switchToDark}
				>
					{#if themeState.isDark}
						<SunIcon />
					{:else}
						<MoonIcon />
					{/if}
				</Button>

				<!-- Desktop Auth Controls -->
				<div class="hidden items-center gap-2 md:flex">
					{#if data.isOwner && data.user}
						<Badge variant="secondary" class="max-w-44 truncate">
							{data.user.name || data.user.email}
						</Badge>
						<form method="POST" action="/login?/signOut">
							<Button type="submit" variant="outline" size="sm">
								<LogOutIcon data-icon="inline-start" />
								<span>{t.nav.signOut}</span>
							</Button>
						</form>
					{:else}
						<Button variant="ghost" size="sm" href="/login">
							<LogInIcon data-icon="inline-start" />
							<span>{t.nav.adminSignIn}</span>
						</Button>
					{/if}
				</div>

				<!-- Mobile Hamburger Toggle (< md) -->
				<Button
					type="button"
					variant="outline"
					size="icon-sm"
					class="md:hidden"
					onclick={() => {
						mobileMenuOpen = !mobileMenuOpen;
					}}
					aria-expanded={mobileMenuOpen}
					aria-controls="mobile-nav-panel"
					aria-label={mobileMenuOpen ? t.nav.closeMenu : t.nav.openMenu}
					title={mobileMenuOpen ? t.nav.closeMenu : t.nav.openMenu}
				>
					{#if mobileMenuOpen}
						<XIcon />
					{:else}
						<MenuIcon />
					{/if}
				</Button>
			</div>
		</div>

		<!-- Collapsible Mobile Navigation Drawer (< md) -->
		{#if mobileMenuOpen}
			<div id="mobile-nav-panel" class="border-t bg-background px-3.5 py-3 shadow-xs md:hidden">
				<nav class="flex flex-col gap-1" aria-label={t.nav.mobileMenuAria}>
					<a
						href="/"
						onclick={() => {
							mobileMenuOpen = false;
						}}
						class={cn(
							'flex min-h-11 items-center gap-2.5 rounded-md px-3 text-sm transition-colors',
							pathname === '/'
								? 'bg-secondary font-medium text-foreground'
								: 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'
						)}
					>
						<SearchIcon class="size-4 shrink-0" />
						<span>{t.nav.search}</span>
					</a>
					<a
						href="/query-tree"
						onclick={() => {
							mobileMenuOpen = false;
						}}
						class={cn(
							'flex min-h-11 items-center gap-2.5 rounded-md px-3 text-sm transition-colors',
							pathname.startsWith('/query-tree')
								? 'bg-secondary font-medium text-foreground'
								: 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'
						)}
					>
						<GitBranchIcon class="size-4 shrink-0" />
						<span>{t.nav.queryTree}</span>
					</a>
					{#if data.isOwner}
						<a
							href="/admin"
							onclick={() => {
								mobileMenuOpen = false;
							}}
							class={cn(
								'flex min-h-11 items-center gap-2.5 rounded-md px-3 text-sm transition-colors',
								pathname.startsWith('/admin')
									? 'bg-secondary font-medium text-foreground'
									: 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'
							)}
						>
							<LayoutDashboardIcon class="size-4 shrink-0" />
							<span>{t.nav.admin}</span>
						</a>
					{/if}
				</nav>

				<div class="mt-3 flex flex-col gap-2.5 border-t pt-3">
					{#if data.isOwner && data.user}
						<div class="flex items-center justify-between gap-2 px-1">
							<Badge variant="secondary" class="max-w-full truncate">
								{data.user.name || data.user.email}
							</Badge>
						</div>
						<form method="POST" action="/login?/signOut" class="w-full">
							<Button type="submit" variant="outline" class="min-h-10 w-full justify-center">
								<LogOutIcon data-icon="inline-start" />
								<span>{t.nav.signOut}</span>
							</Button>
						</form>
					{:else}
						<Button
							variant="outline"
							href="/login"
							onclick={() => {
								mobileMenuOpen = false;
							}}
							class="min-h-10 w-full justify-center"
						>
							<LogInIcon data-icon="inline-start" />
							<span>{t.nav.adminSignIn}</span>
						</Button>
					{/if}
				</div>
			</div>
		{/if}
	</header>

	<main class="flex-1">
		{@render children()}
	</main>
</div>

<Toaster theme={themeState.isDark ? 'dark' : 'light'} />
