FROM registry.access.redhat.com/hi/python:3.14@sha256:322cf37f8e05776d3c59988e3e66b8b47f2b77e0966cdb93817d09b41b2b7728 AS python
FROM registry.access.redhat.com/hi/python:3.14-builder@sha256:e8a09bd3cacf05c75baa84530452db0635086036e13277ed410f0da34b9d38b3 AS rpm-tools
FROM ghcr.io/astral-sh/uv:0.12.17@sha256:10787c682e4184e4f290de1171fd4703dc63de99221f10fe1c99002ce7fa9acc AS uv

FROM python AS build
USER 0:0
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN ["/usr/local/bin/uv", "sync", "--python", "/usr/sbin/python3", "--locked", "--no-dev", "--no-cache"]

FROM python AS runtime
USER 0:0
WORKDIR /app
ENV HOME=/var/lib/drivemcp \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
# Use the vendor RPM transaction to remove pip and its vendored code from the runtime.
RUN --mount=type=bind,from=rpm-tools,source=/,target=/rpm-tools \
    --mount=type=bind,from=rpm-tools,source=/usr/lib/rpm,target=/usr/lib/rpm \
    ["/rpm-tools/usr/lib64/ld-linux-x86-64.so.2", "--library-path", "/rpm-tools/usr/lib64", \
     "/rpm-tools/usr/sbin/rpm", "--dbpath", "/usr/lib/sysimage/rpm", "-e", "python3-pip"]
RUN ["/usr/sbin/python3", "-c", "\nimport os\nfrom pathlib import Path\nroot = Path('/var/lib/drivemcp')\nfor path in (root, root / 'gdrive-mcp'):\n    path.mkdir(mode=0o700)\n    os.chown(path, 10001, 10001)"]
COPY --from=build /app/.venv /app/.venv
COPY gdrive_mcp/ gdrive_mcp/
USER 10001:10001
RUN ["/app/.venv/bin/python", "-c", "import ssl; assert ssl.create_default_context().cert_store_stats()['x509_ca'] > 0"]
CMD ["/app/.venv/bin/python", "-m", "gdrive_mcp.server", "--http", "8766"]
