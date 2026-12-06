FROM node:22-alpine
WORKDIR /app
COPY mcp/package.json ./
RUN npm install --omit=dev --no-audit --no-fund
COPY mcp/index.mjs ./
ENTRYPOINT ["node", "index.mjs"]
