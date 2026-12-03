# syntax=docker/dockerfile:1
FROM ubuntu:22.04 AS common
LABEL maintainer="Piero Toffanin <pt@masseranolabs.com>"

# Build-time variables
ARG DEBIAN_FRONTEND=noninteractive
ARG NODE_MAJOR=20
ARG PYTHON_VERSION=3.9
ARG RELEASE_CODENAME=jammy
ARG MIN_NGINX_VERSION=1.31.0
ARG WORKDIR=/webodm

# Run-time variables
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=$WORKDIR
ENV PROJ_LIB=/usr/share/proj

#### Common setup ####

# Create and change into working directory
WORKDIR $WORKDIR

# Allow multi-line runs, break on errors and output commands for debugging.
# The following does not work in Podman unless you build in Docker
# compatibility mode: <https://github.com/containers/podman/issues/8477>
# You can manually prepend every RUN script with `set -ex` too.
SHELL ["sh", "-exc"]

RUN <<EOT
    # Common system configuration, should change very infrequently
    # Set timezone to UTC
    echo "UTC" > /etc/timezone
EOT

FROM common AS build

# Install Python deps -- install & remove cleanup build-only deps in the process
COPY requirements.txt ./

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    <<EOT
    # Build-time dependencies
    rm -rf /var/cache/apt/archives/*.deb /var/cache/apt/archives/partial/*
    apt-get -qq update
    apt-get install -y --no-install-recommends curl ca-certificates gnupg ubuntu-keyring cmake g++ libpdal-dev
    # Python 3.9 support
    curl -fsSL 'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xf23c5a6cf475977595c89f51ba6932366a755776' | gpg --dearmor -o /etc/apt/trusted.gpg.d/deadsnakes.gpg
    echo "deb http://ppa.launchpadcontent.net/deadsnakes/ppa/ubuntu $RELEASE_CODENAME main" > /etc/apt/sources.list.d/deadsnakes.list
    # Node.js deb source
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/trusted.gpg.d/nodesource.gpg
    echo "deb https://deb.nodesource.com/node_$NODE_MAJOR.x nodistro main" > /etc/apt/sources.list.d/nodesource.list
    # NGINX mainline deb source
    curl -fsSL https://nginx.org/keys/nginx_signing.key | gpg --dearmor -o /usr/share/keyrings/nginx-archive-keyring.gpg
    gpg --dry-run --quiet --no-keyring --import --import-options import-show /usr/share/keyrings/nginx-archive-keyring.gpg | grep -q '573BFD6B3D8FBC641079A6ABABF5BD827BD9BF62'
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] https://nginx.org/packages/mainline/ubuntu $RELEASE_CODENAME nginx" > /etc/apt/sources.list.d/nginx.list
    printf 'Package: *\nPin: origin nginx.org\nPin: release o=nginx\nPin-Priority: 900\n' > /etc/apt/preferences.d/99nginx
    # Update package list
    apt-get update
    # Install common deps, starting with NodeJS
    apt-get -qq install -y -o APT::Keep-Downloaded-Packages=false nodejs
    # Python3.9, GDAL, PDAL, nginx, letsencrypt, psql
    apt-get install -y --no-install-recommends -o APT::Keep-Downloaded-Packages=false \
        python$PYTHON_VERSION python$PYTHON_VERSION-venv python$PYTHON_VERSION-distutils python$PYTHON_VERSION-dev libpq-dev build-essential git libproj-dev gdal-bin pdal \
        libgdal-dev nginx certbot gettext-base cron postgresql-client gettext tzdata
    nginx_version="$(dpkg-query -W -f='${Version}' nginx)"
    dpkg --compare-versions "$nginx_version" ge "$MIN_NGINX_VERSION"
    # Create virtualenv
    python$PYTHON_VERSION -m venv $WORKDIR/venv
    # Clean up apt caches to keep cache mount small
    apt-get clean
    rm -rf /var/lib/apt/lists/*
    # Build entwine
    mkdir /staging && cd /staging
    git clone -b 290 https://github.com/WebODM/entwine && cd entwine
    mkdir build && cd build && cmake .. -DWITH_TESTS=OFF -DWITH_ZSTD=OFF -DCMAKE_INSTALL_PREFIX=/staging/entwine/build/install && make -j6 && make install
    cd /webodm
EOT

# Modify PATH to prioritize venv, effectively activating venv
ENV PATH="$WORKDIR/venv/bin:$PATH"

RUN --mount=type=cache,target=/root/.cache/pip \
    <<EOT
    # Install Python dependencies
    # Install a setuptools release that still provides pkg_resources. Some of
    # the legacy geospatial packages in requirements.txt import it from their
    # setup.py, and pip's isolated build environments otherwise resolve a
    # newer setuptools that removed the module.
    # Wheel 0.48 requires packaging>=24; WebODM still pins packaging==16.8.
    pip install pip==24.0 setuptools==69.5.1 wheel==0.43.0 Cython==0.29.36 numpy==1.26.2
    # Install Python requirements, including correct Python GDAL bindings.
    # Keep builds in this venv so legacy setup.py packages see the pinned
    # setuptools instead of a newer isolated build environment.
    pip install --no-build-isolation -r requirements.txt "boto3==1.14.14" gdal[numpy]=="$(gdal-config --version).*"
EOT

# Install project Node dependencies
COPY package.json ./
RUN --mount=type=cache,target=/root/.npm \
    <<EOT
    npm install --quiet
    # Clear npm cache to avoid filling the build cache volume (prevents ENOSPC)
    npm cache clean --force
    # Install webpack, webpack CLI (single install so webpack-cli links
    # against this exact webpack instead of vendoring its own newer copy)
    npm install --quiet -g webpack@5.89.0 webpack-cli@5.1.4
EOT

# Copy remaining files
COPY . ./

# Apply Tapis OAuth2 integration fixes
RUN <<EOT
    # Make scripts executable
    if [ -f scripts/setup_tapis_oauth2.py ]; then
        chmod +x scripts/setup_tapis_oauth2.py
        echo "✓ Made Tapis setup script executable"
    fi
    
    if [ -f scripts/entrypoint-tapis.sh ]; then
        chmod +x scripts/entrypoint-tapis.sh
        echo "✓ Made Tapis entrypoint script executable"
    fi
    
    # Temporarily exclude OAuth2 models and admin during build (will be re-enabled at runtime)
    if [ -f app/models/__init__.py ]; then
        sed -i 's/^from \.oauth2 import/#TAPIS_TEMP_DISABLE#from \.oauth2 import/' app/models/__init__.py
        echo "✓ Temporarily disabled OAuth2 models for build compatibility"
    fi
    
    if [ -f app/admin.py ]; then
        sed -i 's/^from \.admin\.oauth2 import/#TAPIS_TEMP_DISABLE#from \.admin\.oauth2 import/' app/admin.py
        echo "✓ Temporarily disabled OAuth2 admin for build compatibility"
    fi
EOT

# Defining this here allows for caching of previous layers.
ARG TEST_BUILD

RUN <<EOT
    # Final build steps (in one roll to prevent too many layers).
    # Setup cron
    chmod 0644 ./nginx/crontab
    ln -s ./nginx/crontab /var/spool/cron/crontabs/root
    # NodeODX setup
    chmod +x ./nginx/letsencrypt-autogen.sh
    ./nodeodm/setup.sh
    ./nodeodm/cleanup.sh
    # Run webpack build, Django setup and final cleanup
    webpack --mode production
    # Django setup
    rm -rf /webodm/build
    mkdir -p /webodm/build/static
    python manage.py collectstatic --noinput
    python manage.py rebuildplugins
    python manage.py translate build --safe
    # Install ffmpeg
    python /webodm/app/scripts/install_ffmpeg.py
    # Remove stale temp files
    rm -rf /tmp/* /var/tmp/*
    # Remove auto-generated secret key (happens on import of settings when none is defined)
    rm -f /webodm/webodm/secret_key.py
EOT

FROM common AS app

# Modify PATH to prioritize venv, effectively activating venv
ENV PATH="$WORKDIR/venv/bin:$PATH"

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    --mount=type=cache,target=/root/.npm \
    <<EOT
    # Run-time dependencies
    rm -rf /var/cache/apt/archives/*.deb /var/cache/apt/archives/partial/*
    apt-get -qq update
    apt-get install -y --no-install-recommends curl ca-certificates gnupg ubuntu-keyring
    # Legacy Python support
    curl -fsSL 'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xf23c5a6cf475977595c89f51ba6932366a755776' | gpg --dearmor -o /etc/apt/trusted.gpg.d/deadsnakes.gpg
    echo "deb http://ppa.launchpadcontent.net/deadsnakes/ppa/ubuntu $RELEASE_CODENAME main" > /etc/apt/sources.list.d/deadsnakes.list
    # Node.js deb source
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/trusted.gpg.d/nodesource.gpg
    echo "deb https://deb.nodesource.com/node_$NODE_MAJOR.x nodistro main" > /etc/apt/sources.list.d/nodesource.list
    # NGINX mainline deb source
    curl -fsSL https://nginx.org/keys/nginx_signing.key | gpg --dearmor -o /usr/share/keyrings/nginx-archive-keyring.gpg
    gpg --dry-run --quiet --no-keyring --import --import-options import-show /usr/share/keyrings/nginx-archive-keyring.gpg | grep -q '573BFD6B3D8FBC641079A6ABABF5BD827BD9BF62'
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] https://nginx.org/packages/mainline/ubuntu $RELEASE_CODENAME nginx" > /etc/apt/sources.list.d/nginx.list
    printf 'Package: *\nPin: origin nginx.org\nPin: release o=nginx\nPin-Priority: 900\n' > /etc/apt/preferences.d/99nginx
    # Update package list
    apt-get update
    # Install common deps, starting with NodeJS
    apt-get -qq install -y -o APT::Keep-Downloaded-Packages=false nodejs
    # Python, GDAL, PDAL, nginx, letsencrypt, psql, git
    # gosu: drop from root to the corral service account for media-writing processes
    # (see docs/design/2026-07-01-corral-ownership-group-inheritance.md)
    apt-get install -y --no-install-recommends -o APT::Keep-Downloaded-Packages=false \
        python$PYTHON_VERSION python$PYTHON_VERSION-distutils gdal-bin pdal \
        nginx certbot logrotate gettext-base cron postgresql-client gettext tzdata git gosu exiftool
    nginx_version="$(dpkg-query -W -f='${Version}' nginx)"
    dpkg --compare-versions "$nginx_version" ge "$MIN_NGINX_VERSION"
    # Install webpack, webpack CLI (single install so webpack-cli links
    # against this exact webpack instead of vendoring its own newer copy)
    npm install --quiet -g webpack@5.89.0 webpack-cli@5.1.4
    # Install splat-tools
    curl -fsSL "https://github.com/uav4geo/Splat-Tools/releases/download/v1.0.3/splat-tools-1.0.3-$(uname -m)-linux.tar.gz" | tar -xz -C /usr/bin --strip-components=1 "splat-tools-1.0.3-$(uname -m)-linux/splat-tools" && /usr/bin/splat-tools --version
    # Cleanup of build requirements
    apt-get autoremove -y
    apt-get clean
    rm -rf /var/lib/apt/lists/*
    # Remove stale temp files
    rm -rf /tmp/* /var/tmp/*
EOT

# GEOID18 grid (16 MB) for the terrain layer (app/terrain.py), which moves the Texas DTMs
# from NAVD88 onto the ellipsoid the UAS clouds use. Its own layer in the runtime stage, so
# it reaches the final image and changing it never invalidates the apt layers above.
RUN curl -fsSL -o /usr/share/proj/us_noaa_g2018u0.tif https://cdn.proj.org/us_noaa_g2018u0.tif

COPY --from=build /staging/entwine/build/install/bin/entwine /usr/bin/entwine
COPY --from=build /staging/entwine/build/install/lib/libentwine* /usr/lib/
COPY --from=build /usr/bin/ffmpeg /usr/bin/ffmpeg
COPY --from=build $WORKDIR ./

VOLUME /webodm/app/media

# Dev-only stage: adds the compiler toolchain and GDAL/Python dev headers that
# `app` intentionally omits, so docker-compose.dev.yml's `--setup-devenv`
# runtime `pip install -r requirements.txt` (start.sh) can build native
# extensions (e.g. rasterio, via rio-cogeo) without a full image rebuild.
# Only used when a caller explicitly passes `--target dev` (see
# docker-compose.dev.yml); production builds must keep targeting `app`.
FROM app AS dev

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    <<EOT
    apt-get -qq update
    apt-get install -y --no-install-recommends -o APT::Keep-Downloaded-Packages=false \
        build-essential python$PYTHON_VERSION-dev libpq-dev libproj-dev libgdal-dev
    apt-get clean
    rm -rf /var/lib/apt/lists/*
EOT

# Safety net: `dev` must be defined after `app` (it builds on top of it), which
# makes `dev` the last stage in this file. Docker builds the last stage by
# default when a caller doesn't pass --target — this trailing anonymous stage
# re-selects the lean `app` image as that default, so any build (tracked or
# untracked compose override, CI, etc.) that omits --target still gets `app`,
# not the bloated `dev` image, unless it explicitly opts in with --target dev.
FROM app
