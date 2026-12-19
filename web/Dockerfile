# The customer frontend, built once and run as a plain Node process.
#
# Three stages: install dependencies, build, run. `output: "standalone"` in
# next.config.ts makes the build emit a server with only the modules it
# imports, so the final image carries no compiler, no source and no
# devDependencies -- the smallest surface that can serve the pages.
#
# NEXT_PUBLIC_SITE_URL is a build argument, not a runtime variable: Next
# bakes NEXT_PUBLIC_* values into the bundle when it builds, and the
# canonical URLs, the social card and the sitemap are all written from it.
# Build with the public origin, or every absolute URL will say localhost.

FROM node:22-alpine AS deps
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM node:22-alpine AS build
WORKDIR /build
ARG NEXT_PUBLIC_SITE_URL=http://localhost:3000
ARG NEXT_PUBLIC_CONTACT_EMAIL=contact@marketgrind.pk
ARG NEXT_PUBLIC_HOST_REGION=
ARG NEXT_PUBLIC_EMAIL_PROVIDER_REGION=
ENV NEXT_PUBLIC_SITE_URL=$NEXT_PUBLIC_SITE_URL \
    NEXT_PUBLIC_CONTACT_EMAIL=$NEXT_PUBLIC_CONTACT_EMAIL \
    NEXT_PUBLIC_HOST_REGION=$NEXT_PUBLIC_HOST_REGION \
    NEXT_PUBLIC_EMAIL_PROVIDER_REGION=$NEXT_PUBLIC_EMAIL_PROVIDER_REGION \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /build/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS runtime
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000
WORKDIR /srv/web
# The same non-root rule as the Python image.
RUN addgroup -S web && adduser -S -G web web
COPY --from=build --chown=web:web /build/.next/standalone ./
COPY --from=build --chown=web:web /build/.next/static ./.next/static
COPY --from=build --chown=web:web /build/public ./public
USER web
EXPOSE 3000
# BACKEND_ORIGIN is read at runtime by next.config.ts for the /api rewrite;
# docker-compose sets it to the app service.
CMD ["node", "server.js"]
