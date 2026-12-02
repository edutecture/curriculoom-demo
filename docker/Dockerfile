FROM python:3.12-slim@sha256:05a994d2344eb364cc186910f4fc8786a38215f39f00d0acc25bff33a08f4177 AS typst
ARG TYPST_VERSION=0.13.1
ARG TYPST_SHA256=7d214bfeffc2e585dc422d1a09d2b144969421281e8c7f5d784b65fc69b5673f
ARG TARGETARCH
RUN arch="${TARGETARCH:-$(dpkg --print-architecture)}" \
    && if [ "$arch" != "amd64" ]; then \
         echo "ERROR: this image bundles an x86_64-only typst build (target architecture: $arch). Build with --platform linux/amd64." >&2; \
         exit 1; \
       fi
ADD https://github.com/typst/typst/releases/download/v${TYPST_VERSION}/typst-x86_64-unknown-linux-musl.tar.xz /tmp/typst.tar.xz
RUN apt-get update \
    && apt-get install -y --no-install-recommends xz-utils \
    && echo "${TYPST_SHA256}  /tmp/typst.tar.xz" | sha256sum -c - \
    && tar -xJf /tmp/typst.tar.xz -C /tmp \
    && install -m 0755 /tmp/typst-x86_64-unknown-linux-musl/typst /usr/local/bin/typst \
    && install -D -m 0644 -t /usr/local/share/licenses/typst \
         /tmp/typst-x86_64-unknown-linux-musl/LICENSE \
         /tmp/typst-x86_64-unknown-linux-musl/NOTICE \
    && /usr/local/bin/typst --version

FROM python:3.12-slim@sha256:05a994d2344eb364cc186910f4fc8786a38215f39f00d0acc25bff33a08f4177

RUN groupadd --gid 1000 curriculoom \
    && useradd --uid 1000 --gid curriculoom --create-home curriculoom \
    && mkdir -p /data \
    && chown curriculoom:curriculoom /data

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY app/ app/
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

COPY LICENSE.md THIRD-PARTY.md ./

COPY --from=typst /usr/local/bin/typst /usr/local/bin/typst
COPY --from=typst /usr/local/share/licenses/typst/ /usr/local/share/licenses/typst/

RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade zlib1g \
    && rm -rf /var/lib/apt/lists/*

RUN set -e; \
    dpkg --purge --force-all --no-triggers \
        bsdutils libblkid1 liblastlog2-2 libmount1 libsmartcols1 libuuid1 \
        login mount util-linux >/dev/null 2>&1; \
    dpkg --purge --force-all --no-triggers \
        perl-base gzip bash libreadline8t64 \
        libncursesw6 libtinfo6 ncurses-base ncurses-bin >/dev/null 2>&1; \
    rm -rf /var/lib/apt/lists/*; \
    dpkg --purge --force-all --no-triggers \
        libacl1 coreutils sed tar >/dev/null 2>&1; \
    python3 -c "import sqlite3, ssl, uuid, zlib, hashlib, fastapi, uvicorn, jinja2"

ENV CURRICULOOM_DATA=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

VOLUME ["/data"]

EXPOSE 8000

USER curriculoom

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz', timeout=4)" || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
