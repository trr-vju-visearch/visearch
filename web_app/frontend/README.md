# sv

Everything you need to build a Svelte project, powered by [`sv`](https://github.com/sveltejs/cli).

## Creating a project

If you're seeing this, you've probably already done this step. Congrats!

```sh
# create a new project
npx sv create my-app
```

To recreate this project with the same configuration:

```sh
# recreate this project
npx sv@1.11.0 create --template minimal --types ts --add tailwindcss="plugins:none" ai-tools="ide:gemini,vscode+tools:mcp,svelte-code-writer,svelte-core-bestpractices,svelte-file-editor+mcpSetup:local+agentsMd:yes+optInSkills:none" sveltekit-adapter="adapter:node" prettier eslint better-auth="demo:github" drizzle="database:sqlite+sqlite:node-sqlite" --install npm visearch-frontend
```

## Adding features

Add features to your project with `sv add`:

```sh
npx sv add
```

For example, to add Tailwind CSS:

```sh
npx sv add tailwindcss
```

## Developing

Once you've created a project and installed dependencies with `npm install` (or `pnpm install` or `yarn`), start a development server:

```sh
npm run dev

# or start the server and open the app in a new browser tab
npm run dev -- --open
```

## Building

To create a production version of your app:

```sh
npm run build
```

You can preview the production build with `npm run preview`.

For local production (Node.js 24+), run `npm run build` and then `npm start`.
This loads `.env` and starts `server.mjs`, the same entry point used by Docker.
Use this entry point for Cloudflare Tunnel as well; it resolves the socket or
forwarded client IP into `x-visearch-client-ip` before invoking SvelteKit.
Better Auth reads that single resolved address without filtering local clients
out as trusted proxy hops.

Point `cloudflared tunnel --url http://localhost:3000` at the running frontend.
The server accepts Cloudflare forwarding headers from loopback/private network
peers, so keep access to the origin restricted to trusted local/network clients
and the tunnel connector. Set `ALLOWED_HOSTS` to include your tunnel hostname and
configure the GitHub OAuth callback URL for the hostname used to sign in.

Run `npm run test:request-ip` to check production IP resolution for local and
Cloudflare requests.
