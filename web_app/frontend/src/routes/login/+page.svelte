<script lang="ts">
	import type { PageProps } from './$types';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { Button } from '#lib/components/ui/button';
	import * as Card from '#lib/components/ui/card';
	import * as Alert from '#lib/components/ui/alert';
	import { Badge } from '#lib/components/ui/badge';
	import { Spinner } from '#lib/components/ui/spinner';
	import ShieldCheckIcon from '@lucide/svelte/icons/shield-check';
	import ArrowLeftIcon from '@lucide/svelte/icons/arrow-left';
	import CircleAlertIcon from '@lucide/svelte/icons/circle-alert';

	let { data, form }: PageProps = $props();
	let submitting = $state(false);
	let t = $derived(localeState.t);
</script>

<svelte:head>
	<title>{t.login.pageTitle}</title>
</svelte:head>

<div class="mx-auto flex min-h-[calc(100dvh-3.5rem)] w-full max-w-md flex-col justify-center px-3.5 py-6 sm:px-4 sm:py-12">
	<Card.Root>
		<Card.Header class="flex flex-col gap-2">
			<div class="flex flex-wrap items-center justify-between gap-2">
				<Badge variant="outline">
					<ShieldCheckIcon data-icon="inline-start" />
					{t.login.ownerAccessBadge}
				</Badge>
				<span class="font-mono text-xs break-all text-muted-foreground">{data.githubOrg}</span>
			</div>
			<Card.Title class="text-xl font-medium">{t.login.heading}</Card.Title>
			<Card.Description>
				{t.login.descriptionPrefix}
				<code class="rounded bg-muted px-1 py-0.5 font-mono text-xs">{data.githubOrg}</code>
				{t.login.descriptionSuffix}
			</Card.Description>
		</Card.Header>

		<Card.Content class="flex flex-col gap-4">
			{#if form?.message}
				<Alert.Root variant="destructive">
					<CircleAlertIcon />
					<Alert.Title>{t.login.authFailedTitle}</Alert.Title>
					<Alert.Description>{form.message}</Alert.Description>
				</Alert.Root>
			{/if}

			<!-- Standard top-level form POST navigation preserves OAuth state cookie and follows 302 to github.com -->
			<form
				method="POST"
				action="?/signInGithub"
				onsubmit={() => {
					submitting = true;
				}}
			>
				<Button type="submit" class="w-full" disabled={submitting}>
					{#if submitting}
						<Spinner data-icon="inline-start" />
						{t.login.redirectingBtn}
					{:else}
						<svg
							data-icon="inline-start"
							viewBox="0 0 24 24"
							fill="currentColor"
							aria-hidden="true"
						>
							<path
								d="M12 .5C5.65.5.5 5.65.5 12c0 5.09 3.29 9.4 7.86 10.92.58.11.79-.25.79-.56 0-.28-.01-1.02-.02-2-3.2.7-3.88-1.54-3.88-1.54-.52-1.33-1.28-1.69-1.28-1.69-1.05-.71.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.54-2.55-.29-5.24-1.28-5.24-5.68 0-1.26.45-2.28 1.18-3.09-.12-.29-.51-1.46.11-3.04 0 0 .97-.31 3.17 1.18a11.02 11.02 0 0 1 5.78 0c2.2-1.49 3.16-1.18 3.16-1.18.63 1.58.24 2.75.12 3.04.74.81 1.18 1.83 1.18 3.09 0 4.41-2.69 5.39-5.26 5.67.41.36.78 1.06.78 2.14 0 1.55-.01 2.79-.01 3.17 0 .31.21.68.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z"
							/>
						</svg>
						{t.login.signInGithubBtn}
					{/if}
				</Button>
			</form>
		</Card.Content>

		<Card.Footer class="flex flex-col items-stretch gap-2.5 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
			<span class="text-xs text-muted-foreground">{t.login.publicNote}</span>
			<Button variant="ghost" size="sm" href="/" class="w-full justify-center sm:w-auto">
				<ArrowLeftIcon data-icon="inline-start" />
				{t.login.backToSearch}
			</Button>
		</Card.Footer>
	</Card.Root>
</div>
