# Gaussia node search step. Base images are pinned by digest so every node runs the
# same Python, numpy and astropy (they are part of the result hash).
FROM ghcr.io/astral-sh/uv:0.12.22@sha256:f513a91fc62fe7c17567eee97230dd198e43edb8a9fbecca843714a4358fe1bc AS uv

FROM python:3.12.13-slim-trixie@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
COPY pyproject.toml uv.lock .python-version README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12.13-slim-trixie@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36
RUN useradd --create-home --uid 10001 node && mkdir /cache && chown node /cache
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH GAUSSIA_SEARCH_CACHE=/cache PYTHONDONTWRITEBYTECODE=1
USER node
WORKDIR /work
VOLUME ["/cache"]
ENTRYPOINT ["gaussia-search"]
CMD ["--help"]
