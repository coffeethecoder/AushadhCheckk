# Multi-stage: build with Node, serve static assets with nginx.
# Both bases pinned by digest (CLAUDE.md §3.10).
FROM node:22-alpine@sha256:c610fcdfb1d5b4740dd70c284ed3cb16bb857e0f7166196e36a5501df7a3aa32 AS build

WORKDIR /build

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# VITE_ vars are compiled into the bundle and are PUBLIC (CLAUDE.md §3.8).
# Pass only the API base URL and public config here — never a secret.
ARG VITE_API_BASE_URL
ARG VITE_APP_ENV=production
ARG VITE_USE_MOCKS=false
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
  VITE_APP_ENV=$VITE_APP_ENV \
  VITE_USE_MOCKS=$VITE_USE_MOCKS
RUN npm run build

FROM nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de AS serve

COPY --from=build /build/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
