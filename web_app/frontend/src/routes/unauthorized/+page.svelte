<script lang="ts">
	import type { PageProps } from './$types';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { Button } from '#lib/components/ui/button';
	import * as Card from '#lib/components/ui/card';
	import * as Alert from '#lib/components/ui/alert';
	import ShieldAlertIcon from '@lucide/svelte/icons/shield-alert';
	import CircleAlertIcon from '@lucide/svelte/icons/circle-alert';
	import SearchIcon from '@lucide/svelte/icons/search';
	import LogInIcon from '@lucide/svelte/icons/log-in';

	let { data }: PageProps = $props();
	let t = $derived(localeState.t);
	let flowMessage = $derived(
		(t.unauthorized.flowErrors as Record<string, string>)[data.errorCode] ?? data.errorCode
	);
</script>

<svelte:head>
	<title>{t.unauthorized.pageTitle}</title>
</svelte:head>

<div class="mx-auto flex min-h-[calc(100dvh-3.5rem)] w-full max-w-lg flex-col justify-center px-3.5 py-6 sm:px-4 sm:py-12">
	<Card.Root>
		{#if data.isFlowError}
			<Card.Header class="flex flex-col gap-2">
				<Card.Title class="text-xl font-medium">{t.unauthorized.flowErrorHeading}</Card.Title>
				<Card.Description>{t.unauthorized.flowErrorSubtitle}</Card.Description>
			</Card.Header>
			<Card.Content class="flex flex-col gap-4">
				<Alert.Root variant="destructive">
					<CircleAlertIcon />
					<Alert.Title>{t.unauthorized.flowErrorAlertTitle}</Alert.Title>
					<Alert.Description class="flex flex-col gap-1.5">
						<span>{flowMessage}</span>
						<code class="font-mono text-xs">error={data.errorCode}</code>
					</Alert.Description>
				</Alert.Root>
			</Card.Content>
			<Card.Footer class="flex flex-col-reverse gap-2 border-t pt-4 sm:flex-row sm:justify-end">
				<Button variant="outline" href="/" class="w-full sm:w-auto">
					<SearchIcon data-icon="inline-start" />
					{t.unauthorized.returnBtn}
				</Button>
				<Button href="/login" class="w-full sm:w-auto">
					<LogInIcon data-icon="inline-start" />
					{t.unauthorized.retryBtn}
				</Button>
			</Card.Footer>
		{:else}
			<Card.Header class="flex flex-col gap-2">
				<Card.Title class="text-xl font-medium">{t.unauthorized.heading}</Card.Title>
				<Card.Description>{t.unauthorized.subtitle}</Card.Description>
			</Card.Header>
			<Card.Content class="flex flex-col gap-4">
				<Alert.Root>
					<ShieldAlertIcon />
					<Alert.Title>{t.unauthorized.alertTitle}</Alert.Title>
					<Alert.Description class="flex flex-col gap-1.5">
						{#if t.unauthorized.localizedNotice}
							<span>{t.unauthorized.localizedNotice}</span>
							<span class="text-xs text-muted-foreground">{t.unauthorized.canonicalNotice}</span>
						{:else}
							<span>{t.unauthorized.canonicalNotice}</span>
						{/if}
					</Alert.Description>
				</Alert.Root>
			</Card.Content>
			<Card.Footer class="flex flex-col border-t pt-4 sm:flex-row sm:justify-end">
				<Button href="/" class="w-full sm:w-auto">
					<SearchIcon data-icon="inline-start" />
					{t.unauthorized.returnBtn}
				</Button>
			</Card.Footer>
		{/if}
	</Card.Root>
</div>
