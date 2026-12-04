# Stage 1: Build static Vite bundle
FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

ARG VITE_API_BASE_URL=http://127.0.0.1:8000
ARG VITE_DEFAULT_OWNER=nidhichougule
ARG VITE_DEFAULT_REPO=PipelineSage-demo
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_DEFAULT_OWNER=$VITE_DEFAULT_OWNER \
    VITE_DEFAULT_REPO=$VITE_DEFAULT_REPO

COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

# Stage 2: Serve static bundle with unprivileged Nginx
FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/"]
