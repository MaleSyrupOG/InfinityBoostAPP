FROM node:20-alpine@sha256:b88333c42c23fbd91596ebd7fd10de239cedab9617de04142dde7315e3bc0afa AS builder

WORKDIR /app

# Build args for Vite environment variables
ARG VITE_API_URL
ARG VITE_WS_URL
ARG VITE_DISCORD_CLIENT_ID
ARG VITE_DISCORD_REDIRECT_URI
ARG VITE_VAPID_PUBLIC_KEY

# Set as environment variables for build
ENV VITE_API_URL=$VITE_API_URL
ENV VITE_WS_URL=$VITE_WS_URL
ENV VITE_DISCORD_CLIENT_ID=$VITE_DISCORD_CLIENT_ID
ENV VITE_DISCORD_REDIRECT_URI=$VITE_DISCORD_REDIRECT_URI
ENV VITE_VAPID_PUBLIC_KEY=$VITE_VAPID_PUBLIC_KEY

# Install dependencies (copy both package.json and lock for reproducible builds)
COPY package.json package-lock.json ./
RUN npm ci

# Copy application code
COPY . .

# Build for production
RUN npm run build

# Production stage - serve static files
FROM node:20-alpine@sha256:b88333c42c23fbd91596ebd7fd10de239cedab9617de04142dde7315e3bc0afa

WORKDIR /app

# Install serve for static file serving (pinned version)
RUN npm install -g serve@14.2.4

# Create non-root user
RUN addgroup -S appgroup && adduser -S appuser -G appgroup

# Copy built files from builder
COPY --from=builder --chown=appuser:appgroup /app/dist ./dist

# Copy serve config into served directory (cache-control headers)
COPY --chown=appuser:appgroup serve.json ./dist/serve.json

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 3000

# Serve static files (serve.json in CWD provides cache-control headers)
CMD ["serve", "-s", "dist", "-l", "3000"]
