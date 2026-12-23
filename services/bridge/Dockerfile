FROM node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS workspace-build
WORKDIR /workspace/apps/workspace
COPY apps/workspace/package.json apps/workspace/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/workspace/ ./
COPY scripts/design-tokens.mjs /workspace/scripts/design-tokens.mjs
COPY DESIGN.md /workspace/DESIGN.md
RUN npm run build

FROM python:3.13-slim@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50 AS source-build
WORKDIR /source
COPY . .
RUN python scripts/package_source.py

FROM python:3.13-slim@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY services/bridge/requirements.txt services/bridge/requirements.lock ./
RUN pip install --no-cache-dir -c requirements.lock -r requirements.txt && useradd --uid 10001 --create-home priyo
COPY services/bridge/priyo_bridge ./priyo_bridge
COPY services/bridge/LICENSE ./LICENSE
COPY --from=workspace-build /workspace/apps/workspace/dist ./priyo_bridge/static
COPY --from=source-build /source/artifacts/priyo-cx-0.3.0-dev-source.tar.gz ./priyo_bridge/static/source.tar.gz
USER 10001:10001
EXPOSE 8100
ARG PRIYO_REVISION=unknown
LABEL org.opencontainers.image.revision=$PRIYO_REVISION
CMD ["uvicorn", "priyo_bridge.api:app", "--host", "0.0.0.0", "--port", "8100", "--no-access-log", "--no-proxy-headers", "--ws", "websockets", "--ws-max-size", "65536"]
