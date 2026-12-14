# Elucis AI web app: built with the locked dependencies, served by nginx, which also forwards
# /api to the API container (same origin, so session cookies and CSRF work as in development).
FROM node:22.23.5-bookworm-slim AS build
RUN npm install --global pnpm@12.16.1
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM nginx:1.31.2-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
