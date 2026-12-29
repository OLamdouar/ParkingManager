# Développement : serveur Vite avec rechargement à chaud (utilisé par docker-compose.yml)
FROM node:22-alpine AS dev
WORKDIR /app
# Vite écrit des fichiers temporaires dans /app : il doit appartenir à l'utilisateur non-root
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY --chown=node:node . .
EXPOSE 5173
CMD ["npm", "run", "dev"]

FROM dev AS build
RUN npm run build

# Production : fichiers statiques servis par nginx
FROM nginx:1.30-alpine-slim AS production
# Dernières corrections de sécurité du système
RUN apk upgrade --no-cache
COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/dist /usr/share/nginx/html
# Sans droits root (101 : utilisateur nginx de l'image)
USER 101
EXPOSE 8080
ENTRYPOINT []
CMD ["nginx", "-g", "daemon off;"]
