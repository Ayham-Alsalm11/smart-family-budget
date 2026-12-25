# The web image, `web` in docker-compose.yml (docs/ARCHITECTURE.md §1, D4, and §10; step 10a).
# Stage 1 builds the static files with the pinned dependencies (npm ci); stage 2 serves them with nginx.
# VITE_API_URL is read at build time and ends up in the browser's code, so it must never hold a secret.
FROM node:26-slim AS build
WORKDIR /web
COPY package.json package-lock.json .npmrc ./
RUN npm ci
COPY . .
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
