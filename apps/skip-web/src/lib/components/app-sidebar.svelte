<script lang="ts" module>
	import LifeBuoyIcon from '@lucide/svelte/icons/life-buoy';
	import SendIcon from '@lucide/svelte/icons/send';
	import LayoutGridIcon from '@lucide/svelte/icons/layout-grid';
	import ServerIcon from '@lucide/svelte/icons/server';
	import LockIcon from '@lucide/svelte/icons/lock';

	const data = {
		user: {
			name: 'Max Mustermann',
			email: 'max@mustermann.de',
			avatar: '/avatars/shadcn.jpg'
		},
		navPlatform: [
			{
				title: 'Templates',
				url: '/templates',
				icon: LayoutGridIcon,
				isActive: true
			}
		],
		navCluster: [
			{
				title: 'Nodes',
				url: '#',
				icon: ServerIcon,
				isActive: false
			},
			{
				title: 'Secrets',
				url: '#',
				icon: LockIcon,
				isActive: false
			}
		],
		navSecondary: [
			{
				title: 'Support',
				url: '#',
				icon: LifeBuoyIcon
			},
			{
				title: 'Feedback',
				url: '#',
				icon: SendIcon
			}
		]
	};
</script>

<script lang="ts">
	import Nav from './nav.svelte';
	import NavSecondary from './nav-secondary.svelte';
	import NavUser from './nav-user.svelte';
	import * as Sidebar from '$lib/components/ui/sidebar/index.js';
	import CommandIcon from '@lucide/svelte/icons/command';
	import type { ComponentProps } from 'svelte';

	let { ref = $bindable(null), ...restProps }: ComponentProps<typeof Sidebar.Root> = $props();
</script>

<Sidebar.Root bind:ref variant="inset" {...restProps}>
	<Sidebar.Header>
		<Sidebar.Menu>
			<Sidebar.MenuItem>
				<Sidebar.MenuButton size="lg">
					{#snippet child({ props })}
						<a href="##" {...props}>
							<div
								class="flex aspect-square size-8 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground"
							>
								<CommandIcon class="size-4" />
							</div>
							<div class="grid flex-1 text-start text-sm leading-tight">
								<span class="truncate font-medium">Skip GmbH</span>
								<span class="truncate text-xs">Enterprise</span>
							</div>
						</a>
					{/snippet}
				</Sidebar.MenuButton>
			</Sidebar.MenuItem>
		</Sidebar.Menu>
	</Sidebar.Header>
	<Sidebar.Content>
		<Nav title="Plattform" items={data.navPlatform} />
		<Nav title="Cluster" items={data.navCluster} />
		<NavSecondary items={data.navSecondary} class="mt-auto" />
	</Sidebar.Content>
	<Sidebar.Footer>
		<NavUser user={data.user} />
	</Sidebar.Footer>
</Sidebar.Root>
