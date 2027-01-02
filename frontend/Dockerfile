FROM node:22.24.0-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400 AS builder

WORKDIR /app

# Build args for Vite environment variables
ARG VITE_API_URL
ARG VITE_WS_URL
ARG VITE_DISCORD_CLIENT_ID
ARG VITE_DISCORD_REDIRECT_URI
ARG VITE_VAPID_PUBLIC_KEY
ARG VITE_DISCORD_INVITE_URL
ARG VITE_LOCAL_DEMO=false

# Set as environment variables for build
ENV VITE_API_URL=$VITE_API_URL
ENV VITE_WS_URL=$VITE_WS_URL
ENV VITE_DISCORD_CLIENT_ID=$VITE_DISCORD_CLIENT_ID
ENV VITE_DISCORD_REDIRECT_URI=$VITE_DISCORD_REDIRECT_URI
ENV VITE_VAPID_PUBLIC_KEY=$VITE_VAPID_PUBLIC_KEY
ENV VITE_DISCORD_INVITE_URL=$VITE_DISCORD_INVITE_URL
ENV VITE_LOCAL_DEMO=$VITE_LOCAL_DEMO

# Install dependencies (copy both package.json and lock for reproducible builds)
COPY package.json package-lock.json ./
RUN npm ci

# Copy application code
COPY . .

# Build for production
RUN npm run build

# Production stage - serve static files
FROM node:22.24.0-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400

WORKDIR /app

# Install serve for static file serving (pinned version)
RUN npm install -g serve@14.2.8

# Create non-root user
RUN addgroup -S appgroup && adduser -S appuser -G appgroup

# Copy built files from builder. serve.json is with them: the build writes in it the address of the API (vite.config.ts)
COPY --from=builder --chown=appuser:appgroup /app/dist ./dist

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 3000

# Serve static files. serve.json has the headers, and that what is no file is a page of the app: the option of serve for that is not used
# Without its log: it would write the address of each page, with what was searched, and the API has its own
CMD ["serve", "dist", "-l", "3000", "--no-request-logging"]
