<script lang="ts">
	import type { PageData, ActionData } from './$types';
	import { Button } from '$lib/components/ui/button/index.js';
	import { Badge } from '$lib/components/ui/badge/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Table from '$lib/components/ui/table/index.js';
	import { enhance } from '$app/forms';
	import { invalidateAll } from '$app/navigation';
	import UsersIcon from '@lucide/svelte/icons/users';
	import Trash2Icon from '@lucide/svelte/icons/trash-2';
	import UserPlusIcon from '@lucide/svelte/icons/user-plus';
	import XIcon from '@lucide/svelte/icons/x';
	import ExternalLinkIcon from '@lucide/svelte/icons/external-link';

	let { data, form }: { data: PageData; form: ActionData } = $props();

	const statusVariant: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
		Running: 'default',
		Deploying: 'secondary',
		Failed: 'destructive'
	};

	let selectedSharingApp = $state<{ template: string; namespace: string; name: string } | null>(null);
	let newMemberUsername = $state('');
</script>

<div class="container mx-auto px-4 py-8">
	<div class="mb-8 flex items-center justify-between">
		<div>
			<h1 class="text-2xl font-semibold tracking-tight">Deployments</h1>
			<p class="text-muted-foreground mt-1 text-sm">
				Deine laufenden und mit dir geteilten Anwendungen
			</p>
		</div>
		<Button href="/templates">+ Neues Deployment</Button>
	</div>


	{#if form?.error}
		<div class="bg-destructive/10 text-destructive mb-6 rounded-md px-4 py-3 text-sm">
			{form.error}
		</div>
	{/if}

	{#if data.deployments.length === 0}
		<Card.Root>
			<Card.Content class="flex flex-col items-center justify-center py-16 text-center">
				<p class="text-muted-foreground text-sm">Noch keine Deployments vorhanden.</p>
				<Button href="/templates" class="mt-4" variant="outline">Template bereitstellen</Button>
			</Card.Content>
		</Card.Root>
	{:else}
		<Card.Root>
			<Table.Root>
				<Table.Header>
					<Table.Row>
						<Table.Head>Template</Table.Head>
						<Table.Head>Name</Table.Head>
						<Table.Head>Namespace</Table.Head>
						<Table.Head>Rolle</Table.Head>
						<Table.Head>Status</Table.Head>
						<Table.Head>Meldung</Table.Head>
						<Table.Head class="text-end">Aktionen</Table.Head>
					</Table.Row>
				</Table.Header>
				<Table.Body>
					{#each data.deployments as dep (`${dep.template}/${dep.namespace}/${dep.name}`)}
						<Table.Row>
							<Table.Cell class="font-medium">{dep.template}</Table.Cell>
							<Table.Cell class="font-mono text-sm">
								{dep.name}
								{#if dep.components?.length > 1}
									<div class="text-muted-foreground mt-1 flex flex-wrap gap-1 font-sans text-xs">
										{#each dep.components as c (c.instance)}
											<Badge variant={statusVariant[c.phase] ?? 'outline'} class="font-normal">{c.name}</Badge>
										{/each}
									</div>
								{/if}
							</Table.Cell>
							<Table.Cell class="font-mono text-sm">{dep.namespace}</Table.Cell>
							<Table.Cell>
								{#if dep.isOwner}
									<Badge variant="default">Owner</Badge>
								{:else}
									<Badge variant="outline">Mitglied</Badge>
								{/if}
							</Table.Cell>
							<Table.Cell>
								<Badge variant={statusVariant[dep.phase] ?? 'outline'}>
									{dep.phase}
								</Badge>
							</Table.Cell>
							<Table.Cell class="text-muted-foreground text-sm">
								{dep.message ?? '-'}
							</Table.Cell>
							<Table.Cell class="text-end">
								<div class="flex items-center justify-end gap-2">
									{#if dep.url}
										<Button
											variant={dep.phase === 'Running' ? 'default' : 'outline'}
											size="sm"
											href={dep.url}
											target="_blank"
											rel="noopener"
											title={dep.url}
										>
											<ExternalLinkIcon class="mr-1 size-4" />
											Öffnen
										</Button>
									{/if}
									{#if dep.isOwner}
										<Button
											variant="outline"
											size="sm"
											class="gap-1.5 text-xs"
											onclick={() => {
												selectedSharingApp = {
													template: dep.template,
													namespace: dep.namespace,
													name: dep.name
												};
												newMemberUsername = '';
											}}
										>
											<UsersIcon class="size-3.5" />
											Teilen
										</Button>

										<form
											method="POST"
											action="?/delete"
											use:enhance={() => {
												return async ({ update }) => {
													await update();
													await invalidateAll();
												};
											}}
										>
											<input type="hidden" name="template" value={dep.template} />
											<input type="hidden" name="namespace" value={dep.namespace} />
											<input type="hidden" name="name" value={dep.name} />
											<Button
												type="submit"
												variant="ghost"
												size="sm"
												class="text-destructive hover:text-destructive text-xs"
											>
												<Trash2Icon class="size-3.5" />
											</Button>
										</form>
									{/if}
								</div>
							</Table.Cell>
						</Table.Row>
					{/each}
				</Table.Body>
			</Table.Root>
		</Card.Root>
	{/if}

	{#if selectedSharingApp}
		<div class="fixed inset-0 z-50 flex items-center justify-center bg-background/80 backdrop-blur-sm p-4">
			<Card.Root class="w-full max-w-md shadow-2xl border-border">
				<Card.Header class="flex flex-row items-center justify-between pb-3">
					<div>
						<Card.Title class="text-lg">App freigeben</Card.Title>
						<Card.Description class="text-xs font-mono">
							{selectedSharingApp.namespace} / {selectedSharingApp.name}
						</Card.Description>
					</div>
					<Button
						variant="ghost"
						size="icon"
						class="size-8"
						onclick={() => (selectedSharingApp = null)}
					>
						<XIcon class="size-4" />
					</Button>
				</Card.Header>

				<Card.Content class="space-y-4">
					{#snippet roleBadge(role: string | undefined)}
						{#if role === 'developer'}
							<Badge class="bg-amber-500/10 text-amber-500 border-amber-500/20 text-xs font-mono">Entwickler</Badge>
						{:else if role === 'user'}
							<Badge class="bg-blue-500/10 text-blue-500 border-blue-500/20 text-xs font-mono">Nutzer</Badge>
						{:else}
							<Badge variant="outline" class="text-xs font-mono">{role || 'Beobachter'}</Badge>
						{/if}
					{/snippet}

					<!-- Aktuelle Mitgliederliste -->
					{@const appInfo = data.membersByApp ? data.membersByApp[`${selectedSharingApp.namespace}/${selectedSharingApp.name}`] : null}
					{@const availableRoles = appInfo?.roles?.length ? appInfo.roles : ['developer', 'user', 'viewer']}
					
					{#if appInfo && appInfo.members && appInfo.members.length > 0}
						<div class="space-y-2">
							<div class="text-xs font-medium text-muted-foreground">Aktuelle Mitglieder</div>
							<div class="divide-y divide-border/40 rounded-md border border-border/50 bg-background max-h-48 overflow-y-auto">
								{#each appInfo.members as member (member.username)}
									<div class="flex items-center justify-between p-2 text-xs">
										<div class="flex flex-col">
											<span class="font-medium">{member.name || member.username}</span>
											<span class="text-muted-foreground text-[11px]">{member.email || member.username}</span>
										</div>
										<div class="flex items-center gap-2">
											{@render roleBadge(member.role)}
											<form
												method="POST"
												action="?/removeMember"
												use:enhance={() => {
													return async ({ update }) => {
														await update();
														await invalidateAll();
													};
												}}
											>
												<input type="hidden" name="template" value={selectedSharingApp.template} />
												<input type="hidden" name="namespace" value={selectedSharingApp.namespace} />
												<input type="hidden" name="name" value={selectedSharingApp.name} />
												<input type="hidden" name="username" value={member.username} />
												<Button
													type="submit"
													variant="ghost"
													size="icon"
													class="size-6 text-muted-foreground hover:text-destructive"
													title="Mitglied entfernen"
												>
													<Trash2Icon class="size-3" />
												</Button>
											</form>
										</div>
									</div>
								{/each}
							</div>
						</div>
					{/if}

					<!-- Neues Mitglied hinzufügen -->
					<div class="space-y-2 pt-2 border-t border-border/40">
						<div class="text-xs font-medium text-muted-foreground">Neues Mitglied hinzufügen / Rolle anpassen</div>
						<form
							method="POST"
							action="?/addMember"
							class="flex flex-col gap-2"
							use:enhance={() => {
								return async ({ update }) => {
									await update();
									newMemberUsername = '';
									await invalidateAll();
								};
							}}
						>
							<input type="hidden" name="template" value={selectedSharingApp.template} />
							<input type="hidden" name="namespace" value={selectedSharingApp.namespace} />
							<input type="hidden" name="name" value={selectedSharingApp.name} />

							<div class="flex gap-2">
								{#if data.availableUsers && data.availableUsers.length > 0}
									<select
										name="username"
										bind:value={newMemberUsername}
										class="border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex h-9 flex-1 rounded-md border px-3 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
										required
									>
										<option value="" disabled selected>Benutzer auswählen...</option>
										{#each data.availableUsers as u (u.username)}
											<option value={u.username}>{u.name || u.username} ({u.email || u.username})</option>
										{/each}
									</select>
								{:else}
									<input
										type="text"
										name="username"
										placeholder="Benutzername (z. B. max.mustermann)"
										bind:value={newMemberUsername}
										class="border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex h-9 flex-1 rounded-md border px-3 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
										required
									/>
								{/if}

								<select
									name="role"
									class="border-input bg-background ring-offset-background placeholder:text-muted-foreground focus:ring-ring flex h-9 w-32 rounded-md border px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-offset-2"
								>
									{#each availableRoles as r}
										<option value={r} selected={r === (appInfo?.defaultRole || 'viewer')}>{r}</option>
									{/each}
								</select>
							</div>

							<Button type="submit" size="sm" class="gap-1 self-end mt-1">
								<UserPlusIcon class="size-3.5" />
								Rolle zuweisen
							</Button>
						</form>
					</div>

					<div class="rounded-md border border-border/50 bg-muted/40 p-2.5 text-xs text-muted-foreground">
						💡 Zugewiesene Rollen werden in Authentik als Gruppen & Claims synchronisiert. Apps mit <code>identity</code>-Capability erhalten die Rolle direkt im OIDC-Token.
					</div>
				</Card.Content>

				<Card.Footer class="border-t border-border/50 flex justify-end py-3">
					<Button variant="outline" size="sm" onclick={() => (selectedSharingApp = null)}>
						Fertig
					</Button>
				</Card.Footer>
			</Card.Root>
		</div>
	{/if}
</div>
