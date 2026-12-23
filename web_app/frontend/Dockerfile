FROM node:24-bookworm-slim AS builder

WORKDIR /app

COPY package.json package-lock.json .npmrc* ./
RUN npm ci

COPY . .

# Build-time placeholders so svelte-kit sync & vite build succeed without runtime secrets
ENV DATABASE_URL=/tmp/visearch-build.db \
    ORIGIN=http://localhost:3000 \
    FASTAPI_URL=http://backend:8000 \
    BETTER_AUTH_SECRET=build-only-placeholder-secret-32-chars \
    GITHUB_CLIENT_ID=build-placeholder-id \
    GITHUB_CLIENT_SECRET=build-placeholder-secret \
    GITHUB_ORG_NAME=trr-vju-visearch

RUN npm run build

FROM node:24-bookworm-slim AS runner

WORKDIR /app

ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=3000 \
    PROTOCOL_HEADER=x-forwarded-proto \
    HOST_HEADER=x-forwarded-host \
    ADDRESS_HEADER=x-visearch-client-ip \
    BODY_SIZE_LIMIT=32M

COPY package.json package-lock.json .npmrc* ./
RUN npm ci --omit=dev && npm cache clean --force && mkdir -p /app/data

COPY --from=builder /app/build ./build
COPY --from=builder /app/server.mjs ./server.mjs

EXPOSE 3000

CMD ["node", "server.mjs"]
