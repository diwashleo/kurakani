# Where build_linux.sh builds the package: the oldest system that it has to run on.
# Libraries only work on the system they were built on, and on newer ones.
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -q && apt-get install -yq --no-install-recommends \
        binutils build-essential ca-certificates curl dpkg-dev fakeroot xz-utils \
        libbz2-dev libffi-dev liblzma-dev libsqlite3-dev libssl-dev tk-dev uuid-dev zlib1g-dev \
        dbus fonts-dejavu-core gnome-keyring libportaudio2 libxfixes3 libxrandr2 \
        wl-clipboard xauth xsel xvfb \
    && rm -rf /var/lib/apt/lists/*

# Ubuntu 22.04 only has a test version of Python 3.11. The ready-made one that uv installs
# has a Tk without smooth fonts.
ARG PYTHON=3.11.18
ARG PYTHON_SHA256=9120e0a653868f6e3698d36cdd99e5a58903ec9469e448f21d98f7b16d8fa290
RUN curl -fsSL -o /tmp/python.tar.xz \
        "https://www.python.org/ftp/python/$PYTHON/Python-$PYTHON.tar.xz" \
    && echo "$PYTHON_SHA256  /tmp/python.tar.xz" | sha256sum --check --quiet \
    && mkdir /tmp/python && tar -xJf /tmp/python.tar.xz -C /tmp/python --strip-components 1 \
    && cd /tmp/python \
    && ./configure --quiet --prefix=/opt/python --enable-shared --with-ensurepip=install \
        LDFLAGS=-Wl,-rpath,/opt/python/lib \
    && make -s -j4 && make -s install \
    && cp LICENSE /opt/python/LICENSE.txt \
    && /opt/python/bin/python3 -c "import _bz2, _ctypes, _lzma, _sqlite3, _ssl, _tkinter, _uuid" \
    && rm -rf /tmp/python /tmp/python.tar.xz

COPY requirements-build-linux.txt /tmp/
RUN /opt/python/bin/python3 -m venv /opt/build \
    && /opt/build/bin/pip install --quiet --no-cache-dir --no-deps -r /tmp/requirements-build-linux.txt
