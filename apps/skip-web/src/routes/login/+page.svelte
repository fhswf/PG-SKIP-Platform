<script lang="ts">
	import ArrowRightIcon from '@lucide/svelte/icons/arrow-right';
	import CpuIcon from '@lucide/svelte/icons/cpu';
	import LayersIcon from '@lucide/svelte/icons/layers';
	import LockIcon from '@lucide/svelte/icons/lock';
	import ShieldCheckIcon from '@lucide/svelte/icons/shield-check';
	import SparklesIcon from '@lucide/svelte/icons/sparkles';

	import * as Card from '$lib/components/ui/card/index.js';
	import { Button } from '$lib/components/ui/button/index.js';

	let { data } = $props();

	const loginTarget = $derived(
		`/auth/login${data.redirectUrl ? `?redirect=${encodeURIComponent(data.redirectUrl)}` : ''}`
	);
</script>

<svelte:head>
	<title>Anmelden | SKIP Platform</title>
</svelte:head>

<div
	class="relative flex min-h-screen w-full items-center justify-center overflow-hidden bg-background px-4 py-12"
>
	<!-- Ambient Background Glow -->
	<div
		class="pointer-events-none absolute -top-40 left-1/2 -z-10 h-96 w-[700px] -translate-x-1/2 rounded-full bg-primary/10 blur-[120px]"
	></div>
	<div
		class="pointer-events-none absolute right-1/4 -bottom-40 -z-10 h-80 w-[500px] rounded-full bg-accent/15 blur-[100px]"
	></div>

	<div class="grid w-full max-w-4xl grid-cols-1 items-center gap-8 md:grid-cols-12">
		<!-- Left / Branding Column -->
		<div class="flex flex-col gap-6 text-start md:col-span-7">
			<div class="flex items-center gap-3">
				<div
					class="flex size-11 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-lg shadow-primary/25"
				>
					<LayersIcon class="size-6" />
				</div>
				<div>
					<h1 class="text-2xl font-bold tracking-tight">SKIP Platform</h1>
					<p class="text-xs font-medium tracking-wider text-muted-foreground uppercase">
						Fachhochschule Südwestfalen
					</p>
				</div>
			</div>

			<div class="space-y-2">
				<h2 class="text-3xl font-extrabold tracking-tight text-foreground sm:text-4xl">
					Self-Service AI Platform
				</h2>
				<p class="text-base leading-relaxed text-muted-foreground">
					Erstelle verschiedenste Applikationen in Sekundenschnelle und nutze diese direkt im Web.
				</p>
			</div>

			<!-- Feature Highlights -->
			<div class="grid grid-cols-1 gap-3 pt-2">
				<div
					class="flex items-start gap-3 rounded-lg border border-border/50 bg-card/40 p-3 backdrop-blur-sm"
				>
					<div class="rounded-md bg-primary/10 p-2 text-primary">
						<CpuIcon class="size-4" />
					</div>
					<div>
						<h3 class="text-sm font-semibold">1-Click Applikationsgenerierung</h3>
						<p class="text-xs text-muted-foreground">
							Entwickle und deploye deine eigenen Anwendungen mit nur wenigen Klicks direkt im
							Browser.
						</p>
					</div>
				</div>

				<div
					class="flex items-start gap-3 rounded-lg border border-border/50 bg-card/40 p-3 backdrop-blur-sm"
				>
					<div class="rounded-md bg-primary/10 p-2 text-primary">
						<ShieldCheckIcon class="size-4" />
					</div>
					<div>
						<h3 class="text-sm font-semibold">Sicheres Single Sign-On (SSO)</h3>
						<p class="text-xs text-muted-foreground">
							Nahtlose Integration mit Authentik und rollenbasiertem Zugriff (RBAC).
						</p>
					</div>
				</div>
			</div>
		</div>

		<!-- Right / Login Action Card -->
		<div class="w-full md:col-span-5">
			<Card.Root class="border-border/60 shadow-xl shadow-primary/5 backdrop-blur-md">
				<Card.Header class="space-y-1 pb-4">
					<div class="flex items-center gap-2 text-xs font-semibold text-primary">
						<LockIcon class="size-3.5" />
						<span>Authentifizierung</span>
					</div>
					<Card.Title class="text-2xl font-bold">Anmelden</Card.Title>
					<Card.Description class="text-xs text-muted-foreground">
						Melde dich mit deinem FH-Account an, um auf deine Projekte zuzugreifen.
					</Card.Description>
				</Card.Header>

				<Card.Content class="space-y-4 pt-2">
					<Button
						href={loginTarget}
						size="lg"
						class="w-full gap-2 font-medium shadow-md shadow-primary/20 transition-all hover:shadow-lg hover:shadow-primary/30"
					>
						<SparklesIcon class="size-4" />
						<span>Mit Authentik anmelden</span>
						<ArrowRightIcon class="ms-auto size-4" />
					</Button>

					<div class="rounded-md bg-muted/50 p-3 text-start">
						<p class="text-[11px] leading-snug text-muted-foreground">
							🔒 Der Zugriff auf die SKIP-Plattform erfordert ein gültiges Authentik-Konto. Nach
							erfolgreichem Login wirst du automatisch weitergeleitet.
						</p>
					</div>
				</Card.Content>

				<Card.Footer
					class="border-t border-border/50 py-3 text-center text-[11px] text-muted-foreground"
				>
					<span class="w-full"
						>Identity Provider: <strong class="text-foreground">auth.localhost</strong></span
					>
				</Card.Footer>
			</Card.Root>
		</div>
	</div>
</div>
