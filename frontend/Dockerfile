FROM node:20-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

ARG VITE_API_BASE_URL
ARG VITE_APP_ENV=production
ARG VITE_PHASE_LABEL="Phase 10 Release"
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_ANON_KEY
ARG VITE_DEMO_EMAIL=""
ARG VITE_DEMO_PASSWORD=""
ARG VITE_MAP_STYLE_URL=""
ARG VITE_MAP_BASEMAP_NAME=""
ARG VITE_MAP_BASEMAP_ATTRIBUTION=""

RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1
