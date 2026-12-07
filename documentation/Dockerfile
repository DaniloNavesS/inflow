# Contexto de build: raiz do repositório (o site lê ../docs).
FROM node:22.20.0-alpine AS build

WORKDIR /site/documentation
ENV DOCUSAURUS_BASE_URL=/
COPY documentation/package.json documentation/package-lock.json ./
RUN npm ci
COPY documentation/ ./
COPY docs/ /site/docs/
RUN npm run build

FROM nginx:1.29.2-alpine
COPY --from=build /site/documentation/build /usr/share/nginx/html
EXPOSE 80
