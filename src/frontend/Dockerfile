FROM node:24-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Not a server: a one-shot container that copies the build into the volume Caddy serves.
FROM alpine:3.23
COPY --from=build /app/dist /dist
COPY --chmod=755 publish.sh /usr/local/bin/publish
CMD ["publish"]
