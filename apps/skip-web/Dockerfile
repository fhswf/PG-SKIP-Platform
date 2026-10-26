FROM node:22.18-slim AS deps

WORKDIR /app
COPY ./package*.json ./
RUN npm ci

# Dev-Stage fuer skaffold dev (Vite-Dev-Server mit File-Sync).
FROM deps AS dev
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM deps AS build
COPY . .
RUN npm run build && npm prune --omit=dev

# Production: adapter-node. Konfiguration zur Laufzeit ueber Umgebungsvariablen
# (API_URL, OIDC_*, ORIGIN, ...), siehe deploy/infrastructure/skip-web.
FROM node:22.18-slim
ENV NODE_ENV=production
WORKDIR /app
COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/build ./build
USER node
EXPOSE 3000
CMD ["node", "build"]
