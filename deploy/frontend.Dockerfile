FROM oven/bun:1 AS build
WORKDIR /app
COPY frontend/package.json ./frontend/package.json
WORKDIR /app/frontend
RUN bun install --no-save
COPY frontend/ ./
ARG VITE_API_URL=http://localhost:8000
ARG VITE_MOCK=0
ENV VITE_API_URL=$VITE_API_URL VITE_MOCK=$VITE_MOCK
RUN bun run build

FROM nginx:1.27-alpine
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/dist /usr/share/nginx/html
EXPOSE 80
