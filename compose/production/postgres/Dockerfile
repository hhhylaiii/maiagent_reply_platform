FROM docker.io/postgres:18

# --- Chinese full-text search: SCWS engine + zhparser extension (issue #16) ---
# zhparser gives PostgreSQL real Chinese word segmentation so the admin
# conversation search can use a GIN-indexed tsvector instead of a full-table
# ILIKE scan. It builds against the server headers via PGXS, so the dev package
# must match this image's major version ($PG_MAJOR, set by the base image).
# Build dependencies are installed and purged within a single layer to keep the
# runtime image slim; only the compiled libscws.so and the zhparser extension
# files (zhparser.so + .control + .sql) survive. SCWS uses the official release
# tarball (ships a prebuilt ./configure, so no autotools are needed).
#
# SCWS is only served over plain HTTP, so its tarball is checksum-verified
# against SCWS_SHA256 before use (the value is cross-checked against the FreeBSD
# ports tree's distinfo for textproc/scws). zhparser is pinned by git tag over
# HTTPS from GitHub.
ENV SCWS_VERSION=1.2.3
ENV SCWS_SHA256=60d50ac3dc42cff3c0b16cb1cfee47d8cb8c8baa142a58bc62854477b81f1af5
ENV ZHPARSER_VERSION=2.3
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        ca-certificates \
        wget \
        bzip2 \
        make \
        gcc \
        libc6-dev \
        "postgresql-server-dev-$PG_MAJOR"; \
    mkdir -p /tmp/build; \
    cd /tmp/build; \
    wget -q -O scws.tar.bz2 "http://www.xunsearch.com/scws/down/scws-${SCWS_VERSION}.tar.bz2"; \
    echo "${SCWS_SHA256}  scws.tar.bz2" | sha256sum -c -; \
    tar xjf scws.tar.bz2; \
    wget -q -O - "https://github.com/amutu/zhparser/archive/refs/tags/v${ZHPARSER_VERSION}.tar.gz" | tar xzf -; \
    cd "scws-${SCWS_VERSION}"; ./configure; make; make install; cd ..; \
    cd "zhparser-${ZHPARSER_VERSION}"; SCWS_HOME=/usr/local make; make install; cd ..; \
    ldconfig; \
    apt-get purge -y --auto-remove \
        ca-certificates wget bzip2 make gcc libc6-dev "postgresql-server-dev-$PG_MAJOR"; \
    rm -rf /tmp/build /var/lib/apt/lists/*

COPY ./compose/production/postgres/maintenance /usr/local/bin/maintenance
RUN chmod +x /usr/local/bin/maintenance/*
RUN mv /usr/local/bin/maintenance/* /usr/local/bin \
    && rmdir /usr/local/bin/maintenance
