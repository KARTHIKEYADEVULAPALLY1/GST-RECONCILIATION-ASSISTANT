# ── Build stage ─────────────────────────────────────────────
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Same-origin API calls (nginx proxies /api to the backend), so VITE_API_URL stays empty.
ARG VITE_API_URL=""
ARG VITE_ALLOW_SAME_ORIGIN_API="true"
ENV VITE_API_URL=${VITE_API_URL}
ENV VITE_ALLOW_SAME_ORIGIN_API=${VITE_ALLOW_SAME_ORIGIN_API}
RUN npm run build

# ── Runtime stage ───────────────────────────────────────────
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD wget -qO- http://127.0.0.1/healthz >/dev/null || exit 1
